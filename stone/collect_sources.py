"""Collect an allow-listed, provenance-preserving Stone research corpus.

The collector deliberately has a rights gate.  It downloads full text only for
sources explicitly marked public domain or an approved open licence.  Scholarly
pages are reduced to bibliographic metadata and abstracts, while sources whose
edition or transcription rights are unclear are recorded but not ingested.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import os
import ssl
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
SOURCE_PATH = ROOT / "sources.json"
RAW_DIR = ROOT / "data" / "raw"
COLLECTED_PATH = RAW_DIR / "collected.jsonl"
SUMMARY_PATH = RAW_DIR / "collection_summary.json"
USER_AGENT = "stone-research-corpus/0.1 (local academic dataset; contact unavailable)"
DEFAULT_MAX_CHARS = 24000
ALLOWED_FULL_TEXT = {"public-domain-us", "cc-by-4.0", "cc-by-sa-4.0"}


class _MetaParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: list[dict[str, str]] = []
        self.title_parts: list[str] = []
        self.in_title = False
        self.in_script = False
        self.in_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = {key.lower(): value or "" for key, value in attrs}
        if tag.lower() == "meta":
            self.meta.append({key: value for key, value in attrs_map.items()})
        elif tag.lower() == "title":
            self.in_title = True
        elif tag.lower() == "script":
            self.in_script = True
        elif tag.lower() == "style":
            self.in_style = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self.in_title = False
        elif tag.lower() == "script":
            self.in_script = False
        elif tag.lower() == "style":
            self.in_style = False

    def handle_data(self, data: str) -> None:
        if self.in_title and not self.in_script and not self.in_style:
            self.title_parts.append(data)


def _fetch(url: str, timeout: int = 30) -> bytes:
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9,*/*;q=0.1"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.read()
    except URLError as exc:
        # Some managed development networks replace the public CA chain with
        # an inspection certificate.  Keep verified TLS as the default and
        # allow an explicit, auditable fallback for this local collection run.
        if os.environ.get("STONE_ALLOW_INSECURE_TLS") != "1" or "CERTIFICATE_VERIFY_FAILED" not in str(exc):
            raise
        context = ssl._create_unverified_context()
        with urlopen(request, timeout=timeout, context=context) as response:
            return response.read()


def _strip_markup(value: str) -> str:
    value = re.sub(r"(?is)<script.*?</script>|<style.*?</style>", " ", value)
    value = re.sub(r"(?s)<[^>]+>", " ", value)
    value = html.unescape(value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def _meta_value(parser: _MetaParser, *names: str) -> str:
    wanted = {name.lower() for name in names}
    # Prefer the first requested field in the caller's order.  ArXiv pages put
    # a generic description before citation_abstract, so iterating meta tags
    # first would silently discard the scholarly abstract.
    for name in names:
        wanted_name = name.lower()
        for item in parser.meta:
            if item.get("name", "").lower() == wanted_name or item.get("property", "").lower() == wanted_name:
                return html.unescape(item.get("content", "")).strip()
    return ""


def _html_abstract(raw: bytes) -> tuple[str, str]:
    text = raw.decode("utf-8", "replace")
    parser = _MetaParser()
    parser.feed(text)
    title = _meta_value(parser, "citation_title", "og:title") or " ".join(parser.title_parts).strip()
    abstract = _meta_value(parser, "citation_abstract", "description", "og:description")
    if len(abstract) < 300:
        blocks = re.findall(r"(?is)<div[^>]*class\s*=\s*(?:[\"'][^\"']*abstract[^\"']*[\"']|[^ >]*abstract[^ >]*)[^>]*>(.*?)</div>", text)
        if blocks:
            candidate = _strip_markup(" ".join(blocks))
            if len(candidate) > len(abstract):
                abstract = candidate
    if not abstract:
        # ACL Anthology keeps a short abstract in its page text even when it is
        # not exposed as a citation meta tag.  Bound the fallback to avoid
        # accidentally ingesting navigation or the PDF text.
        visible = _strip_markup(text)
        match = re.search(r"\bAbstract\b\s+(.*?)\s+(?:Keywords|BibTeX|Citation|References)\b", visible, flags=re.IGNORECASE)
        if match:
            abstract = match.group(1).strip()
    return title, abstract


def _gutenberg_text(raw: bytes, max_chars: int) -> str:
    text = raw.decode("utf-8", "replace").replace("\r\n", "\n")
    start_match = re.search(r"\*\*\* START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*", text, flags=re.IGNORECASE | re.DOTALL)
    end_match = re.search(r"\*\*\* END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*", text, flags=re.IGNORECASE | re.DOTALL)
    if start_match:
        text = text[start_match.end():]
    if end_match:
        text = text[:end_match.start()]
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:max_chars]


def _record_base(source: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_id": source["source_id"],
        "title": source["title"],
        "url": source["url"],
        "landing_url": source.get("landing_url", source["url"]),
        "license": source.get("license", "unknown"),
        "quality_tier": source.get("quality_tier", "unclassified"),
        "scope": source.get("scope", ""),
        "citation": source.get("citation", ""),
        "ingest_policy": source.get("ingest_policy", "metadata_only"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "pending",
        "text": "",
        "text_chars": 0,
        "sha256": "",
        "error": "",
    }


def collect(source: dict[str, Any], max_chars: int) -> dict[str, Any]:
    record = _record_base(source)
    policy = source.get("ingest_policy", "metadata_only")
    if policy == "metadata_only" or source.get("license") not in ALLOWED_FULL_TEXT and policy != "abstract_only":
        record["status"] = "blocked_rights_review"
        return record
    try:
        raw = _fetch(source["url"])
        record["sha256"] = hashlib.sha256(raw).hexdigest()
        if source.get("kind") == "public_domain_text" and policy == "public_domain_full_text":
            content = _gutenberg_text(raw, max_chars)
        else:
            title, abstract = _html_abstract(raw)
            content = abstract[:max_chars]
            if title:
                record["title"] = title
        if not content:
            record["status"] = "empty"
            return record
        record["text"] = content
        record["text_chars"] = len(content)
        record["status"] = "ok"
        return record
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        record["status"] = "fetch_error"
        record["error"] = f"{type(exc).__name__}: {exc}"
        return record
    except Exception as exc:  # pragma: no cover - network and parser boundary
        record["status"] = "fetch_error"
        record["error"] = f"{type(exc).__name__}: {exc}"
        return record


def main() -> None:
    parser = argparse.ArgumentParser(description="采集 Stone 的受权/公开研究资料并保留出处")
    parser.add_argument("--only", action="append", help="只采集指定 source_id，可重复")
    parser.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS)
    parser.add_argument("--sleep", type=float, default=1.0, help="请求之间的秒数")
    args = parser.parse_args()
    sources = json.loads(SOURCE_PATH.read_text(encoding="utf-8"))
    if args.only:
        wanted = set(args.only)
        sources = [source for source in sources if source.get("source_id") in wanted]
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    # `--only` updates a subset without discarding a previously collected
    # corpus.  This makes it safe to refresh one paper after fixing a parser.
    existing: dict[str, dict[str, Any]] = {}
    if COLLECTED_PATH.exists():
        for line in COLLECTED_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                existing[item["source_id"]] = item
    updated: list[dict[str, Any]] = []
    for index, source in enumerate(sources):
        if index:
            time.sleep(max(0.0, args.sleep))
        record = collect(source, max(1, args.max_chars))
        updated.append(record)
        print(json.dumps({key: record[key] for key in ("source_id", "status", "text_chars", "error")}, ensure_ascii=False))
        existing[record["source_id"]] = record
    ordered_ids = [source["source_id"] for source in json.loads(SOURCE_PATH.read_text(encoding="utf-8"))]
    records = [existing[source_id] for source_id in ordered_ids if source_id in existing]
    with COLLECTED_PATH.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_count": len(records),
        "status_counts": {status: sum(item["status"] == status for item in records) for status in sorted({item["status"] for item in records})},
        "full_text_policy": sorted(ALLOWED_FULL_TEXT),
        "records": [{"source_id": item["source_id"], "status": item["status"], "sha256": item["sha256"], "text_chars": item["text_chars"]} for item in records],
    }
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
