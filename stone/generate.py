"""Generate a grounded answer from the Stone adapter."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
CONFIG_PATH = ROOT / "config.json"
RULE_FILES = [PROJECT_ROOT / "backend" / "rules" / "default_rules.json", PROJECT_ROOT / "backend" / "knowledge" / "rules.json"]


def _rule_context(prompt: str = "") -> str:
    rules: list[dict] = []
    for path in RULE_FILES:
        rules.extend(json.loads(path.read_text(encoding="utf-8")))
    rows = []
    prompt_text = prompt.strip()
    for rule in rules:
        if prompt_text:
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
            for token in re.findall(r"[\u4e00-\u9fff]{2,}", str(rule.get("rule_name", ""))):
                score += sum(4 for index in range(len(token) - 1) if positive_occurrence(token[index : index + 2]))
            if score <= 0:
                continue
        rows.append({
            "_score": score,
            "rule_id": rule.get("rule_id"),
            "domain": rule.get("domain"),
            "version": rule.get("version"),
            "conditions": rule.get("conditions", []),
            "conclusion": rule.get("conclusion", ""),
            "source_id": rule.get("source_id", ""),
            "source_status": rule.get("source_status", ""),
        })
    if prompt_text and rows:
        highest = max(item["_score"] for item in rows)
        rows = [item for item in sorted(rows, key=lambda item: item["_score"], reverse=True) if item["_score"] >= max(1, highest - 8)][:5]
    for item in rows:
        item.pop("_score", None)
    return json.dumps(rows, ensure_ascii=False)


def main() -> None:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description="使用 Stone 适配器生成规则可追溯回答")
    parser.add_argument("prompt")
    parser.add_argument("--model", default=config["base_model"])
    parser.add_argument("--adapter-path", default=config["artifact_dir"])
    parser.add_argument("--max-tokens", type=int, default=512)
    args = parser.parse_args()
    adapter_path = Path(args.adapter_path)
    if not adapter_path.is_absolute():
        adapter_path = ROOT.parent / adapter_path
    system = (
        "你是 stone 神经算法网络。必须以规则证据为先，输出可审计 JSON；引用 rule_id、source_id，"
        "明确说明传统术数内容不是科学事实；没有足够证据时返回 needs_review。若规则上下文为空，"
        "不得自行挑选 rule_id 或编造 source_id。"
    )
    grounded_prompt = f"规则上下文：{_rule_context(args.prompt)}\n用户问题：{args.prompt}"
    command = [
        sys.executable,
        "-m",
        "mlx_lm.generate",
        "--model",
        args.model,
        "--adapter-path",
        str(adapter_path),
        "--system-prompt",
        system,
        "--prompt",
        grounded_prompt,
        "--max-tokens",
        str(args.max_tokens),
        "--verbose",
        "False",
    ]
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
