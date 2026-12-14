"""Read-only local registry for source and edition metadata."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from knowledge_training import build_training_status

SOURCE_PATH = Path(__file__).resolve().parent / "knowledge" / "sources.json"


def load_sources() -> list[dict[str, Any]]:
    with SOURCE_PATH.open("r", encoding="utf-8") as handle:
        sources = json.load(handle)
    if not isinstance(sources, list):
        raise ValueError("知识库来源文件必须是数组")
    return sources


def knowledge_overview() -> dict[str, Any]:
    sources = load_sources()
    categories: dict[str, int] = {}
    statuses: dict[str, int] = {}
    for source in sources:
        category = source.get("category", "未分类")
        status = source.get("status", "unknown")
        categories[category] = categories.get(category, 0) + 1
        statuses[status] = statuses.get(status, 0) + 1
    return {
        "source_count": len(sources),
        "categories": categories,
        "statuses": statuses,
        "sources": sources,
        "training": build_training_status(),
    }
