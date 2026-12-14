"""Deterministic local rule-training and provenance validation.

This is deliberately not an ML trainer.  The current knowledge data contains
source metadata and rule summaries, not labelled prediction outcomes.  The
pipeline therefore compiles and replays rules, validates their provenance and
produces a manifest that can be reviewed before any rule is promoted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rules import _matches


ROOT = Path(__file__).resolve().parent
KNOWLEDGE_DIR = ROOT / "knowledge"
SOURCE_PATH = KNOWLEDGE_DIR / "sources.json"
RULE_PATH = KNOWLEDGE_DIR / "rules.json"
PACK_PATH = KNOWLEDGE_DIR / "trained_rule_pack.json"
SUPPORTED_CONDITIONS = {
    "day_master_element",
    "element_count",
    "has_relation",
    "strength_label",
    "body_use_relation",
    "moving_zone",
    "question_category",
    "use_element",
    "method",
    "strength_method",
}


def _load(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, list):
        raise ValueError(f"知识训练输入必须是数组：{path}")
    return value


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _probe_features(rule: dict[str, Any]) -> dict[str, Any]:
    """Create a minimal positive feature vector for rule replay."""
    features: dict[str, Any] = {
        "day_master_element": "木",
        "element_counts": {},
        "relations": [],
        "strength_label": "中和",
        "strength_method": "season_weighted_v0.2",
        "body_use_relation": "比和",
        "moving_zone": "下卦动",
        "use_element": "木",
        "method": "time",
        "question_category": "综合",
    }
    for condition in rule.get("conditions", []):
        kind = condition.get("kind")
        value = condition.get("value")
        if kind == "day_master_element":
            features["day_master_element"] = value
        elif kind == "element_count":
            expected = value if condition.get("operator", "gte") == "eq" else max(1, int(value or 0))
            features["element_counts"][condition.get("element")] = expected
        elif kind == "has_relation":
            features["relations"].append({"type": condition.get("relation")})
        elif kind in {"strength_label", "body_use_relation", "moving_zone", "question_category", "use_element", "method", "strength_method"}:
            features[kind] = value[0] if isinstance(value, list) and value else value
    return features


def build_training_status() -> dict[str, Any]:
    sources = _load(SOURCE_PATH)
    rules = _load(RULE_PATH)
    source_ids = {source.get("source_id") for source in sources}
    errors: list[str] = []
    warnings: list[str] = []
    checks: list[dict[str, Any]] = []
    for rule in rules:
        rule_id = rule.get("rule_id", "<missing-rule-id>")
        source_id = rule.get("source_id")
        if not source_id or source_id not in source_ids:
            errors.append(f"{rule_id}: source_id 未绑定到 sources.json")
        unknown = [condition.get("kind") for condition in rule.get("conditions", []) if condition.get("kind") not in SUPPORTED_CONDITIONS]
        if unknown:
            errors.append(f"{rule_id}: 未支持的条件类型 {unknown}")
        if rule.get("source_status") in {"needs-edition-review", "draft"}:
            warnings.append(f"{rule_id}: 来源仍需底本校勘或人工审核")
        features = _probe_features(rule)
        replay_ok = _matches(rule, features)
        if not replay_ok:
            errors.append(f"{rule_id}: 正向规则回放未命中")
        checks.append({
            "rule_id": rule_id,
            "source_id": source_id,
            "replay": "pass" if replay_ok else "fail",
            "status": rule.get("status", "enabled"),
        })
    executable = [rule for rule in rules if rule.get("status", "enabled") == "enabled"]
    return {
        "mode": "deterministic_rule_compilation",
        "statistical_training": False,
        "reason": "当前输入没有带人工核验结果的案例标签，系统只做规则编译、来源校验和正向回放。",
        "source_count": len(sources),
        "knowledge_rule_count": len(rules),
        "executable_rule_count": len(executable),
        "validated_rule_count": sum(item["replay"] == "pass" for item in checks),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }


def compile_rule_pack(output_path: Path = PACK_PATH) -> dict[str, Any]:
    sources = _load(SOURCE_PATH)
    rules = _load(RULE_PATH)
    status = build_training_status()
    pack = {
        "pack_id": "local-knowledge-pack-0.2.0",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "training": status,
        "inputs": {
            "sources": {"path": "backend/knowledge/sources.json", "sha256": _sha256(SOURCE_PATH)},
            "rules": {"path": "backend/knowledge/rules.json", "sha256": _sha256(RULE_PATH)},
        },
        "compiled_rules": [
            {
                "rule_id": rule["rule_id"],
                "version": rule["version"],
                "domain": rule["domain"],
                "source_id": rule.get("source_id"),
                "conditions": rule.get("conditions", []),
                "replay": next(item["replay"] for item in status["checks"] if item["rule_id"] == rule["rule_id"]),
            }
            for rule in rules
        ],
        "promotion_policy": "只有来源绑定、条件受支持且回放通过的规则才能进入候选；生产启用仍需人工案例复核。",
    }
    output_path.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return pack


def main() -> None:
    parser = argparse.ArgumentParser(description="编译本地知识规则并生成可审计训练清单")
    parser.add_argument("--write", action="store_true", help="写入 backend/knowledge/trained_rule_pack.json")
    args = parser.parse_args()
    status = build_training_status()
    if args.write:
        pack = compile_rule_pack()
        print(json.dumps({"pack": pack["pack_id"], **pack["training"]}, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(status, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
