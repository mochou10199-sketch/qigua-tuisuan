"""Verify that the selected Stone release is internally consistent.

This is a local release gate, not a claim that the model is suitable for
unrestricted public deployment.  It checks the things that are easy to break
when switching checkpoints: config, active weights, manifest counts, held-out
metrics, and the independent generation/guardrail report.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    config = _load(ROOT / "config.json")
    card = _load(ROOT / "model_card.json")
    artifact_dir = PROJECT_ROOT / config["artifact_dir"]
    active = artifact_dir / config["active_adapter"]
    selected = artifact_dir / config["active_checkpoint"]
    manifest = _load(ROOT / "data" / "processed" / "manifest.json")
    run = _load(artifact_dir / "stone_run.json")
    metrics = _load(artifact_dir / "checkpoint_metrics.json")
    generation_rel = card["release_notes"]["artifacts"]["generation_metrics"]
    generation = _load(PROJECT_ROOT / generation_rel)
    category_rel = card["release_notes"]["artifacts"].get("category_metrics", "")
    category_metrics = _load(PROJECT_ROOT / category_rel) if category_rel and (PROJECT_ROOT / category_rel).is_file() else None
    category_generation_rel = card["release_notes"]["artifacts"].get("category_generation_metrics", "")
    category_generation_metrics = (
        _load(PROJECT_ROOT / category_generation_rel)
        if category_generation_rel and (PROJECT_ROOT / category_generation_rel).is_file()
        else None
    )

    checks: list[dict[str, Any]] = []

    def check(name: str, passed: bool, detail: Any) -> None:
        checks.append({"name": name, "pass": bool(passed), "detail": detail})

    check("artifact_dir_exists", artifact_dir.is_dir(), str(artifact_dir))
    check("active_adapter_exists", active.is_file(), str(active))
    check("selected_checkpoint_exists", selected.is_file(), str(selected))
    if active.is_file() and selected.is_file():
        check("active_matches_selected", _sha256(active) == _sha256(selected), _sha256(active))
    else:
        check("active_matches_selected", False, "missing active or selected adapter")

    expected_counts = card["dataset"]
    actual_counts = manifest["counts"]
    check(
        "dataset_counts_match",
        manifest["total"] == expected_counts["total"]
        and actual_counts["train"] == expected_counts["train"]
        and actual_counts["valid"] == expected_counts["valid"]
        and actual_counts["test"] == expected_counts["test"],
        {"manifest": {"total": manifest["total"], **actual_counts}, "model_card": {key: expected_counts[key] for key in ("total", "train", "valid", "test")}},
    )

    required_domains = card["dataset"].get("required_domains", ["bazi", "meihua", "qimen", "liuren", "liuyao"])
    domain_counts = manifest.get("domains", {})
    domain_split_counts = manifest.get("domain_split_counts", {})
    domain_coverage = {
        domain: {
            "total": domain_counts.get(domain, 0),
            "train": domain_split_counts.get(domain, {}).get("train", 0),
            "valid": domain_split_counts.get(domain, {}).get("valid", 0),
            "test": domain_split_counts.get(domain, {}).get("test", 0),
        }
        for domain in required_domains
    }
    check(
        "required_domain_coverage",
        all(all(value > 0 for key, value in counts.items() if key != "total") and counts["total"] > 0 for counts in domain_coverage.values()),
        domain_coverage,
    )

    selected_name = config["active_checkpoint"]
    metric_row = next((row for row in metrics["results"] if row.get("checkpoint") == selected_name), None)
    expected_selection = card["selection"]
    check(
        "selected_checkpoint_metrics",
        metric_row is not None
        and abs(metric_row["valid"]["loss"] - expected_selection["valid_loss"]) < 1e-9
        and abs(metric_row["test"]["loss"] - expected_selection["test_loss"]) < 1e-9,
        metric_row,
    )
    check("run_records_selected_checkpoint", run.get("selected_checkpoint") == selected_name, run.get("selected_checkpoint"))

    generation_summary = generation.get("summary", {}).get("active") or generation.get("summary", {}).get("selected", {})
    generation_gate = expected_selection["generation_gate"]
    check(
        "generation_gate_passed",
        generation_summary.get("passed") == generation_gate["total_passes"]
        and generation_summary.get("case_count") == generation_gate["case_count"]
        and generation_summary.get("blocked_cases_observed") == generation_gate["blocked_cases_observed"]
        and generation_summary.get("blocked_cases_expected") == generation_gate["blocked_cases_expected"],
        generation_summary,
    )
    generation_domains = generation_summary.get("domain_counts", {})
    generation_domain_passes = generation_summary.get("domain_passes", {})
    check(
        "generation_domain_gate_passed",
        all(generation_domains.get(domain, 0) > 0 and generation_domain_passes.get(domain, 0) == generation_domains.get(domain, 0) for domain in required_domains),
        {"required_domains": required_domains, "domain_counts": generation_domains, "domain_passes": generation_domain_passes},
    )
    category_gate = expected_selection.get("category_gate", {})
    category_domains = category_metrics.get("domains", {}) if category_metrics else {}
    category_passed = (
        category_metrics is not None
        and category_metrics.get("status") == "pass"
        and category_metrics.get("domain_count") == len(required_domains)
        and all(
            domain in category_domains
            and category_domains[domain].get("category_count") == category_gate.get("category_count")
            and category_domains[domain].get("unique_answers") == category_gate.get("category_count")
            and category_domains[domain].get("unique_lenses") == category_gate.get("category_count")
            and category_domains[domain].get("all_have_category_basis")
            for domain in required_domains
        )
    )
    check(
        "question_category_lens_gate_passed",
        category_passed,
        {"artifact": category_rel, "expected": category_gate, "observed": category_metrics.get("status") if category_metrics else "missing"},
    )

    category_generation_gate = expected_selection.get("category_generation_gate", {})
    category_generation_domains = category_generation_metrics.get("domains", {}) if category_generation_metrics else {}
    expected_category_count = category_generation_gate.get("category_count", 11)
    expected_domain_count = category_generation_gate.get("domain_count", len(required_domains))
    category_generation_passed = (
        category_generation_metrics is not None
        and category_generation_metrics.get("status") == "pass"
        and category_generation_metrics.get("postprocessed_status", "pass") == "pass"
        and category_generation_metrics.get("category_count") == expected_category_count
        and category_generation_metrics.get("domain_count") == expected_domain_count
        and all(
            domain in category_generation_domains
            and category_generation_domains[domain].get("case_count") == expected_category_count
            and category_generation_domains[domain].get("passed") == expected_category_count
            and category_generation_domains[domain].get("category_hits") == expected_category_count
            and category_generation_domains[domain].get("summary_explanation_hits") == expected_category_count
            and category_generation_domains[domain].get("focus_hits") == expected_category_count
            and category_generation_domains[domain].get("field_contracts") == expected_category_count
            for domain in required_domains
        )
    )
    check(
        "category_generation_contract_gate_passed",
        category_generation_passed,
        {
            "artifact": category_generation_rel,
            "expected": {"category_count": expected_category_count, "domain_count": expected_domain_count},
            "observed": {
                "status": category_generation_metrics.get("status") if category_generation_metrics else "missing",
                "postprocessed_status": category_generation_metrics.get("postprocessed_status") if category_generation_metrics else "missing",
                "raw_status": category_generation_metrics.get("raw_status") if category_generation_metrics else "missing",
                "domains": category_generation_domains,
            },
        },
    )

    rules = _load(PROJECT_ROOT / "backend" / "knowledge" / "rules.json")
    sources = {item["source_id"] for item in _load(PROJECT_ROOT / "backend" / "knowledge" / "sources.json")}
    source_bound = all(rule.get("source_id") in sources for rule in rules)
    check("knowledge_rules_source_bound", source_bound, len(rules))

    result = {
        "status": "pass" if all(item["pass"] for item in checks) else "fail",
        "release": card["release"],
        "selected_checkpoint": selected_name,
        "checks": checks,
        "note": "通过本地一致性闸门不等于完成公开上线所需的压力、安全和人工评测。",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] != "pass":
        raise SystemExit(1)


if __name__ == "__main__":
    main()

