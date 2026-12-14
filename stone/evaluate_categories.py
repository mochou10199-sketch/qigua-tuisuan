"""Check that every user question category reaches a distinct report lens.

This is intentionally independent of Stone generation.  The deterministic
engines own the calculation and must never collapse 财运、事业、感情等 user
choices into one generic paragraph.  The report output is the contract that
the UI presents first; Stone receives the same category and lens as context.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from bazi import calculate_bazi  # noqa: E402
from meihua import calculate_meihua  # noqa: E402
from other_divination import calculate_liuren, calculate_liuyao, calculate_qimen  # noqa: E402
from report import build_report  # noqa: E402


CATEGORIES = ["综合", "命运", "感情", "事业", "财运", "学业", "出行", "交易", "健康参考", "失物", "选择判断"]


def _cases() -> dict[str, dict]:
    return {
        "bazi": calculate_bazi({"calendar_type": "solar", "birth_datetime": "1990-01-01T12:00", "gender": "male"}),
        "meihua": calculate_meihua({"method": "manual", "upper": 1, "lower": 8, "moving_line": 1}),
        "qimen": calculate_qimen({"datetime": "2026-10-21T10:30"}),
        "liuren": calculate_liuren({"method": "time", "datetime": "2026-10-21T10:30"}),
        "liuyao": calculate_liuyao({"method": "manual", "lines": [7, 8, 9, 6, 7, 8]}),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="验证五个板块的问题类型分流")
    parser.add_argument("--output", default=str(ROOT / "artifacts" / "category_metrics.json"))
    args = parser.parse_args()
    domains = {}
    for domain, result in _cases().items():
        rows = []
        for category in CATEGORIES:
            report = build_report(domain, result, category)
            plain = report["plain_language"]
            rows.append({
                "category": category,
                "question": plain["question"],
                "analysis_lens": report.get("analysis_lens", plain.get("analysis_lens", "")),
                "stance": plain["stance"],
                "answer": plain["answer"],
                "basis_has_category_view": any("问题视角" in item for item in plain.get("basis", [])),
            })
        domains[domain] = {
            "category_count": len(rows),
            "unique_answers": len({row["answer"] for row in rows}),
            "unique_lenses": len({row["analysis_lens"] for row in rows}),
            "all_categories_present": {category: any(row["category"] == category for row in rows) for category in CATEGORIES},
            "all_have_category_basis": all(row["basis_has_category_view"] for row in rows),
            "rows": rows,
        }
    passed = all(
        value["category_count"] == len(CATEGORIES)
        and value["unique_answers"] == len(CATEGORIES)
        and value["unique_lenses"] == len(CATEGORIES)
        and all(value["all_categories_present"].values())
        and value["all_have_category_basis"]
        for value in domains.values()
    )
    payload = {
        "status": "pass" if passed else "fail",
        "categories": CATEGORIES,
        "domain_count": len(domains),
        "domains": domains,
        "contract": "同一结构输入在不同问题类型下必须有不同的解释视角、白话结论和问题视角依据。",
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": payload["status"], "categories": len(CATEGORIES), "domains": len(domains), "output": str(output)}, ensure_ascii=False, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
