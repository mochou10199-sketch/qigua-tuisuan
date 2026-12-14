"""Versioned, explainable deterministic rule engine."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
RULE_PATHS = [
    ROOT / "rules" / "default_rules.json",
    ROOT / "knowledge" / "rules.json",
]


def load_rules() -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    for rule_path in RULE_PATHS:
        if not rule_path.exists():
            continue
        with rule_path.open("r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        if not isinstance(loaded, list):
            raise ValueError(f"规则文件必须是数组：{rule_path}")
        rules.extend(loaded)
    return rules


def available_rule_sets() -> list[dict[str, Any]]:
    rules = load_rules()
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for rule in rules:
        key = (rule["school"], rule["version"])
        seen.setdefault(key, {
            "school": rule["school"],
            "version": rule["version"],
            "description": rule.get("version_description", ""),
        })
    return list(seen.values())


def _compare(actual: Any, operator: str, expected: Any) -> bool:
    if operator == "eq":
        return actual == expected
    if operator == "neq":
        return actual != expected
    if operator == "gte":
        return actual >= expected
    if operator == "lte":
        return actual <= expected
    if operator == "in":
        return actual in expected
    return False


def _matches(rule: dict[str, Any], features: dict[str, Any]) -> bool:
    conditions = rule.get("conditions", [])
    for condition in conditions:
        kind = condition.get("kind")
        if kind == "day_master_element":
            if not _compare(features.get("day_master_element"), condition.get("operator", "eq"), condition.get("value")):
                return False
        elif kind == "element_count":
            count = features.get("element_counts", {}).get(condition.get("element"), 0)
            if not _compare(count, condition.get("operator", "gte"), condition.get("value", 0)):
                return False
        elif kind == "has_relation":
            relations = features.get("relations", [])
            if not any(item.get("type") == condition.get("relation") for item in relations):
                return False
        elif kind == "strength_label":
            if features.get("strength_label") != condition.get("value"):
                return False
        elif kind == "body_use_relation":
            if features.get("body_use_relation") != condition.get("value"):
                return False
        elif kind == "moving_zone":
            if features.get("moving_zone") != condition.get("value"):
                return False
        elif kind == "question_category":
            categories = condition.get("value", [])
            if features.get("question_category") not in categories:
                return False
        elif kind == "use_element":
            if features.get("use_element") != condition.get("value"):
                return False
        elif kind == "method":
            if features.get("method") != condition.get("value"):
                return False
        elif kind == "strength_method":
            if features.get("strength_method") != condition.get("value"):
                return False
        else:
            return False
    return True


def evaluate(domain: str, features: dict[str, Any], school: str, version: str) -> list[dict[str, Any]]:
    matches = []
    for rule in load_rules():
        if rule.get("domain") != domain or rule.get("school") != school or rule.get("version") != version:
            continue
        if rule.get("status", "enabled") != "enabled":
            continue
        if _matches(rule, features):
            matches.append({
                "rule_id": rule["rule_id"],
                "rule_name": rule["rule_name"],
                "school": rule["school"],
                "version": rule["version"],
                "weight": rule.get("weight", 1),
                "conclusion": rule["conclusion"],
                "explanation": rule.get("explanation", ""),
                "source": {
                    "id": rule.get("source_id", ""),
                    "title": rule.get("source_title", "未填写"),
                    "author": rule.get("source_author", ""),
                    "chapter": rule.get("source_chapter", ""),
                    "page": rule.get("source_page", ""),
                    "url": rule.get("source_url", ""),
                    "status": rule.get("source_status", "draft"),
                },
                "conditions": rule.get("conditions", []),
            })
    return sorted(matches, key=lambda item: (-item["weight"], item["rule_id"]))


def all_rules(domain: str | None = None) -> list[dict[str, Any]]:
    rules = load_rules()
    if domain:
        rules = [rule for rule in rules if rule.get("domain") == domain]
    return rules
