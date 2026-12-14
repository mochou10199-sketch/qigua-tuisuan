"""Build a stable, one-item-at-a-time annotation queue from local knowledge data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
KNOWLEDGE_DIR = ROOT / "knowledge"


def _load(name: str) -> list[dict[str, Any]]:
    with (KNOWLEDGE_DIR / name).open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, list):
        raise ValueError(f"标注数据源必须是数组：{name}")
    return value


def annotation_targets() -> list[dict[str, Any]]:
    """Return source items first, then executable knowledge rules."""
    targets: list[dict[str, Any]] = []
    for source in _load("sources.json"):
        source_id = source["source_id"]
        targets.append({
            "target_key": f"source:{source_id}",
            "target_type": "source",
            "target_id": source_id,
            "title": source["title"],
            "subtitle": f"{source.get('category', '未分类')} · {source.get('status', 'unknown')}",
            "summary": source.get("role", ""),
            "content": {
                "author": source.get("author", ""),
                "edition": source.get("edition", ""),
                "role": source.get("role", ""),
                "rights_note": source.get("rights_note", ""),
                "url": source.get("url", ""),
                "status": source.get("status", "unknown"),
            },
        })
    for rule in _load("rules.json"):
        rule_id = rule["rule_id"]
        targets.append({
            "target_key": f"rule:{rule_id}",
            "target_type": "rule",
            "target_id": rule_id,
            "title": rule["rule_name"],
            "subtitle": f"{rule.get('domain', '未分类')} · {rule.get('version', '')}",
            "summary": rule.get("conclusion", ""),
            "content": {
                "domain": rule.get("domain", ""),
                "school": rule.get("school", ""),
                "version": rule.get("version", ""),
                "conditions": rule.get("conditions", []),
                "explanation": rule.get("explanation", ""),
                "source_id": rule.get("source_id", ""),
                "source_title": rule.get("source_title", ""),
                "source_chapter": rule.get("source_chapter", ""),
                "source_url": rule.get("source_url", ""),
                "source_status": rule.get("source_status", "draft"),
            },
        })
    return targets


def get_target(target_key: str) -> dict[str, Any] | None:
    return next((target for target in annotation_targets() if target["target_key"] == target_key), None)
