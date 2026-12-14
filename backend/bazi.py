"""Deterministic BaZi calculation adapter.

The calendar conversion is delegated to the vendored lunar_python library.  All
post-processing in this module is deterministic and deliberately kept separate
from the rule engine so that calculation and interpretation can be audited
independently.
"""

from __future__ import annotations

import math
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


VENDOR_PATH = Path(__file__).resolve().parent / "vendor"
if str(VENDOR_PATH) not in sys.path:
    sys.path.insert(0, str(VENDOR_PATH))

from lunar_python import Lunar, Solar  # type: ignore  # noqa: E402
from lunar_python.util.LunarUtil import LunarUtil  # type: ignore  # noqa: E402


STEMS = "甲乙丙丁戊己庚辛壬癸"
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
STEM_ELEMENT = {
    "甲": "木", "乙": "木", "丙": "火", "丁": "火", "戊": "土",
    "己": "土", "庚": "金", "辛": "金", "壬": "水", "癸": "水",
}
BRANCH_ELEMENT = {
    "子": "水", "丑": "土", "寅": "木", "卯": "木", "辰": "土",
    "巳": "火", "午": "火", "未": "土", "申": "金", "酉": "金",
    "戌": "土", "亥": "水",
}
BRANCH_INDEX = {branch: index + 1 for index, branch in enumerate(BRANCHES)}
ELEMENTS = ("木", "火", "土", "金", "水")
ELEMENT_GENERATES = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
ELEMENT_GENERATED_BY = {value: key for key, value in ELEMENT_GENERATES.items()}
ELEMENT_CONTROLS = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}
ELEMENT_CONTROLLED_BY = {value: key for key, value in ELEMENT_CONTROLS.items()}
CURRENT_BAZI_VERSION = "bazi-ziping-0.2.0"
SUPPORTED_BAZI_VERSIONS = {"bazi-ziping-0.1.0", CURRENT_BAZI_VERSION}

BRANCH_HIDDEN = {
    "子": ["癸"], "丑": ["己", "癸", "辛"], "寅": ["甲", "丙", "戊"],
    "卯": ["乙"], "辰": ["戊", "乙", "癸"], "巳": ["丙", "戊", "庚"],
    "午": ["丁", "己"], "未": ["己", "丁", "乙"], "申": ["庚", "壬", "戊"],
    "酉": ["辛"], "戌": ["戊", "辛", "丁"], "亥": ["壬", "甲"],
}

BRANCH_RELATIONS = {
    "冲": [("子", "午"), ("丑", "未"), ("寅", "申"), ("卯", "酉"), ("辰", "戌"), ("巳", "亥")],
    "六合": [("子", "丑"), ("寅", "亥"), ("卯", "戌"), ("辰", "酉"), ("巳", "申"), ("午", "未")],
    "三合": [("申", "子", "辰"), ("亥", "卯", "未"), ("寅", "午", "戌"), ("巳", "酉", "丑")],
    "三会": [("寅", "卯", "辰"), ("巳", "午", "未"), ("申", "酉", "戌"), ("亥", "子", "丑")],
    "害": [("子", "未"), ("丑", "午"), ("寅", "巳"), ("卯", "辰"), ("申", "亥"), ("酉", "戌")],
    "破": [("子", "酉"), ("丑", "辰"), ("寅", "亥"), ("卯", "午"), ("巳", "申"), ("未", "戌")],
}


def _parse_datetime(value: str) -> datetime:
    """Parse an ISO date/time or an HTML datetime-local value."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("出生日期时间不能为空")
    value = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("出生日期时间格式无效") from exc
    if parsed.tzinfo is not None:
        parsed = parsed.replace(tzinfo=None)
    return parsed


def _equation_of_time_minutes(day_of_year: int) -> float:
    """Low-order solar equation-of-time approximation for true solar time."""
    angle = math.radians((360.0 / 364.0) * (day_of_year - 81))
    return 9.87 * math.sin(2 * angle) - 7.53 * math.cos(angle) - 1.5 * math.sin(angle)


def _adjust_true_solar_time(local_dt: datetime, longitude: float, timezone_offset: float) -> datetime:
    if not isinstance(longitude, (int, float)):
        raise ValueError("使用真太阳时必须提供有效经度")
    if not -180 <= float(longitude) <= 180:
        raise ValueError("经度必须位于 -180 至 180 之间")
    if not -14 <= float(timezone_offset) <= 14:
        raise ValueError("时区偏移必须位于 -14 至 14 之间")
    standard_meridian = 15.0 * float(timezone_offset)
    correction = (float(longitude) - standard_meridian) * 4.0
    correction += _equation_of_time_minutes(local_dt.timetuple().tm_yday)
    return local_dt + timedelta(minutes=correction)


def _solar_from_input(payload: dict[str, Any]) -> tuple[Solar, datetime, dict[str, Any]]:
    calendar_type = payload.get("calendar_type", "solar")
    raw = payload.get("birth_datetime")
    local_dt = _parse_datetime(raw)
    seconds = local_dt.second
    if calendar_type == "solar":
        solar = Solar.fromYmdHms(local_dt.year, local_dt.month, local_dt.day, local_dt.hour, local_dt.minute, seconds)
    elif calendar_type == "lunar":
        month = int(payload.get("lunar_month", local_dt.month))
        if payload.get("leap_month"):
            month = -abs(month)
        lunar = Lunar.fromYmdHms(local_dt.year, month, local_dt.day, local_dt.hour, local_dt.minute, seconds)
        solar = lunar.getSolar()
    else:
        raise ValueError("calendar_type 只能是 solar 或 lunar")

    calculation_dt = local_dt
    if payload.get("true_solar_time"):
        if payload.get("longitude") in (None, ""):
            raise ValueError("使用真太阳时必须提供有效经度")
        calculation_dt = _adjust_true_solar_time(
            calculation_dt,
            float(payload.get("longitude")),
            float(payload.get("timezone_offset", 8)),
        )
        solar = Solar.fromYmdHms(
            calculation_dt.year,
            calculation_dt.month,
            calculation_dt.day,
            calculation_dt.hour,
            calculation_dt.minute,
            calculation_dt.second,
        )
    metadata = {
        "input_calendar": calendar_type,
        "input_datetime": local_dt.isoformat(timespec="minutes"),
        "calculation_datetime": calculation_dt.isoformat(timespec="minutes"),
        "true_solar_time": bool(payload.get("true_solar_time")),
        "longitude": payload.get("longitude"),
        "timezone_offset": payload.get("timezone_offset", 8),
        "zi_hour_rule": payload.get("zi_hour_rule", "zi_start_next_day"),
    }
    return solar, calculation_dt, metadata


def _pillar_payload(role: str, pillar: str, ec: Any, prefix: str, override: str | None = None) -> dict[str, Any]:
    gan, zhi = pillar[0], pillar[1]
    if override:
        day_gan = ec.getDayGan()
        hidden_stems = BRANCH_HIDDEN[zhi]
        zhi_ten_gods = [LunarUtil.SHI_SHEN.get(day_gan + stem) for stem in hidden_stems]
        return {
            "role": role,
            "gan": gan,
            "zhi": zhi,
            "label": pillar,
            "gan_element": STEM_ELEMENT[gan],
            "zhi_element": BRANCH_ELEMENT[zhi],
            "wuxing": STEM_ELEMENT[gan] + BRANCH_ELEMENT[zhi],
            "gan_ten_god": "日主" if prefix == "day" else LunarUtil.SHI_SHEN.get(day_gan + gan),
            "zhi_ten_gods": zhi_ten_gods,
            "hidden_stems": hidden_stems,
            "nayin": LunarUtil.NAYIN.get(pillar),
        }
    get_hidden = getattr(ec, f"get{prefix.capitalize()}HideGan")
    get_nayin = getattr(ec, f"get{prefix.capitalize()}NaYin")
    get_shishen_gan = getattr(ec, f"get{prefix.capitalize()}ShiShenGan")
    get_shishen_zhi = getattr(ec, f"get{prefix.capitalize()}ShiShenZhi")
    get_wuxing = getattr(ec, f"get{prefix.capitalize()}WuXing")
    return {
        "role": role,
        "gan": gan,
        "zhi": zhi,
        "label": pillar,
        "gan_element": STEM_ELEMENT[gan],
        "zhi_element": BRANCH_ELEMENT[zhi],
        "wuxing": get_wuxing(),
        "gan_ten_god": get_shishen_gan(),
        "zhi_ten_gods": get_shishen_zhi(),
        "hidden_stems": get_hidden(),
        "nayin": get_nayin(),
    }


def _relation_items(branches: list[str]) -> list[dict[str, Any]]:
    relations: list[dict[str, Any]] = []
    unique_branches = list(dict.fromkeys(branches))
    for relation, groups in BRANCH_RELATIONS.items():
        for group in groups:
            matched = sorted(set(group).intersection(unique_branches), key=lambda x: BRANCH_INDEX[x])
            if relation in {"三合", "三会"} and len(matched) == 3:
                relations.append({"type": relation, "branches": matched, "text": f"{'、'.join(matched)}构成{relation}"})
            elif relation in {"冲", "六合", "害", "破"} and len(matched) == 2:
                relations.append({"type": relation, "branches": matched, "text": f"{'、'.join(matched)}构成{relation}"})
    return relations


def _element_counts(pillars: list[dict[str, Any]]) -> dict[str, int]:
    counts = {element: 0 for element in ELEMENTS}
    for pillar in pillars:
        counts[pillar["gan_element"]] += 1
        counts[pillar["zhi_element"]] += 1
    return counts


def _weighted_element_scores(pillars: list[dict[str, Any]], month_branch: str) -> dict[str, float]:
    """Build a transparent month-aware profile; weights are software parameters."""
    scores = {element: 0.0 for element in ELEMENTS}
    for pillar in pillars:
        scores[pillar["gan_element"]] += 1.0
        # Branch main qi is kept separate from hidden stems in the result, but
        # contributes to the same season-aware profile.
        scores[pillar["zhi_element"]] += 0.8
        hidden_stems = pillar.get("hidden_stems", [])
        for index, stem in enumerate(hidden_stems):
            scores[STEM_ELEMENT[stem]] += (0.5, 0.3, 0.2)[min(index, 2)]
    # The month branch is the leading seasonal signal in this version.  The
    # numeric value is intentionally documented as a heuristic, not a canon.
    scores[BRANCH_ELEMENT[month_branch]] += 2.0
    return {element: round(value, 2) for element, value in scores.items()}


def _strength_summary(pillars: list[dict[str, Any]], counts: dict[str, int], day_master_element: str, month_branch: str) -> dict[str, Any]:
    """A transparent season-aware heuristic, not a universal rule."""
    scores = _weighted_element_scores(pillars, month_branch)
    same = scores[day_master_element]
    support = scores[ELEMENT_GENERATED_BY[day_master_element]]
    drain = scores[ELEMENT_GENERATES[day_master_element]]
    control = scores[ELEMENT_CONTROLLED_BY[day_master_element]]
    controlled = scores[ELEMENT_CONTROLS[day_master_element]]
    weighted_score = round(same + support - drain - control - controlled, 2)
    raw_same = counts[day_master_element]
    raw_support = counts[ELEMENT_GENERATED_BY[day_master_element]]
    raw_drain = counts[ELEMENT_GENERATES[day_master_element]]
    raw_control = counts[ELEMENT_CONTROLLED_BY[day_master_element]]
    raw_controlled = counts[ELEMENT_CONTROLS[day_master_element]]
    raw_score = raw_same + raw_support - raw_drain - raw_control - raw_controlled
    if weighted_score >= 2.5:
        label = "偏强"
        guidance = [ELEMENT_GENERATES[day_master_element], ELEMENT_CONTROLS[day_master_element]]
    elif weighted_score <= -2.5:
        label = "偏弱"
        guidance = [day_master_element, ELEMENT_GENERATED_BY[day_master_element]]
    else:
        label = "中和"
        guidance = [ELEMENT_GENERATES[day_master_element], ELEMENT_GENERATED_BY[day_master_element]]
    return {
        "label": label,
        "score": weighted_score,
        "raw_score": raw_score,
        "month_branch": month_branch,
        "month_element": BRANCH_ELEMENT[month_branch],
        "components": {"同我": same, "生我": support, "我生": drain, "克我": control, "我克": controlled},
        "raw_components": {"同我": raw_same, "生我": raw_support, "我生": raw_drain, "克我": raw_control, "我克": raw_controlled},
        "element_scores": scores,
        "heuristic_useful_elements": guidance,
        "method": "season_weighted_v0.2",
        "method_note": "月令加权 + 天干 + 地支本气 + 藏干辅助的透明启发式；权重不是任何流派的统一定论，不能替代完整旺衰、格局和用神辨析。",
    }


def _luck_cycles(ec: Any, gender: str) -> list[dict[str, Any]]:
    # lunar_python uses 1 for male and 0 for female.
    yun = ec.getYun(1 if gender == "male" else 0)
    cycles = []
    for item in yun.getDaYun(9):
        gan_zhi = item.getGanZhi()
        cycles.append({
            "index": item.getIndex(),
            "gan_zhi": gan_zhi or "起运前",
            "start_age": item.getStartAge(),
            "end_age": item.getEndAge(),
            "start_year": item.getStartYear(),
            "end_year": item.getEndYear(),
            "is_pre_start": not bool(gan_zhi),
        })
    return cycles


def calculate_bazi(payload: dict[str, Any]) -> dict[str, Any]:
    """Calculate a deterministic BaZi chart from validated local input."""
    if payload.get("gender") not in {"male", "female"}:
        raise ValueError("性别必须选择 male 或 female")
    if payload.get("school") not in (None, "", "子平法"):
        raise ValueError("当前八字引擎仅支持子平法")
    requested_version = payload.get("rule_version") or CURRENT_BAZI_VERSION
    if requested_version not in SUPPORTED_BAZI_VERSIONS:
        raise ValueError("当前八字引擎不支持该规则版本")
    solar, calculation_dt, metadata = _solar_from_input(payload)
    lunar = solar.getLunar()
    ec = lunar.getEightChar()
    zi_hour_rule = payload.get("zi_hour_rule", "zi_start_next_day")
    # lunar_python sect 1 treats 23:00 as the next day's day pillar; sect 2
    # treats the late 子时 as the current day's day pillar.
    ec.setSect(1 if zi_hour_rule == "zi_start_next_day" else 2)

    bazi = [ec.getYear(), ec.getMonth(), ec.getDay(), ec.getTime()]
    # The library's time stem is calculated from its default late-子 rule. For
    # 子正换日, derive the time stem from the selected day pillar explicitly.
    time_zhi = lunar.getTimeZhi()
    day_gan_index = STEMS.index(ec.getDayGan())
    time_gan = STEMS[(day_gan_index % 5 * 2 + BRANCHES.index(time_zhi)) % 10]
    bazi[3] = time_gan + time_zhi
    prefixes = ["year", "month", "day", "time"]
    roles = ["年柱", "月柱", "日柱", "时柱"]
    pillars = [_pillar_payload(role, value, ec, prefix, override=value if prefix == "time" else None) for role, value, prefix in zip(roles, bazi, prefixes)]
    branches = [pillar["zhi"] for pillar in pillars]
    counts = _element_counts(pillars)
    day_master = pillars[2]["gan"]
    day_master_element = STEM_ELEMENT[day_master]
    strength = _strength_summary(pillars, counts, day_master_element, pillars[1]["zhi"])
    jie_qi = lunar.getCurrentJieQi()
    jie_qi_text = jie_qi.getName() if jie_qi else None
    start_solar = ec.getYun(1 if payload.get("gender") == "male" else 0).getStartSolar()

    return {
        "calendar": {
            "solar": solar.toYmdHms(),
            "lunar": lunar.toString(),
            "lunar_full": lunar.toFullString(),
            "current_jie_qi": jie_qi_text,
        },
        "metadata": metadata,
        "school": "子平法",
        "rule_version": requested_version,
        "pillars": pillars,
        "day_master": {"stem": day_master, "element": day_master_element},
        "day_master_strength": strength,
        "element_counts": counts,
        "element_scores": strength["element_scores"],
        "relations": _relation_items(branches),
        "luck_start": start_solar.toString() if start_solar else None,
        "luck_cycles": _luck_cycles(ec, payload["gender"]),
    }
