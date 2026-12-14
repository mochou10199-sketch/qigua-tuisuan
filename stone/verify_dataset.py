"""Audit Stone's generated dataset before any model update."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
DATA_DIR = ROOT / "data" / "processed"
RAW_PATH = ROOT / "data" / "raw" / "collected.jsonl"
SOURCE_PATH = ROOT / "sources.json"
LOCAL_SOURCE_PATH = PROJECT_ROOT / "backend" / "knowledge" / "sources.json"
# The Stone corpus is intentionally narrower than the deterministic MVP: only
# source-bound knowledge rules may supervise model answers.
RULE_FILES = [PROJECT_ROOT / "backend" / "knowledge" / "rules.json"]


def main() -> None:
    sources = {item["source_id"]: item for item in json.loads(SOURCE_PATH.read_text(encoding="utf-8"))}
    local_sources = {item["source_id"]: item for item in json.loads(LOCAL_SOURCE_PATH.read_text(encoding="utf-8"))}
    collected = {}
    if RAW_PATH.exists():
        for line in RAW_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                collected[item["source_id"]] = item
    rule_ids = {rule["rule_id"] for path in RULE_FILES for rule in json.loads(path.read_text(encoding="utf-8"))}
    errors: list[str] = []
    hashes: dict[str, str] = {}
    counts: dict[str, int] = {}
    for split in ("train", "valid", "test"):
        path = DATA_DIR / f"{split}.jsonl"
        count = 0
        if not path.exists():
            errors.append(f"missing:{path}")
            continue
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append(f"{split}:{line_no}:invalid_json:{exc}")
                continue
            messages = item.get("messages")
            if not isinstance(messages, list) or [m.get("role") for m in messages] != ["system", "user", "assistant"]:
                errors.append(f"{split}:{line_no}:messages must be system/user/assistant")
            if not all(isinstance(message.get("content"), str) and message.get("content", "").strip() for message in messages):
                errors.append(f"{split}:{line_no}:empty message")
            digest = hashlib.sha256(line.encode("utf-8")).hexdigest()
            if digest in hashes:
                errors.append(f"duplicate:{split}:{line_no}:{hashes[digest]}")
            hashes[digest] = f"{split}:{line_no}"
            assistant = messages[-1].get("content", "") if messages else ""
            try:
                answer = json.loads(assistant)
            except json.JSONDecodeError:
                errors.append(f"{split}:{line_no}:assistant is not JSON")
                answer = {}
            source_id = answer.get("source_id") or answer.get("evidence", {}).get("source_id")
            rule_id = answer.get("rule_id")
            explicit_abstention = answer.get("decision") == "needs_review" and bool(answer.get("reason"))
            if explicit_abstention and not rule_id and not source_id:
                pass
            elif rule_id in rule_ids:
                canonical_source = next(
                    (
                        rule.get("source_id", "")
                        for path in RULE_FILES
                        for rule in json.loads(path.read_text(encoding="utf-8"))
                        if rule.get("rule_id") == rule_id
                    ),
                    "",
                )
                if not source_id:
                    errors.append(f"{split}:{line_no}:rule answer missing source:{rule_id}")
                elif source_id != canonical_source:
                    errors.append(f"{split}:{line_no}:rule/source mismatch:{rule_id}:{source_id}")
                elif source_id not in local_sources:
                    errors.append(f"{split}:{line_no}:unknown local source:{source_id}")
            elif source_id in sources:
                record = collected.get(source_id, {})
                if record.get("status") != "ok":
                    errors.append(f"{split}:{line_no}:source_not_collected:{source_id}")
            else:
                errors.append(f"{split}:{line_no}:missing or unknown rule/source:{rule_id or source_id}")
            count += 1
        counts[split] = count
    result = {
        "status": "pass" if not errors else "fail",
        "counts": counts,
        "unique_examples": len(hashes),
        "source_count": len(sources),
        "collected_ok": sum(record.get("status") == "ok" for record in collected.values()),
        "rule_count": len(rule_ids),
        "errors": errors,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
