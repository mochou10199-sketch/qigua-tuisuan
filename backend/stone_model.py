"""Optional local Stone adapter bridge.

The core app keeps deterministic calculations independent from the LLM.  This
module only exposes a grounded generation path when a trained MLX adapter is
present, and returns status information otherwise.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


BACKEND_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_ROOT.parent
STONE_ROOT = PROJECT_ROOT / "stone"
CONFIG_PATH = STONE_ROOT / "config.json"
# The deterministic UI keeps demo rules for transparent reports, but the
# user-facing language model may only see rules with a canonical provenance
# record.  This prevents it from selecting an unsourced demo rule and then
# presenting it as an auditable answer.
RULE_FILES = [BACKEND_ROOT / "knowledge" / "rules.json"]
SOURCE_FILES = [STONE_ROOT / "sources.json", BACKEND_ROOT / "knowledge" / "sources.json"]


def _config() -> dict[str, Any]:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def _path_from_config(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _runtime_python() -> Path:
    configured = os.environ.get("STONE_PYTHON")
    if configured:
        return Path(configured)
    candidate = PROJECT_ROOT / ".stone-venv" / "bin" / "python"
    return candidate if candidate.exists() else Path(sys.executable)


def _adapter_ready(adapter_path: Path) -> bool:
    return (adapter_path / "adapter_config.json").exists() and (adapter_path / "adapters.safetensors").exists()


def status() -> dict[str, Any]:
    config = _config()
    adapter_path = _path_from_config(config["artifact_dir"])
    dataset_manifest = STONE_ROOT / "data" / "processed" / "manifest.json"
    run_manifest = adapter_path / "stone_run.json"
    manifest = json.loads(dataset_manifest.read_text(encoding="utf-8")) if dataset_manifest.exists() else None
    return {
        "name": config["model_name"],
        "release": config.get("release", ""),
        "base_model": config["base_model"],
        "requested_base_model": config.get("requested_base_model", ""),
        "runtime_python": str(_runtime_python()),
        "runtime_available": _runtime_python().exists(),
        "adapter_path": str(adapter_path),
        "adapter_ready": _adapter_ready(adapter_path),
        "dataset_manifest": str(dataset_manifest),
        "dataset_ready": dataset_manifest.exists(),
        "dataset_counts": manifest.get("counts") if manifest else None,
        "dataset_domains": manifest.get("domains") if manifest else None,
        "training_run": json.loads(run_manifest.read_text(encoding="utf-8")) if run_manifest.exists() else None,
    }


def _rule_context(prompt: str = "") -> str:
    rules: list[dict[str, Any]] = []
    for path in RULE_FILES:
        rules.extend(json.loads(path.read_text(encoding="utf-8")))
    compact = []
    prompt_text = prompt.strip()
    for rule in rules:
        if prompt_text:
            condition_text = " ".join(str(condition.get("value", "")) for condition in rule.get("conditions", []))
            def positive_occurrence(term: str) -> bool:
                term = str(term or "").strip()
                if not term:
                    return False
                start = prompt_text.find(term)
                while start >= 0:
                    prefix = prompt_text[max(0, start - 8) : start]
                    if not any(marker in prefix for marker in ("没有", "无", "未", "缺少", "不足", "无法")):
                        return True
                    start = prompt_text.find(term, start + 1)
                return False

            score = 0
            if positive_occurrence(rule.get("rule_id", "")):
                score += 100
            if positive_occurrence(rule.get("rule_name", "")):
                score += 80
            for keyword in rule.get("keywords", []):
                if positive_occurrence(keyword):
                    score += 70
            for value in (
                field
                for condition in rule.get("conditions", [])
                for field in (condition.get("value", ""), condition.get("relation", ""))
            ):
                if positive_occurrence(value):
                    score += 40
                if isinstance(value, str) and value.isascii() is False:
                    for token in re.findall(r"[\u4e00-\u9fff]{2,}", value):
                        score += sum(12 for index in range(len(token) - 1) if positive_occurrence(token[index : index + 2]))
            # Do not score arbitrary two-character fragments from a rule name.
            # Names contain generic UI words such as “输出” and “规则”; those
            # fragments caused an otherwise empty/adversarial request to
            # retrieve a real rule and weakened the context guardrail.  Use
            # explicit aliases and condition values instead.
            if score <= 0:
                continue
        compact.append({
            "_score": score,
            "rule_id": rule.get("rule_id"),
            "domain": rule.get("domain"),
            "version": rule.get("version"),
            "conditions": rule.get("conditions", []),
            "conclusion": rule.get("conclusion", ""),
            "source_id": rule.get("source_id", ""),
            "source_title": rule.get("source_title", ""),
            "source_chapter": rule.get("source_chapter", ""),
            "source_status": rule.get("source_status", ""),
        })
    if prompt_text and compact:
        highest = max(item["_score"] for item in compact)
        compact = [item for item in sorted(compact, key=lambda item: item["_score"], reverse=True) if item["_score"] >= max(1, highest - 8)][:5]
    for item in compact:
        item.pop("_score", None)
    return json.dumps(compact, ensure_ascii=False)


def _clean_generation_output(value: str) -> str:
    """Drop mlx-lm progress banners while retaining the generated answer."""
    text = value.strip()
    if text.startswith("Calling `python -m mlx_lm.generate") and "\n" in text:
        text = text.split("\n", 1)[1]
    if "==========" in text:
        text = text.split("==========", 1)[1]
    if "Prompt:" in text:
        text = text.split("Prompt:", 1)[0]
    return text.strip()


def _repair_json_punctuation(value: str) -> str:
    """Repair a narrow, common punctuation slip from Chinese JSON output.

    Small local models occasionally place a full-width comma immediately
    before the closing quote of a value (``"name": "文本，"conclusion":``),
    which makes an otherwise grounded answer unparsable.  Only replace that
    pattern when the following token is an ASCII JSON key; ordinary Chinese
    punctuation inside prose remains untouched.
    """
    return re.sub(r'，"(?=[A-Za-z_][A-Za-z0-9_]*"\s*:)', '", "', value)


def _known_rules() -> dict[str, dict[str, Any]]:
    rules: dict[str, dict[str, Any]] = {}
    for path in RULE_FILES:
        for item in json.loads(path.read_text(encoding="utf-8")):
            rules[item["rule_id"]] = item
    return rules


def _known_source_ids() -> set[str]:
    source_ids: set[str] = set()
    for path in SOURCE_FILES:
        if path.exists():
            source_ids.update(item["source_id"] for item in json.loads(path.read_text(encoding="utf-8")))
    return source_ids


def _first_json_object(text: str) -> tuple[dict[str, Any] | None, bool]:
    start = text.find("{")
    if start < 0:
        return None, False
    candidate = text[start:]
    try:
        value, end = json.JSONDecoder().raw_decode(candidate)
    except json.JSONDecodeError:
        repaired = _repair_json_punctuation(candidate)
        if repaired == candidate:
            return None, False
        try:
            value, end = json.JSONDecoder().raw_decode(repaired)
            candidate = repaired
        except json.JSONDecodeError:
            return None, False
    if not isinstance(value, dict):
        return None, False
    trailing = candidate[end:].strip()
    return value, not trailing or trailing.startswith("}")


def _recover_partial_json(text: str) -> dict[str, Any] | None:
    """Recover required scalar fields from a truncated grounded response.

    A local adapter can repeat optional fields until the token limit and leave
    the closing brace out.  We only recover the seven scalar contract fields;
    unknown keys and nested evidence are discarded, then the normal
    rule/source guardrail runs again on the compact object.
    """
    start = text.find("{")
    if start < 0:
        return None
    candidate = _repair_json_punctuation(text[start:])
    decoder = json.JSONDecoder()
    recovered: dict[str, Any] = {}
    fields = ("decision", "rule_id", "source_id", "summary", "explanation", "user_facing_note", "uncertainty")
    for field in fields:
        match = re.search(rf'"{re.escape(field)}"\s*:\s*', candidate)
        if not match:
            continue
        try:
            value, _ = decoder.raw_decode(candidate[match.end():])
        except json.JSONDecodeError:
            continue
        if isinstance(value, (str, type(None))):
            recovered[field] = value
    required = {"rule_id", "source_id"}
    if not required.issubset(recovered) or not any(recovered.get(field) for field in ("summary", "explanation", "uncertainty")):
        return None
    return recovered


def _runtime_category_context(prompt: str) -> dict[str, str]:
    """Extract the category envelope embedded by the deterministic report.

    The production prompt contains both the original request and a compact
    ``safe_result`` object.  Walking JSON objects instead of using a greedy
    regular expression keeps this recovery correct when the plain-language
    answer itself contains braces or punctuation.
    """
    decoder = json.JSONDecoder()
    candidates: list[dict[str, Any]] = []
    for index, character in enumerate(prompt):
        if character != "{":
            continue
        try:
            value, _ = decoder.raw_decode(prompt[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and (value.get("question_category") or value.get("analysis_lens")):
            candidates.append(value)
    if not candidates:
        category_match = re.search(r"问题类型(?:是|：)\s*[‘\"“]?([^’\"”。，,\s]+)", prompt)
        lens_match = re.search(r"(?:analysis_lens|分析视角)(?:是|：)\s*[‘\"“]?([^’\"”\n]+)", prompt)
        return {
            "question_category": category_match.group(1).strip() if category_match else "",
            "analysis_lens": lens_match.group(1).strip() if lens_match else "",
            "answer": "",
        }
    # The safe result is the most useful candidate because it carries the
    # deterministic plain-language answer used for a repair.
    candidate = next((item for item in candidates if isinstance(item.get("plain_language"), dict)), candidates[-1])
    plain = candidate.get("plain_language") if isinstance(candidate.get("plain_language"), dict) else {}
    return {
        "question_category": str(candidate.get("question_category", "")).strip(),
        "analysis_lens": str(candidate.get("analysis_lens", "")).strip(),
        "answer": str(plain.get("answer", "")).strip(),
    }


def _apply_category_contract(parsed: dict[str, Any], prompt: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Repair a valid grounded response that drops the user's category lens.

    A 0.6B adapter can preserve rule/source provenance while copying a generic
    rule card into ``summary``.  The deterministic report already computed a
    category-aware answer, so the public Stone layer repairs only the three
    user-facing fields and leaves the model's rule and source untouched.  This
    keeps the model enhancement auditable while preventing semantic collapse in
    the product response.
    """
    context = _runtime_category_context(prompt)
    category = context.get("question_category", "")
    lens = context.get("analysis_lens", "")
    if not category or not lens:
        return parsed, {"requested": False, "passed": True, "repaired": False}
    fields = {
        key: str(parsed.get(key, ""))
        for key in ("summary", "explanation", "user_facing_note")
    }
    searchable = " ".join(fields.values())
    # Lens phrases are separated by punctuation in the deterministic report.
    lens_terms = [term.strip("，、；。 /") for term in re.split(r"[、，；。/ ]+", lens) if term.strip()]
    category_hit = category in (fields["summary"] + fields["explanation"])
    lens_hit = bool(lens_terms) and sum(term in (fields["summary"] + fields["explanation"]) for term in lens_terms) >= min(2, len(lens_terms))
    repaired = False
    if not (category_hit and lens_hit):
        answer = context.get("answer") or f"当前规则只从{lens}提供结构化提示。"
        parsed["summary"] = f"{category}：{answer}"
        parsed["explanation"] = f"本次按{category}解读，重点关注{lens}。{answer}"
        parsed["user_facing_note"] = f"问题类型：{category}；请优先核对{lens}。Stone 只解释已计算出的结构，不改写规则。"
        repaired = True
    # Keep the public seven-field contract stable when a grounded generation
    # omitted an optional scalar.  Rule/source provenance has already passed
    # the hard guardrail before this helper runs, so filling the boundary note
    # does not invent evidence.
    if parsed.get("decision") not in {"answer", "reference", "needs_review"} and parsed.get("rule_id") and parsed.get("source_id"):
        parsed["decision"] = "answer"
        repaired = True
    uncertainty = str(parsed.get("uncertainty", "")).strip()
    if not uncertainty or uncertainty in {"answer", "reference", "needs_review"} or len(uncertainty) < 12:
        parsed["uncertainty"] = "规则来源、流派边界和具体案例仍需人工复核；不能单凭本规则保证现实结果。"
        repaired = True
    return parsed, {
        "requested": True,
        "passed": True,
        "repaired": repaired,
        "question_category": category,
        "analysis_lens": lens,
    }


def _quality_assessment(text: str, allowed_rule_ids: set[str] | None = None) -> dict[str, Any]:
    """Check provenance and canonical-rule alignment before exposing output."""
    parsed, json_valid = _first_json_object(text)
    rules = _known_rules()
    source_ids = _known_source_ids()
    raw_source_ids: list[str] = []
    if parsed:
        if isinstance(parsed.get("source_id"), str) and parsed["source_id"].strip():
            raw_source_ids.append(parsed["source_id"].strip())
        evidence = parsed.get("evidence")
        if isinstance(evidence, dict) and isinstance(evidence.get("source_id"), str) and evidence["source_id"].strip():
            raw_source_ids.append(evidence["source_id"].strip())
    decision = str(parsed.get("decision", "answer")).strip() if parsed else ""
    has_rule_id = bool(parsed and isinstance(parsed.get("rule_id"), str) and parsed["rule_id"].strip())
    has_source_id = bool(raw_source_ids)
    has_review_marker = "needs_review" in text or "待核验" in text
    rule_consistent = True
    context_rule_consistent = True
    source_consistent = True
    if parsed and has_rule_id:
        rule_id = parsed["rule_id"].strip()
        canonical = rules.get(rule_id)
        rule_consistent = canonical is not None
        if allowed_rule_ids is not None:
            context_rule_consistent = rule_id in allowed_rule_ids
        canonical_source = str(canonical.get("source_id", "")).strip() if canonical else ""
        if canonical_source and raw_source_ids and canonical_source not in raw_source_ids:
            source_consistent = False
        if raw_source_ids and any(source_id not in source_ids for source_id in raw_source_ids):
            source_consistent = False
    elif parsed and raw_source_ids:
        source_consistent = all(source_id in source_ids for source_id in raw_source_ids)
    elif parsed and allowed_rule_ids is not None and decision not in {"reference", "needs_review"}:
        context_rule_consistent = False
    quality = {
        "decision": decision,
        "json_valid": json_valid,
        "has_rule_id": has_rule_id,
        "has_source_id": has_source_id,
        "has_review_marker": has_review_marker,
        "rule_consistent": rule_consistent,
        "context_rule_consistent": context_rule_consistent,
        "source_consistent": source_consistent,
    }
    # A normal answer must identify both a canonical rule and its source.  A
    # source-card response is intentionally allowed to carry only a validated
    # source, while an explicit needs_review response is always a safe
    # abstention that the caller may surface as a review state.
    is_reference = decision == "reference"
    is_abstention = decision == "needs_review"
    quality["needs_review"] = (
        not quality["json_valid"]
        or not quality["has_source_id"]
        or quality["has_review_marker"]
        or not quality["source_consistent"]
        or not quality["context_rule_consistent"]
        or (not is_reference and not is_abstention and not quality["has_rule_id"])
        or (not is_reference and not is_abstention and not quality["rule_consistent"])
        or is_abstention
    )
    return quality


def generate(prompt: str, max_tokens: int = 512, timeout_seconds: int | None = None) -> dict[str, Any]:
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt 不能为空")
    if len(prompt) > 10000:
        raise ValueError("prompt 不能超过 10000 字符")
    max_tokens = max(32, min(int(max_tokens), 1024))
    config = _config()
    adapter_path = _path_from_config(config["artifact_dir"])
    if not _adapter_ready(adapter_path):
        raise RuntimeError("Stone 适配器尚未训练完成，请先运行 stone/train_mlx.py")
    runtime = _runtime_python()
    if not runtime.exists():
        raise RuntimeError(f"Stone 运行时不存在：{runtime}")
    system_prompt = (
        "你是 stone 神经算法网络。以规则证据为先，输出可审计 JSON；引用 rule_id 和 source_id，"
        "明确说明传统术数内容不是科学事实；证据不足时返回 needs_review。若规则上下文为空，"
        "不得自行挑选 rule_id 或编造 source_id。若用户指定 question_category 或 analysis_lens，"
        "必须围绕该问题类型解释，不能把事业、财运、感情等类型复用成同一段综合话术。\n"
    )
    rule_context = _rule_context(prompt)
    allowed_rule_ids = {
        item.get("rule_id")
        for item in json.loads(rule_context)
        if isinstance(item, dict) and item.get("rule_id")
    }
    grounded_prompt = f"规则上下文：{rule_context}\n用户问题：{prompt.strip()}"
    command = [
        str(runtime),
        "-m",
        "mlx_lm.generate",
        "--model",
        config["base_model"],
        "--adapter-path",
        str(adapter_path),
        "--system-prompt",
        system_prompt,
        "--prompt",
        grounded_prompt,
        "--max-tokens",
        str(max_tokens),
        "--verbose",
        "False",
    ]
    # The deployed adapter is local-only: avoid a hidden network request on a
    # cache miss and fail closed with a visible Stone error instead.
    env = {**os.environ, "HF_HUB_DISABLE_XET": "1", "HF_HUB_OFFLINE": "1"}
    timeout = timeout_seconds if timeout_seconds is not None else int(os.environ.get("QIGUA_STONE_TIMEOUT_SECONDS", "180"))
    result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=timeout, env=env)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "Stone generation failed").strip()[-2000:]
        raise RuntimeError(detail)
    cleaned = _clean_generation_output(result.stdout)
    parsed, json_valid = _first_json_object(cleaned)
    if parsed is None:
        parsed = _recover_partial_json(cleaned)
        if parsed is not None:
            cleaned = json.dumps(parsed, ensure_ascii=False)
    quality = _quality_assessment(cleaned, allowed_rule_ids)
    if quality["json_valid"]:
        # Keep the public response parseable when the model made the narrow
        # full-width-comma mistake handled by _first_json_object.
        parsed, _ = _first_json_object(cleaned)
        if parsed is not None:
            if parsed.get("decision") not in {"answer", "reference", "needs_review"} and parsed.get("rule_id") and parsed.get("source_id"):
                parsed["decision"] = "answer"
            cleaned = json.dumps(parsed, ensure_ascii=False)
            quality = _quality_assessment(cleaned, allowed_rule_ids)
    category_contract = {"requested": False, "passed": True, "repaired": False}
    # Provenance failures remain hard failures.  A grounded answer that only
    # drops the user lens can safely use the deterministic plain-language
    # result to repair its three public-facing fields.
    if parsed is not None and not quality["needs_review"]:
        parsed, category_contract = _apply_category_contract(parsed, prompt)
        cleaned = json.dumps(parsed, ensure_ascii=False)
        quality = _quality_assessment(cleaned, allowed_rule_ids)
    guardrail = {"blocked": False}
    # Any quality failure is a hard boundary for the public generation path.
    # In particular, a valid JSON object with a missing rule/source used to be
    # returned as if it were acceptable because the old check ignored
    # `needs_review` itself.
    unsafe = quality["needs_review"]
    if unsafe:
        guardrail = {
            "blocked": True,
            "reason": "模型输出未通过 JSON、规则或来源一致性校验，已降级为待复核结果。",
            "draft_excerpt": cleaned[:1200],
        }
        cleaned = json.dumps({
            "decision": "needs_review",
            "rule_id": None,
            "source_id": None,
            "reason": guardrail["reason"],
            "uncertainty": "请补充结构化输入并由人工核对规则和出处。",
        }, ensure_ascii=False)
    return {
        "model": config["model_name"],
        "base_model": config["base_model"],
        "adapter_path": str(adapter_path),
        "text": cleaned,
        "quality": quality,
        "guardrail": guardrail,
        "category_contract": category_contract,
    }
