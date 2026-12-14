"""Deterministic 梅花易数 calculation engine.

The engine keeps the number-taking method separate from interpretation.  The
0.2 rule set adds auditable trigram attributes from 说卦传 while retaining the
traditional 梅花 number chain as an explicit, versioned method.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Any

VENDOR_PATH = Path(__file__).resolve().parent / "vendor"
if str(VENDOR_PATH) not in sys.path:
    sys.path.insert(0, str(VENDOR_PATH))

from lunar_python import Solar  # type: ignore  # noqa: E402


TRIGRAMS = {
    1: {"name": "乾", "symbol": "☰", "element": "金", "lines": [1, 1, 1], "direction": "西北", "image": "天", "nature": "健", "family": "父", "body": "首", "animals": ["马"]},
    2: {"name": "兑", "symbol": "☱", "element": "金", "lines": [1, 1, 0], "direction": "正西", "image": "泽", "nature": "说", "family": "少女", "body": "口", "animals": ["羊"]},
    3: {"name": "离", "symbol": "☲", "element": "火", "lines": [1, 0, 1], "direction": "正南", "image": "火", "nature": "丽", "family": "中女", "body": "目", "animals": ["雉"]},
    4: {"name": "震", "symbol": "☳", "element": "木", "lines": [1, 0, 0], "direction": "正东", "image": "雷", "nature": "动", "family": "长男", "body": "足", "animals": ["龙"]},
    5: {"name": "巽", "symbol": "☴", "element": "木", "lines": [0, 1, 1], "direction": "东南", "image": "风", "nature": "入", "family": "长女", "body": "股", "animals": ["鸡"]},
    6: {"name": "坎", "symbol": "☵", "element": "水", "lines": [0, 1, 0], "direction": "正北", "image": "水", "nature": "陷", "family": "中男", "body": "耳", "animals": ["豕"]},
    7: {"name": "艮", "symbol": "☶", "element": "土", "lines": [0, 0, 1], "direction": "东北", "image": "山", "nature": "止", "family": "少男", "body": "手", "animals": ["狗、鼠"]},
    8: {"name": "坤", "symbol": "☷", "element": "土", "lines": [0, 0, 0], "direction": "西南", "image": "地", "nature": "顺", "family": "母", "body": "腹", "animals": ["牛"]},
}
CURRENT_MEIHUA_VERSION = "meihua-0.2.0"
SUPPORTED_MEIHUA_VERSIONS = {"meihua-0.1.0", CURRENT_MEIHUA_VERSION}
TRIGRAM_BY_LINES = {tuple(item["lines"]): number for number, item in TRIGRAMS.items()}
TRIGRAM_ELEMENT_ORDER = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
ELEMENT_OVERCOMES = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}
BRANCH_INDEX = {branch: index + 1 for index, branch in enumerate("子丑寅卯辰巳午未申酉戌亥")}

HEXAGRAM_NAMES = {
    (1, 1): "乾为天", (1, 2): "天泽履", (1, 3): "天火同人", (1, 4): "天雷无妄", (1, 5): "天风姤", (1, 6): "天水讼", (1, 7): "天山遯", (1, 8): "天地否",
    (2, 1): "泽天夬", (2, 2): "兑为泽", (2, 3): "泽火革", (2, 4): "泽雷随", (2, 5): "泽风大过", (2, 6): "泽水困", (2, 7): "泽山咸", (2, 8): "泽地萃",
    (3, 1): "火天大有", (3, 2): "火泽睽", (3, 3): "离为火", (3, 4): "火雷噬嗑", (3, 5): "火风鼎", (3, 6): "火水未济", (3, 7): "火山旅", (3, 8): "火地晋",
    (4, 1): "雷天大壮", (4, 2): "雷泽归妹", (4, 3): "雷火丰", (4, 4): "震为雷", (4, 5): "雷风恒", (4, 6): "雷水解", (4, 7): "雷山小过", (4, 8): "雷地豫",
    (5, 1): "风天小畜", (5, 2): "风泽中孚", (5, 3): "风火家人", (5, 4): "风雷益", (5, 5): "巽为风", (5, 6): "风水涣", (5, 7): "风山渐", (5, 8): "风地观",
    (6, 1): "水天需", (6, 2): "水泽节", (6, 3): "水火既济", (6, 4): "水雷屯", (6, 5): "水风井", (6, 6): "坎为水", (6, 7): "水山蹇", (6, 8): "水地比",
    (7, 1): "山天大畜", (7, 2): "山泽损", (7, 3): "山火贲", (7, 4): "山雷颐", (7, 5): "山风蛊", (7, 6): "山水蒙", (7, 7): "艮为山", (7, 8): "山地剥",
    (8, 1): "地天泰", (8, 2): "地泽临", (8, 3): "地火明夷", (8, 4): "地雷复", (8, 5): "地风升", (8, 6): "地水师", (8, 7): "地山谦", (8, 8): "坤为地",
}


def _mod(value: int, divisor: int) -> int:
    remainder = value % divisor
    return divisor if remainder == 0 else remainder


def _parse_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("起卦时间格式无效") from exc
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def _hexagram_from_lines(lines: list[int], moving_line: int | None = None) -> dict[str, Any]:
    if len(lines) != 6 or any(line not in {0, 1} for line in lines):
        raise ValueError("卦爻数据无效")
    lower_lines = lines[:3]
    upper_lines = lines[3:]
    lower = TRIGRAM_BY_LINES[tuple(lower_lines)]
    upper = TRIGRAM_BY_LINES[tuple(upper_lines)]
    changed = lines[:]
    if moving_line is not None:
        changed[moving_line - 1] = 1 - changed[moving_line - 1]
    line_names = ["初爻", "二爻", "三爻", "四爻", "五爻", "上爻"]
    return {
        "upper": upper,
        "lower": lower,
        "upper_trigram": TRIGRAMS[upper],
        "lower_trigram": TRIGRAMS[lower],
        "name": HEXAGRAM_NAMES.get((upper, lower), f"{TRIGRAMS[upper]['name']}上{TRIGRAMS[lower]['name']}下"),
        "symbol": f"{TRIGRAMS[upper]['symbol']}{TRIGRAMS[lower]['symbol']}",
        "lines": lines,
        "changed_lines": changed,
        "line_profile": [
            {"number": index + 1, "name": line_names[index], "polarity": "阳" if line else "阴", "is_moving": moving_line == index + 1}
            for index, line in enumerate(lines)
        ],
        "taking_image": {
            "upper": {"number": upper, **TRIGRAMS[upper]},
            "lower": {"number": lower, **TRIGRAMS[lower]},
        },
    }


def _derive_variants(base_lines: list[int], moving_line: int) -> dict[str, Any]:
    changed_lines = base_lines[:]
    changed_lines[moving_line - 1] = 1 - changed_lines[moving_line - 1]
    mutual_lower = [base_lines[1], base_lines[2], base_lines[3]]
    mutual_upper = [base_lines[2], base_lines[3], base_lines[4]]
    reverse_lines = list(reversed(base_lines))
    opposite_lines = [1 - line for line in base_lines]
    return {
        "本卦": _hexagram_from_lines(base_lines, moving_line),
        "互卦": _hexagram_from_lines(mutual_lower + mutual_upper),
        "变卦": _hexagram_from_lines(changed_lines),
        "错卦": _hexagram_from_lines(opposite_lines),
        "综卦": _hexagram_from_lines(reverse_lines),
    }


def _body_use(moving_line: int, upper: int, lower: int) -> dict[str, Any]:
    if moving_line <= 3:
        body_number, use_number = upper, lower
        moving_zone = "下卦动"
    else:
        body_number, use_number = lower, upper
        moving_zone = "上卦动"
    body = TRIGRAMS[body_number]
    use = TRIGRAMS[use_number]
    body_element, use_element = body["element"], use["element"]
    if body_element == use_element:
        relation = "比和"
    elif TRIGRAM_ELEMENT_ORDER[body_element] == use_element:
        relation = "体生用"
    elif TRIGRAM_ELEMENT_ORDER[use_element] == body_element:
        relation = "用生体"
    elif ELEMENT_OVERCOMES[body_element] == use_element:
        relation = "体克用"
    else:
        relation = "用克体"
    return {
        "body": {"number": body_number, **body},
        "use": {"number": use_number, **use},
        "relation": relation,
        "moving_zone": moving_zone,
        "method_note": "初二三爻动取上卦为体、下卦为用；四五上爻动取下卦为体、上卦为用。体用只描述判断层，不改写本卦。",
    }


def _time_numbers(value: str) -> tuple[int, int, int, dict[str, Any]]:
    dt = _parse_datetime(value)
    lunar = Solar.fromYmdHms(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second).getLunar()
    year_zhi = lunar.getYearZhi()
    hour_zhi = lunar.getTimeZhi()
    year_number = BRANCH_INDEX[year_zhi]
    month_number = lunar.getMonth()
    day_number = lunar.getDay()
    hour_number = BRANCH_INDEX[hour_zhi]
    total = year_number + month_number + day_number
    upper, lower, moving = _mod(total, 8), _mod(total + hour_number, 8), _mod(total + hour_number, 6)
    return upper, lower, moving, {
        "solar_datetime": dt.isoformat(timespec="minutes"),
        "lunar_date": lunar.toString(),
        "lunar_year_branch": year_zhi,
        "lunar_month": month_number,
        "lunar_month_branch": lunar.getMonthZhi(),
        "lunar_month_gan_zhi": lunar.getMonthInGanZhi(),
        "lunar_day": day_number,
        "lunar_hour_branch": hour_zhi,
        "numbers": {"year": year_number, "month": month_number, "day": day_number, "hour": hour_number},
        "formula": "上卦=(年+月+日)除8取余；下卦=(年+月+日+时)除8取余；动爻=(年+月+日+时)除6取余，余0分别按8、6计。",
    }


def calculate_meihua(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("school") not in (None, "", "梅花易数"):
        raise ValueError("当前起卦引擎仅支持梅花易数")
    requested_version = payload.get("rule_version") or CURRENT_MEIHUA_VERSION
    if requested_version not in SUPPORTED_MEIHUA_VERSIONS:
        raise ValueError("当前起卦引擎不支持该规则版本")
    method = payload.get("method", "time")
    metadata: dict[str, Any] = {"method": method}
    if method == "time":
        upper, lower, moving, time_metadata = _time_numbers(payload.get("datetime"))
        metadata.update(time_metadata)
    elif method == "numbers":
        try:
            first, second = int(payload.get("first_number")), int(payload.get("second_number"))
        except (TypeError, ValueError) as exc:
            raise ValueError("数字起卦需要输入两个整数") from exc
        if first < 0 or second < 0:
            raise ValueError("数字起卦不接受负数")
        upper, lower, moving = _mod(first, 8), _mod(second, 8), _mod(first + second, 6)
        metadata["numbers"] = {"first": first, "second": second}
    elif method == "manual":
        try:
            upper, lower, moving = int(payload.get("upper")), int(payload.get("lower")), int(payload.get("moving_line"))
        except (TypeError, ValueError) as exc:
            raise ValueError("手动起卦参数无效") from exc
        if not 1 <= upper <= 8 or not 1 <= lower <= 8 or not 1 <= moving <= 6:
            raise ValueError("上下卦必须为 1-8，动爻必须为 1-6")
    else:
        raise ValueError("起卦方式只能是 time、numbers 或 manual")

    if not 1 <= upper <= 8 or not 1 <= lower <= 8 or not 1 <= moving <= 6:
        raise ValueError("起卦参数超出范围")
    base_lines = TRIGRAMS[lower]["lines"] + TRIGRAMS[upper]["lines"]
    variants = _derive_variants(base_lines, moving)
    body_use = _body_use(moving, upper, lower)
    metadata["parameters"] = {"upper": upper, "lower": lower, "moving_line": moving}
    metadata["source_basis"] = {
        "source_id": "meihua-yishu",
        "title": "《梅花易数》·观梅数诀序、体用互变之诀",
        "url": "https://zh.wikisource.org/zh-hans/梅花易數",
        "status": "needs-edition-review",
    }
    metadata["interpretation_boundary"] = "八卦取象是候选象义，必须结合问题语境；本地规则不输出确定性宿命结论。"
    return {
        "school": "梅花易数",
        "rule_version": requested_version,
        "metadata": metadata,
        "moving_line": moving,
        "variants": variants,
        "body_use": body_use,
    }
