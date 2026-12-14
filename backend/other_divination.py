"""Deterministic baseline engines for Qimen, Xiao Liu Ren and Liu Yao.

These calculators intentionally keep the formula visible in their returned
metadata.  They provide a local, reproducible starting point for the three
new workspaces; they are not presented as a complete school-specific manual
and should be reviewed against an authorized edition before production use.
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

from meihua import TRIGRAMS, _hexagram_from_lines  # noqa: E402


STEMS = "甲乙丙丁戊己庚辛壬癸"
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
BRANCH_INDEX = {branch: index + 1 for index, branch in enumerate(BRANCHES)}

CURRENT_QIMEN_VERSION = "qimen-0.1.0"
CURRENT_LIUREN_VERSION = "xiaoliuren-0.1.0"
CURRENT_LIUYAO_VERSION = "liuyao-0.1.0"
SUPPORTED_QIMEN_VERSIONS = {CURRENT_QIMEN_VERSION}
SUPPORTED_LIUREN_VERSIONS = {CURRENT_LIUREN_VERSION}
SUPPORTED_LIUYAO_VERSIONS = {CURRENT_LIUYAO_VERSION}


def _mod(value: int, divisor: int) -> int:
    remainder = value % divisor
    return divisor if remainder == 0 else remainder


def _parse_datetime(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("起局时间不能为空")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("起局时间格式无效") from exc
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def _lunar_context(value: str) -> tuple[datetime, Any]:
    parsed = _parse_datetime(value)
    lunar = Solar.fromYmdHms(parsed.year, parsed.month, parsed.day, parsed.hour, parsed.minute, parsed.second).getLunar()
    return parsed, lunar


# The nine palaces are returned in a Luo Shu display order (top-left to
# bottom-right).  The formula is a deliberately small, explicit baseline.
QIMEN_PALACES = [
    {"number": 4, "name": "巽", "element": "木", "direction": "东南"},
    {"number": 9, "name": "离", "element": "火", "direction": "正南"},
    {"number": 2, "name": "坤", "element": "土", "direction": "西南"},
    {"number": 3, "name": "震", "element": "木", "direction": "正东"},
    {"number": 5, "name": "中", "element": "土", "direction": "中宫"},
    {"number": 7, "name": "兑", "element": "金", "direction": "正西"},
    {"number": 8, "name": "艮", "element": "土", "direction": "东北"},
    {"number": 1, "name": "坎", "element": "水", "direction": "正北"},
    {"number": 6, "name": "乾", "element": "金", "direction": "西北"},
]
QIMEN_STARS = ["天蓬", "天芮", "天冲", "天辅", "天禽", "天心", "天柱", "天任", "天英"]
QIMEN_DOORS = ["休门", "生门", "伤门", "杜门", "景门", "死门", "惊门", "开门", "中门"]
QIMEN_GODS = ["值符", "螣蛇", "太阴", "六合", "白虎", "玄武", "九地", "九天", "中神"]
QIMEN_POSITIVE_DOORS = {"休门", "生门", "开门"}
QIMEN_CAUTION_DOORS = {"伤门", "死门", "惊门"}


def calculate_qimen(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a reproducible nine-palace Qimen baseline from local time."""
    if payload.get("school") not in (None, "", "奇门遁甲"):
        raise ValueError("当前引擎仅支持奇门遁甲")
    version = payload.get("rule_version") or CURRENT_QIMEN_VERSION
    if version not in SUPPORTED_QIMEN_VERSIONS:
        raise ValueError("当前奇门遁甲引擎不支持该规则版本")
    parsed, lunar = _lunar_context(payload.get("datetime"))
    year_branch = lunar.getYearZhi()
    hour_branch = lunar.getTimeZhi()
    month = int(lunar.getMonth())
    day = int(lunar.getDay())
    year_number = BRANCH_INDEX[year_branch]
    hour_number = BRANCH_INDEX[hour_branch]
    # The baseline uses the seasonal half of the year as a transparent
    # yin/yang switch.  A full school implementation can replace this rule
    # without changing the API returned to the front end.
    dun_type = "阳遁" if month in {1, 2, 3, 4, 5, 6} else "阴遁"
    ju_number = _mod(year_number + month + day + hour_number, 9)
    direction = 1 if dun_type == "阳遁" else -1
    main_index = _mod(hour_number + month + ju_number - 2, 9) - 1
    palaces: list[dict[str, Any]] = []
    for index, palace in enumerate(QIMEN_PALACES):
        offset = (index * direction + ju_number - 1) % 9
        item = {
            **palace,
            "star": QIMEN_STARS[offset],
            "door": QIMEN_DOORS[(offset + (1 if dun_type == "阳遁" else 7)) % 9],
            "deity": QIMEN_GODS[(offset + hour_number - 1) % 9],
            "is_focus": index == main_index,
        }
        palaces.append(item)
    focus = next(item for item in palaces if item["is_focus"])
    return {
        "school": "奇门遁甲",
        "rule_version": version,
        "metadata": {
            "method": "time",
            "solar_datetime": parsed.isoformat(timespec="minutes"),
            "lunar_date": lunar.toString(),
            "lunar_year_branch": year_branch,
            "lunar_month": month,
            "lunar_day": day,
            "lunar_hour_branch": hour_branch,
            "numbers": {"year": year_number, "month": month, "day": day, "hour": hour_number},
            "formula": "局数=(年支序数+农历月+农历日+时支序数)除9取余；阴阳遁按农历月上半年/下半年分层。",
            "interpretation_boundary": "九宫、九星、八门和八神为本地透明基线，正式使用前需要按选定奇门流派校勘起局、排盘和用神规则。",
        },
        "dun_type": dun_type,
        "ju_number": ju_number,
        "day_stem": lunar.getDayGan(),
        "hour_stem": lunar.getTimeGan(),
        "focus_palace": focus,
        "palaces": palaces,
    }


LIUREN_POSITIONS = [
    {"number": 1, "name": "大安", "tone": "稳", "element": "木", "direction": "东方", "meaning": "事情有稳定基础，适合按原计划推进。", "timing": "主静、主缓"},
    {"number": 2, "name": "留连", "tone": "缓", "element": "土", "direction": "西南", "meaning": "过程容易反复或拖延，需要留出等待和复核时间。", "timing": "主迟、主反复"},
    {"number": 3, "name": "速喜", "tone": "喜", "element": "火", "direction": "南方", "meaning": "消息和进展较快，适合抓住窗口及时行动。", "timing": "主速、主喜"},
    {"number": 4, "name": "赤口", "tone": "慎", "element": "金", "direction": "西方", "meaning": "沟通和冲突成本上升，先把话说清楚再行动。", "timing": "主口舌、主争"},
    {"number": 5, "name": "小吉", "tone": "顺", "element": "水", "direction": "北方", "meaning": "有小幅帮助和渐进机会，适合稳扎稳打。", "timing": "主和、主小成"},
    {"number": 6, "name": "空亡", "tone": "空", "element": "土", "direction": "中央", "meaning": "当前信息或条件还不完整，急着定论容易落空。", "timing": "主虚、主待定"},
]


def _liuren_steps(month: int, day: int, hour: int) -> tuple[int, int, int]:
    month_position = _mod(month, 6)
    day_position = _mod(month_position + day - 1, 6)
    hour_position = _mod(day_position + hour - 1, 6)
    return month_position, day_position, hour_position


def calculate_liuren(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a six-position Xiao Liu Ren result from time or three numbers."""
    if payload.get("school") not in (None, "", "小六壬"):
        raise ValueError("当前引擎仅支持小六壬")
    version = payload.get("rule_version") or CURRENT_LIUREN_VERSION
    if version not in SUPPORTED_LIUREN_VERSIONS:
        raise ValueError("当前小六壬引擎不支持该规则版本")
    method = payload.get("method", "time")
    metadata: dict[str, Any] = {"method": method}
    if method == "time":
        parsed, lunar = _lunar_context(payload.get("datetime"))
        month = int(lunar.getMonth())
        day = int(lunar.getDay())
        hour = BRANCH_INDEX[lunar.getTimeZhi()]
        metadata.update({
            "solar_datetime": parsed.isoformat(timespec="minutes"),
            "lunar_date": lunar.toString(),
            "lunar_hour_branch": lunar.getTimeZhi(),
            "numbers": {"month": month, "day": day, "hour": hour},
        })
    elif method == "numbers":
        try:
            month, day, hour = (int(payload.get(key)) for key in ("first_number", "second_number", "third_number"))
        except (TypeError, ValueError) as exc:
            raise ValueError("小六壬数字起课需要输入三个整数") from exc
        if min(month, day, hour) < 0:
            raise ValueError("小六壬数字不能为负数")
        metadata["numbers"] = {"month": month, "day": day, "hour": hour}
    else:
        raise ValueError("小六壬方式只能是 time 或 numbers")
    month_position, day_position, hour_position = _liuren_steps(month, day, hour)
    focus = LIUREN_POSITIONS[hour_position - 1]
    return {
        "school": "小六壬",
        "rule_version": version,
        "metadata": {
            **metadata,
            "positions": {"月份落位": month_position, "日期落位": day_position, "时辰落位": hour_position},
            "formula": "月份落位=月数除6取余；日期从月份落位顺数；时辰从日期落位顺数，余0按6计。",
            "interpretation_boundary": "六位结果用于趋势参考，不能替代事实核验、专业意见或现实决策。",
        },
        "numbers": {"month": month, "day": day, "hour": hour},
        "steps": [
            {"label": "月份", "position": month_position, "name": LIUREN_POSITIONS[month_position - 1]["name"]},
            {"label": "日期", "position": day_position, "name": LIUREN_POSITIONS[day_position - 1]["name"]},
            {"label": "时辰", "position": hour_position, "name": LIUREN_POSITIONS[hour_position - 1]["name"]},
        ],
        "positions": LIUREN_POSITIONS,
        "focus": focus,
    }


def _liuyao_variants(base_lines: list[int], moving_lines: list[int]) -> dict[str, Any]:
    changed_lines = base_lines[:]
    for line_number in moving_lines:
        changed_lines[line_number - 1] = 1 - changed_lines[line_number - 1]
    mutual_lines = [base_lines[1], base_lines[2], base_lines[3], base_lines[2], base_lines[3], base_lines[4]]
    return {
        "本卦": _hexagram_from_lines(base_lines),
        "变卦": _hexagram_from_lines(changed_lines),
        "互卦": _hexagram_from_lines(mutual_lines),
    }


def calculate_liuyao(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a six-line result from four-state lines (6/7/8/9)."""
    if payload.get("school") not in (None, "", "六爻"):
        raise ValueError("当前引擎仅支持六爻")
    version = payload.get("rule_version") or CURRENT_LIUYAO_VERSION
    if version not in SUPPORTED_LIUYAO_VERSIONS:
        raise ValueError("当前六爻引擎不支持该规则版本")
    method = payload.get("method", "time")
    metadata: dict[str, Any] = {"method": method}
    if method == "time":
        parsed, lunar = _lunar_context(payload.get("datetime"))
        seed = sum((index + 1) * int(char) for index, char in enumerate(parsed.strftime("%Y%m%d%H%M")))
        values = [6 + ((seed + index * 3) % 4) for index in range(6)]
        metadata.update({"solar_datetime": parsed.isoformat(timespec="minutes"), "lunar_date": lunar.toString(), "seed": seed})
    elif method == "manual":
        raw_lines = payload.get("lines")
        if not isinstance(raw_lines, list) or len(raw_lines) != 6:
            raise ValueError("手动六爻需要提供六个爻值")
        try:
            values = [int(value) for value in raw_lines]
        except (TypeError, ValueError) as exc:
            raise ValueError("六爻值必须是6、7、8或9") from exc
    else:
        raise ValueError("六爻方式只能是 time 或 manual")
    if len(values) != 6 or any(value not in {6, 7, 8, 9} for value in values):
        raise ValueError("六爻值必须是6、7、8或9")
    moving_lines = [index + 1 for index, value in enumerate(values) if value in {6, 9}]
    base_lines = [1 if value in {7, 9} else 0 for value in values]
    variants = _liuyao_variants(base_lines, moving_lines)
    line_names = ["初爻", "二爻", "三爻", "四爻", "五爻", "上爻"]
    lines = [
        {
            "number": index + 1,
            "name": line_names[index],
            "value": value,
            "polarity": "阳" if base_lines[index] else "阴",
            "moving": index + 1 in moving_lines,
        }
        for index, value in enumerate(values)
    ]
    return {
        "school": "六爻",
        "rule_version": version,
        "metadata": {
            **metadata,
            "formula": "时间法以本地时间数字生成六个6/7/8/9爻值；手动法直接使用用户输入，6/9为动爻。",
            "interpretation_boundary": "本版本展示本卦、变卦、互卦和动爻链路，纳甲、六亲、世应等完整流派排盘需要另行校勘和配置。",
        },
        "values": values,
        "moving_lines": moving_lines,
        "lines": lines,
        "variants": variants,
    }
