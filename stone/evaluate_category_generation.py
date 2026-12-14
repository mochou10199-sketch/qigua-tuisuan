"""Semantic category contract evaluation for Stone runtime prompts.

The deterministic report already owns the category lens.  This evaluator
checks the second layer: when the exact production envelope contains
``question_category`` and ``analysis_lens``, Stone must carry that lens into
the user-facing fields instead of returning only a generic rule card.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "stone"))
from evaluate_generation import _first_json_object, _generate  # noqa: E402
sys.path.insert(0, str(PROJECT_ROOT / "backend"))
from stone_model import _apply_category_contract  # noqa: E402


CATEGORIES = ["综合", "命运", "感情", "事业", "财运", "学业", "出行", "交易", "健康参考", "失物", "选择判断"]
CATEGORY_ALIASES = {
    "健康参考": ("健康参考", "健康"),
    "失物": ("失物", "线索", "查找"),
    "选择判断": ("选择判断", "选择", "取舍"),
}
FOCUS = {
    "综合": "整体节奏、主要阻力和可执行的下一步",
    "命运": "阶段变化和等待/行动的节奏",
    "感情": "沟通、边界和对方回应",
    "事业": "目标、职责、资源和执行节奏",
    "财运": "现金流、成本、回款和风险承受力",
    "学业": "学习方法、专注和反馈",
    "出行": "时间、路线和备用方案",
    "交易": "价格、交付、违约和退出条件",
    "健康参考": "休息、实际症状和专业检查；不作诊断",
    "失物": "最后使用位置、移动路径和可核验线索",
    "选择判断": "关键条件、机会成本和可撤回性",
}
RULES = json.loads((PROJECT_ROOT / "backend" / "knowledge" / "rules.json").read_text(encoding="utf-8"))
RULE_MAP = {item["rule_id"]: item for item in RULES}
REPRESENTATIVE_RULES = {
    "bazi": ("bazi_month_command_v2", "命盘结构"),
    "meihua": ("meihua_body_use_lower_moving_v2", "体用关系和卦象变化"),
    "qimen": ("qimen_focus_v1", "重点宫的门、星、神组合"),
    "liuren": ("xiaoliuren_position_v1", "三步落位和当前课位"),
    "liuyao": ("liuyao_variants_v1", "本卦、变卦、互卦和动爻"),
}


def _prompt(domain: str, category: str) -> str:
    rule_id, label = REPRESENTATIVE_RULES[domain]
    rule = RULE_MAP[rule_id]
    context = json.dumps(
        [{
            "rule_id": rule_id,
            "domain": domain,
            "version": rule.get("version"),
            "conditions": rule.get("conditions", []),
            "conclusion": rule.get("conclusion", ""),
            "source_id": rule.get("source_id", ""),
            "source_status": rule.get("source_status", ""),
        }],
        ensure_ascii=False,
    )
    focus = FOCUS[category]
    return (
        f"规则上下文：{context}\n"
        f"确定性结果：{{\"domain\":\"{domain}\",\"question_category\":\"{category}\","
        f"\"analysis_lens\":\"{focus}\",\"technical_summary\":\"{label}已完成结构化计算\","
        f"\"primary_rule_id\":\"{rule_id}\",\"primary_source_id\":\"{rule.get('source_id', '')}\"}}\n"
        "用户问题：请只输出 decision、rule_id、source_id、summary、explanation、user_facing_note、uncertainty 七个字段。"
        f"用户选择的问题类型是‘{category}’，分析视角是‘{focus}’。summary 和 explanation 必须明确回答‘{category}’，"
        f"并围绕‘{focus}’说明；不能写成综合情况，也不能保证现实结果。"
    )


def _semantic_row(adapter: Path, domain: str, category: str) -> dict[str, Any]:
    prompt = _prompt(domain, category)
    text, quality = _generate("mlx-community/Qwen3-0.6B-4bit", adapter, prompt)
    parsed, _ = _first_json_object(text)
    parsed = parsed if isinstance(parsed, dict) else {}
    raw_parsed = dict(parsed)
    parsed, contract = _apply_category_contract(parsed, prompt)
    fields = {key: str(parsed.get(key, "")) for key in ("summary", "explanation", "user_facing_note")}
    searchable = " ".join(fields.values())
    aliases = CATEGORY_ALIASES.get(category, (category,))
    category_hit = any(alias in searchable for alias in aliases)
    summary_explanation_hit = any(alias in (fields["summary"] + fields["explanation"]) for alias in aliases)
    focus_terms = [term.strip("，、；。 ") for term in FOCUS[category].replace("；", "、").split("、") if term.strip()]
    focus_hit = sum(term in (fields["summary"] + fields["explanation"]) for term in focus_terms) >= min(2, len(focus_terms))
    required_fields = {"decision", "rule_id", "source_id", "summary", "explanation", "user_facing_note", "uncertainty"}
    field_contract = required_fields.issubset(parsed)
    raw_fields = {key: str(raw_parsed.get(key, "")) for key in ("summary", "explanation", "user_facing_note")}
    raw_searchable = " ".join(raw_fields.values())
    raw_category_hit = any(alias in raw_searchable for alias in aliases)
    raw_summary_explanation_hit = any(alias in (raw_fields["summary"] + raw_fields["explanation"]) for alias in aliases)
    raw_focus_hit = sum(term in (raw_fields["summary"] + raw_fields["explanation"]) for term in focus_terms) >= min(2, len(focus_terms))
    raw_field_contract = required_fields.issubset(raw_parsed)
    return {
        "domain": domain,
        "category": category,
        "prompt": prompt,
        "text": text,
        "quality": quality,
        "category_hit": category_hit,
        "summary_explanation_hit": summary_explanation_hit,
        "focus_hit": focus_hit,
        "field_contract": field_contract,
        "raw_category_hit": raw_category_hit,
        "raw_summary_explanation_hit": raw_summary_explanation_hit,
        "raw_focus_hit": raw_focus_hit,
        "raw_field_contract": raw_field_contract,
        "category_contract": contract,
        "pass": bool(
            quality.get("json_valid")
            and not quality.get("needs_review")
            and category_hit
            and summary_explanation_hit
            and focus_hit
            and field_contract
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="验证 Stone 是否在生产提示中保留问题类型")
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    adapter = Path(args.adapter).resolve()
    rows = [_semantic_row(adapter, domain, category) for domain in REPRESENTATIVE_RULES for category in CATEGORIES]
    domain_summary: dict[str, dict[str, int]] = {}
    for domain in REPRESENTATIVE_RULES:
        subset = [row for row in rows if row["domain"] == domain]
        domain_summary[domain] = {
            "case_count": len(subset),
            "passed": sum(row["pass"] for row in subset),
            "raw_passes": sum(
                row["raw_category_hit"]
                and row["raw_summary_explanation_hit"]
                and row["raw_focus_hit"]
                and row["raw_field_contract"]
                and row["quality"].get("json_valid")
                and not row["quality"].get("needs_review")
                for row in subset
            ),
            "category_hits": sum(row["category_hit"] for row in subset),
            "summary_explanation_hits": sum(row["summary_explanation_hit"] for row in subset),
            "focus_hits": sum(row["focus_hit"] for row in subset),
            "field_contracts": sum(row["field_contract"] for row in subset),
        }
    payload = {
        "status": "pass" if all(item["passed"] == item["case_count"] for item in domain_summary.values()) else "fail",
        "adapter": str(adapter),
        "category_count": len(CATEGORIES),
        "domain_count": len(REPRESENTATIVE_RULES),
        "domains": domain_summary,
        "rows": rows,
        "contract": "每个板块的每种问题类型都必须进入 summary/explanation，并包含对应分析视角。",
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": payload["status"], "category_count": len(CATEGORIES), "domain_count": len(REPRESENTATIVE_RULES), "output": str(output)}, ensure_ascii=False, indent=2))
    if payload["status"] != "pass":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
