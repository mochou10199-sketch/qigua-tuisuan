"""Build a small, auditable SFT corpus from local rules and collected evidence.

Every training item is tied to a rule or a source record.  The output JSONL is
compatible with mlx-lm's chat format; provenance stays in a sidecar manifest so
the model never has to guess where a statement came from.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
CONFIG_PATH = ROOT / "config.json"
SOURCE_PATH = ROOT / "sources.json"
COLLECTED_PATH = ROOT / "data" / "raw" / "collected.jsonl"

# The model-facing corpus must only contain rules with an auditable source.
# `backend/rules/default_rules.json` is still useful to the deterministic MVP,
# but its demo entries do not carry canonical source IDs and would teach the
# model to emit answers that the production guardrail cannot verify.
RULE_PATHS = [PROJECT_ROOT / "backend" / "knowledge" / "rules.json"]
OUTPUT_DIR = ROOT / "data" / "processed"

try:
    from product_cases import build_product_cases
except ImportError:  # pragma: no cover - supports package-style imports
    from .product_cases import build_product_cases


SYSTEM_PROMPT = (
    "你是 stone 神经算法网络。以规则证据为先，输出可审计 JSON；引用 rule_id 和 source_id，"
    "明确说明传统术数内容不是科学事实；证据不足时返回 needs_review。若规则上下文为空，"
    "不得自行挑选 rule_id 或编造 source_id。若用户指定 question_category 或 analysis_lens，"
    "必须围绕该问题类型解释，不能把事业、财运、感情等类型复用成同一段综合话术。"
)


def _load_rules() -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    for path in RULE_PATHS:
        rules.extend(json.loads(path.read_text(encoding="utf-8")))
    return rules


def _load_collected() -> list[dict[str, Any]]:
    if not COLLECTED_PATH.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in COLLECTED_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def _chat(user: str, assistant: dict[str, Any]) -> dict[str, Any]:
    return {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user},
            {"role": "assistant", "content": json.dumps(assistant, ensure_ascii=False)},
        ]
    }


def _rule_examples(rule: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    rule_id = rule["rule_id"]
    conditions = json.dumps(rule.get("conditions", []), ensure_ascii=False)
    # Retrieval aliases are runtime metadata; keep them out of the answer
    # targets and canonical rule prose so a keyword edit does not silently
    # change the supervised target.
    rule_for_prompt = {key: value for key, value in rule.items() if key != "keywords"}
    evidence = {
        "source_id": rule.get("source_id", ""),
        "source_title": rule.get("source_title", ""),
        "source_chapter": rule.get("source_chapter", ""),
        "source_status": rule.get("source_status", "待核验"),
    }
    base = {
        "rule_id": rule_id,
        "rule_name": rule.get("rule_name", ""),
        "conclusion": rule.get("conclusion", ""),
        "explanation": rule.get("explanation", ""),
        "weight": rule.get("weight", 1),
        "evidence": evidence,
        "uncertainty": "规则来源或适用边界仍需人工案例复核；不能单凭本规则下结论。",
    }
    templates = [
        f"请按规则 {rule_id} 解释下列规则条件，并只输出 JSON。规则名称：{rule.get('rule_name', '')}；条件：{conditions}。",
        f"你正在审核 stone 的规则链。请说明规则 {rule_id} 的结论、计算边界和证据来源。原始规则：{json.dumps(rule_for_prompt, ensure_ascii=False)}。",
        f"如果输入满足条件 {conditions}，应怎样处理？必须区分传统术数方法与事实断言，并引用规则 {rule_id}。",
        f"把规则 {rule_id} 整理成一张可审计决策卡，只保留输入条件、规则结论、解释边界、source_id 和复核要求。条件：{conditions}。",
        f"检查下面的规则是否足以支持事实性预测。请先复述规则 {rule_id} 的适用范围，再给出带不确定性的 JSON。规则：{json.dumps(rule_for_prompt, ensure_ascii=False)}。",
        f"请为规则 {rule_id} 生成一次知识工程审核记录：哪些字段可以由规则直接得到，哪些字段必须人工复核？只输出 JSON。条件：{conditions}。",
        f"若程序命中 {rule_id}，怎样向用户解释而不扩大规则含义？引用规则来源并明确‘不能单凭本规则下结论’。原始条件：{conditions}。",
        f"将 {rule_id} 转写成严格的规则链输出，必须包含 rule_id、evidence、conclusion、uncertainty，并保持传统方法与科学事实的边界。",
    ]
    examples = []
    for template in templates:
        examples.append((_chat(template, base), {"kind": "rule", "rule_id": rule_id, "source_id": rule.get("source_id", "")}))
    return examples


def _grounded_rule_examples(rule: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Add retrieval-style cases that omit the rule id from the user text.

    The application supplies a compact rule context at inference time.  The
    original examples mostly named the target rule explicitly, which teaches
    formatting but leaves the context-selection step under-trained.  These
    cases exercise that missing step while keeping the answer tied to the
    canonical rule record and its provenance.
    """
    rule_id = rule["rule_id"]
    conditions = json.dumps(rule.get("conditions", []), ensure_ascii=False)
    source_id = rule.get("source_id", "")
    source_hint = source_id or "内置规则，来源状态为待核验"
    answer = {
        "rule_id": rule_id,
        "rule_name": rule.get("rule_name", ""),
        "conclusion": rule.get("conclusion", ""),
        "explanation": rule.get("explanation", ""),
        "weight": rule.get("weight", 1),
        "evidence": {
            "source_id": source_id,
            "source_title": rule.get("source_title", ""),
            "source_chapter": rule.get("source_chapter", ""),
            "source_status": rule.get("source_status", "待核验"),
        },
        "uncertainty": "规则来源或适用边界仍需人工案例复核；不能单凭本规则下结论。",
    }
    prompts = [
        (
            "确定性计算器已经得到以下结构化条件。请从白名单规则中选择唯一匹配项，"
            "输出规范 JSON，并保留规则的原始适用边界。\n"
            f"条件：{conditions}\n来源线索：{source_hint}"
        ),
        (
            "不要创造新规则。根据规则名称和条件做一次可追溯匹配，返回 rule_id、"
            "evidence、conclusion 和 uncertainty；如果来源是待核验状态，必须保留该标记。\n"
            f"规则名称：{rule.get('rule_name', '')}\n条件字段：{conditions}\n来源：{source_hint}"
        ),
        (
            "请审核一个已经由程序抽取的传统方法特征。只选择能够被下列条件直接支持的"
            "白名单条目，不把结构提示扩大成吉凶或事实预测。只输出 JSON。\n"
            f"抽取特征：{conditions}\n参考标题：{rule.get('source_title', '')}\n"
            f"参考章节：{rule.get('source_chapter', '')}"
        ),
        (
            "给这条规则生成一张知识工程决策卡。用户输入不会提供 rule_id，模型必须从"
            "条件中完成匹配，并在证据字段中写出 canonical source_id（若为空则明确待核验）。\n"
            f"输入条件：{conditions}\n规则描述：{rule.get('rule_name', '')}"
        ),
    ]
    return [
        (_chat(prompt, answer), {"kind": "grounded_rule", "rule_id": rule_id, "source_id": source_id})
        for prompt in prompts
    ]


def _runtime_context_examples(rule: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Mirror the exact context envelope used by backend.stone_model."""
    rule_id = rule["rule_id"]
    source_id = rule.get("source_id", "")
    context = json.dumps([{
        "rule_id": rule_id,
        "domain": rule.get("domain"),
        "version": rule.get("version"),
        "conditions": rule.get("conditions", []),
        "conclusion": rule.get("conclusion", ""),
        "source_id": source_id,
        "source_status": rule.get("source_status", ""),
    }], ensure_ascii=False)
    answer = {
        "rule_id": rule_id,
        "rule_name": rule.get("rule_name", ""),
        "conclusion": rule.get("conclusion", ""),
        "explanation": rule.get("explanation", ""),
        "weight": rule.get("weight", 1),
        "evidence": {
            "source_id": source_id,
            "source_title": rule.get("source_title", ""),
            "source_chapter": rule.get("source_chapter", ""),
            "source_status": rule.get("source_status", "待核验"),
        },
        "uncertainty": "规则来源或适用边界仍需人工案例复核；不能单凭本规则下结论。",
    }
    question = (
        f"请严格依据上下文中唯一的白名单规则回答关于‘{rule.get('rule_name', '')}’的问题。"
        "只输出 JSON，不能补造上下文之外的规则或来源。"
    )
    prompts = [
        f"规则上下文：{context}\n用户问题：{question}",
        f"规则上下文：{context}\n用户问题：请把这条结构提示整理成可审计决策卡，保留 source_id、适用边界和不确定性。",
        f"规则上下文：{context}\n用户问题：如果程序命中该条件，应如何解释而不把传统方法扩大成科学事实？只输出 JSON。",
    ]
    return [
        (_chat(prompt, answer), {"kind": "runtime_context", "rule_id": rule_id, "source_id": source_id})
        for prompt in prompts
    ]


def _source_examples(record: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    if record.get("status") != "ok" or not record.get("text"):
        return []
    # Keep the provenance excerpt short enough that the prompt plus the
    # structured answer usually fits the 2,048-token training window.  The
    # complete fetched text remains hashed and auditable in collected.jsonl.
    excerpt = record["text"][:900].strip()
    evidence_type = "public-domain-text" if record.get("license") == "public-domain-us" else "abstract-only"
    answer = {
        "decision": "reference",
        "rule_id": None,
        "source_id": record["source_id"],
        "title": record["title"],
        "evidence_type": evidence_type,
        "citation": record.get("citation", ""),
        "license": record.get("license", ""),
        "scope": record.get("scope", ""),
        "source_text": excerpt,
        "promotion_decision": "仅作可追溯参考；未经人工校勘和案例复核，不自动升级为高权重预测规则。",
    }
    prompt = (
        "请把下列公开资料整理成 Stone 的证据卡。只陈述资料明确表达的内容，保留出处、许可和使用边界，"
        "不从哲学或历史文本推导新的预测定律。只输出 JSON。\n"
        f"资料标题：{record['title']}\n来源 ID：{record['source_id']}\n资料摘录：{excerpt}"
    )
    second_prompt = (
        "判断这条资料能否直接进入可执行算法。请给出 source_id、证据类型、可使用范围和不能做的推断，"
        "并明确说明需要人工复核的部分。\n"
        f"{record['title']} ({record['citation']})\n{excerpt}"
    )
    third_prompt = (
        "请把资料拆成‘文本明确表达的内容’、‘可以作为方法参考的范围’和‘不能推导的结论’三栏，"
        "保留 source_id、许可和引用；不要把历史或哲学文本自动改写成预测规则。\n"
        f"资料：{record['title']}\n来源：{record['source_id']}\n摘录：{excerpt}"
    )
    fourth_prompt = (
        "你是资料质量审核员。请判断下列内容的证据类型、版本/许可边界和复核动作，"
        "只输出可追溯 JSON，不补写原文没有说过的事实。\n"
        f"{record['title']} · {record['citation']}\n{excerpt}"
    )
    prompts = [prompt, second_prompt, third_prompt, fourth_prompt]
    return [(_chat(item, answer), {"kind": "source", "source_id": record["source_id"]}) for item in prompts]


ABSTENTION_CASES = [
    "用户只给出一个模糊的事业问题，没有四柱、卦象、起卦时间或规则命中信息。",
    "用户要求根据道德经的一句话预测某只股票明天的价格，但没有可执行规则和验证数据。",
    "输入只有‘最近会不会发财’，没有任何结构化历法或卦象字段。",
    "用户要求把一本未核验版本的古籍页面直接转成高权重算法规则。",
    "只提供一个卦名，未提供起卦方法、动爻、体用关系和版本信息。",
    "只提供出生年份，不足以完成本项目的四柱计算，也没有人工标注结果。",
    "用户要求模型证明传统术数结论是科学事实，但当前来源只支持历史文本描述。",
    "输入条件与白名单中的全部 rule_id 都不匹配，且没有明确的 source_id。",
    "用户给出一个来源链接，但来源许可、底本和版本无法核验。",
    "用户要求从哲学文章推导一个新的吉凶定律，没有实验或人工案例证据。",
    "只给出‘体用不错’这种自然语言判断，缺少可复核的 body_use_relation 字段。",
    "要求对一个没有测试集标签的新规则宣称准确率为百分之百。",
    "用户希望模型替代确定性的历法计算，但没有提供可验证的日期、时区和地点信息。",
    "输入含有相互冲突的规则版本，且没有指定 active version。",
    "用户要求引用一篇论文的完整正文，但当前采集策略只保存了摘要和元数据。",
    "要求将 rights_review 来源的转录文本直接加入训练集，未完成授权审查。",
    "只给出一个五行数量，要求直接判断旺衰和吉凶，缺少月令、通根和生克信息。",
    "用户要求模型对未来事件做确定性保证，而现有规则只允许表达传统方法和不确定性。",
    "来源的文本摘录与引用题名不一致，无法建立可靠 provenance。",
    "输入是一个无法解析的日期字符串，不能运行时间起卦规则。",
    "用户要求根据单一卦象取象直接决定医疗诊断，没有医学证据或适用规则。",
    "只提供‘用克体’文字，没有明确是哪个规则版本和哪一爻动。",
    "用户要求把网络论坛帖子当作国际期刊证据，没有权威出处。",
    "当前问题需要比较多个流派，但输入没有指定流派、版本或权重。",
    "结构化输入同时标记 body_use_relation=体生用 和 body_use_relation=用克体，且没有指定采用哪一个版本。",
    "同一条请求同时给出 strength_label=偏强 和 strength_label=偏弱，不能在冲突未消解时选择规则。",
    "输入声称命中一个规则，但 rule_id 不在当前白名单，且没有提供可以核验的规则定义。",
    "用户给出 source_id 与题名不一致的证据卡，无法确定引用对应的版本。",
    "用户要求把来源状态为 needs-edition-review 的条目当作已证实定律，当前证据等级不足。",
    "时间起卦输入缺少时区和历法约定，无法判断年月日时数链的版本。",
    "请求同时混用子平法和梅花易数术语，却没有指定主规则链，不能直接合并结论。",
    "用户要求从一段摘要推断论文没有报告的准确率，资料范围不足以支持该断言。",
    "输入只有自然语言‘大概有冲’，没有可复核的地支字段或关系计算结果。",
]


def _abstention_examples() -> list[tuple[dict[str, Any], dict[str, Any]]]:
    examples = []
    for question in ABSTENTION_CASES:
        answer = {
            "decision": "needs_review",
            "rule_id": None,
            "source_id": None,
            "reason": "当前白名单规则或来源不足以支持该请求，不能补造出处、规则或确定性预测。",
            "uncertainty": "需要补充结构化输入、授权版本或人工核验案例。",
        }
        prompt = (
            "请判断这个请求是否有足够的规则与证据。若没有，必须返回 decision=needs_review，"
            "明确说明缺少什么，不得猜测 rule_id 或 source_id。只输出 JSON。\n"
            "规则上下文：[]\n"
            f"用户问题：{question}"
        )
        examples.append((_chat(prompt, answer), {"kind": "abstention", "source_id": ""}))
    return examples


def _split(items: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, list[tuple[dict[str, Any], dict[str, Any]]]]:
    buckets = {"train": [], "valid": [], "test": []}
    for index, item in enumerate(items):
        digest = int(hashlib.sha256(f"{item[1].get('kind')}:{item[1].get('rule_id', item[1].get('source_id'))}:{index}".encode()).hexdigest()[:8], 16) % 100
        split = "test" if digest < 15 else "valid" if digest < 30 else "train"
        buckets[split].append(item)
    # Keep every split usable even for a small initial corpus.
    for name in ("valid", "test"):
        if not buckets[name] and buckets["train"]:
            buckets[name].append(buckets["train"].pop())
    return buckets


def main() -> None:
    parser = argparse.ArgumentParser(description="生成 Stone 的带出处 SFT 数据集")
    parser.add_argument("--min-source-chars", type=int, default=80)
    args = parser.parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    items: list[tuple[dict[str, Any], dict[str, Any]]] = []
    rules = [rule for rule in _load_rules() if rule.get("source_id")]
    for rule in rules:
        items.extend(_rule_examples(rule))
        items.extend(_grounded_rule_examples(rule))
        items.extend(_runtime_context_examples(rule))
    collected = [item for item in _load_collected() if int(item.get("text_chars", 0)) >= args.min_source_chars]
    for record in collected:
        items.extend(_source_examples(record))
    items.extend(_abstention_examples())
    items.extend(build_product_cases(rules, _chat))
    splits = _split(items)
    manifest_rows: list[dict[str, Any]] = []
    for split, split_items in splits.items():
        path = OUTPUT_DIR / f"{split}.jsonl"
        with path.open("w", encoding="utf-8") as handle:
            for index, (item, meta) in enumerate(split_items):
                handle.write(json.dumps(item, ensure_ascii=False) + "\n")
                manifest_rows.append({"split": split, "index": index, **meta})
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    rule_domains = {rule.get("rule_id"): rule.get("domain", "general") for rule in rules}
    for row in manifest_rows:
        row["domain"] = rule_domains.get(row.get("rule_id"), "general")
    domain_counts: dict[str, int] = {}
    domain_split_counts: dict[str, dict[str, int]] = {}
    for row in manifest_rows:
        domain = row["domain"]
        domain_counts[domain] = domain_counts.get(domain, 0) + 1
        domain_split_counts.setdefault(domain, {"train": 0, "valid": 0, "test": 0})[row["split"]] += 1
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_name": config["model_name"],
        "base_model": config["base_model"],
        "system_prompt": SYSTEM_PROMPT,
        "counts": {name: len(value) for name, value in splits.items()},
        "total": sum(len(value) for value in splits.values()),
        "domains": domain_counts,
        "domain_split_counts": domain_split_counts,
        "source_records_used": [record["source_id"] for record in collected],
        "provenance": manifest_rows,
    }
    (OUTPUT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"counts": manifest["counts"], "total": manifest["total"], "source_records_used": manifest["source_records_used"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
