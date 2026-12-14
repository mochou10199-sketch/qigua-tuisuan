"""Template-based reports with a plain-language answer and traceable basis."""

from __future__ import annotations

from typing import Any

from rules import all_rules, evaluate


QUESTION_LABELS = {
    "综合": "综合情况",
    "命运": "命运走势",
    "感情": "感情",
    "事业": "事业",
    "财运": "财运",
    "学业": "学业",
    "出行": "出行",
    "交易": "交易",
    "健康参考": "健康参考",
    "失物": "失物查找",
    "选择判断": "选择判断",
}


QUESTION_CATEGORY_ACTIONS = {
    "综合": "先观察现实反馈，再用下一步行动验证这个趋势。",
    "命运": "把长期方向拆成阶段目标，用现实选择和持续行动验证，不把命盘当成宿命保证。",
    "感情": "先把真实想法和边界说清楚，再观察对方是否持续回应。",
    "事业": "先把目标、时间和责任边界定下来，再决定是否加码。",
    "财运": "先核对现金流、成本和最坏情况，不把结果当成收益保证。",
    "学业": "把目标拆成今天能完成的任务，用持续执行验证方向。",
    "出行": "提前核对时间、交通和备用方案，给行程留出余量。",
    "交易": "把价格、交付、违约和退出条件写清楚，再决定是否成交。",
    "健康参考": "先关注休息和实际症状，必要时咨询专业医生；本结果不替代医疗意见。",
    "失物": "按最后使用地点、时间顺序和可移动位置逐项排查。",
    "选择判断": "把关键条件、成本和退出方案列出来，再做最终选择。",
}


QUESTION_CATEGORY_FOCUS = {
    "综合": "整体节奏、主要阻力和可执行的下一步",
    "命运": "长期节奏、阶段变化和仍然可以调整的选择",
    "感情": "沟通质量、双方边界和回应是否持续",
    "事业": "目标、职责、资源和执行节奏",
    "财运": "现金流、成本、回款和风险边界",
    "学业": "学习计划、专注程度和过程反馈",
    "出行": "时间安排、交通条件和备用路线",
    "交易": "价格、交付、违约和退出条件",
    "健康参考": "休息、实际症状和专业检查；不作诊断",
    "失物": "最后使用位置、移动路径和可核验线索",
    "选择判断": "选择条件、机会成本和可撤回性",
}


def _normalize_question_category(question_category: str | None) -> str:
    value = str(question_category or "综合").strip()
    return value if value in QUESTION_LABELS else "综合"


def _question_label(question_category: str) -> str:
    return QUESTION_LABELS.get(_normalize_question_category(question_category), "综合情况")


def _category_focus(question_category: str) -> str:
    return QUESTION_CATEGORY_FOCUS.get(_normalize_question_category(question_category), QUESTION_CATEGORY_FOCUS["综合"])


def _category_action(question_category: str) -> str:
    return QUESTION_CATEGORY_ACTIONS.get(_normalize_question_category(question_category), QUESTION_CATEGORY_ACTIONS["综合"])


def _rule_basis(evidence: list[dict[str, Any]], limit: int = 4) -> list[str]:
    """Turn matched rule cards into short, readable reasons."""
    basis = []
    for item in evidence[:limit]:
        source = item.get("source", {})
        source_title = source.get("title") or "当前规则库"
        basis.append(
            f"规则依据：{item['rule_name']}。{item['conclusion']} "
            f"（版本 {item['version']}，来源：{source_title}）"
        )
    return basis


def _bazi_category_action(question_category: str) -> str:
    return _category_action(question_category)


def _bazi_category_reading(
    chart: dict[str, Any],
    question_category: str,
    strength_text: dict[str, str],
) -> dict[str, str]:
    """Turn the same chart structure into a category-specific reading.

    The category is an interpretation lens, not a new prediction rule.  The
    wording deliberately names the operational facts a user should verify for
    that lens, so choosing 财运 cannot return the same paragraph as 事业.
    """
    category = _normalize_question_category(question_category)
    label = chart["day_master_strength"]["label"]
    tone = {
        "偏强": ("主动推进力偏强", "更容易主动承压和扩张，也要防止承诺过多、节奏过快。", "把力量收敛到一两个可交付目标，先验证再扩大。"),
        "偏弱": ("资源承载力偏弱", "单靠硬撑的消耗较大，先补资源、支持和稳定节奏更重要。", "先补足时间、协作和基础条件，再逐步增加目标。"),
        "中和": ("力量相对均衡", "盘面没有明显的一边倒信号，结果更依赖选择质量、执行节奏和现实反馈。", "保持稳定节奏，按反馈及时调整，不押注单一方向。"),
    }.get(label, ("结构信号不够明确", "当前启发式不足以支持细分结论。", "补充经审核的规则和现实信息后再判断。"))
    subject = {
        "综合": ("整体", "看主要趋势和下一步行动"),
        "命运": ("长期走势", "看阶段节奏和仍可调整的选择"),
        "感情": ("感情关系", "看沟通、边界和回应是否对等"),
        "事业": ("事业", "看目标、职责、资源和交付节奏"),
        "财运": ("财务", "看现金流、成本、回款和风险承受力"),
        "学业": ("学习", "看专注、方法和持续执行"),
        "出行": ("出行", "看时间安排、交通和备用方案"),
        "交易": ("交易", "看价格、交付、违约和退出条件"),
        "健康参考": ("健康参考", "只看作息和压力管理，不作医学诊断"),
        "失物": ("失物查找", "当前命盘不适合定位物品，只能提醒按线索排查"),
        "选择判断": ("选择", "看关键条件、机会成本和可撤回性"),
    }.get(category, ("整体", "看主要趋势和下一步行动"))
    category_outcome = {
        "综合": "它只概括当前结构和下一步行动，不替代具体事件判断",
        "命运": "它更像阶段节奏提示，仍要靠具体选择和持续行动验证",
        "感情": "它只提示互动方式和边界，不等于对方一定会回应",
        "事业": "它优先反映目标、职责和资源如何承接，不直接判定职位结果",
        "财运": "它只提示现金流和风险管理，不代表收入、投资或发财保证",
        "学业": "它优先反映方法和执行稳定性，不直接保证考试分数",
        "出行": "它只提示准备和节奏，不替代实时交通、天气或安全信息",
        "交易": "它只提示谈判和履约边界，不替代合同、价格和法律核验",
        "健康参考": "它只能提醒作息和压力管理，不能用于诊断或改动治疗",
        "失物": "它不能定位物品，只能把排查顺序和线索管理讲清楚",
        "选择判断": "它帮助列出取舍条件，不替用户替代现实决策",
    }.get(category, "它只概括当前结构和下一步行动，不替代具体事件判断")
    stance = f"{subject[0]}：{tone[0]}"
    focus_text = subject[1][1:] if subject[1].startswith("看") else subject[1]
    result = f"从{subject[0]}角度看，{tone[1]}；重点关注{focus_text}。{category_outcome}。"
    return {
        "stance": stance,
        "result": result,
        "advice": tone[2],
        "focus": subject[1],
    }


def _bazi_plain_language(
    chart: dict[str, Any],
    question_category: str,
    evidence: list[dict[str, Any]],
    technical_summary: str,
) -> dict[str, Any]:
    strength = chart["day_master_strength"]
    label = strength["label"]
    strength_text = {
        "偏强": {
            "stance": "先疏导再发力",
            "result": "当前日主力量偏强，主动性和推动力比较明显；做事有冲劲，但要留意用力过度、节奏过快或把所有事情都自己扛下来的情况。",
            "advice": "把力量转成具体成果，给自己留下复盘和调整空间。",
        },
        "偏弱": {
            "stance": "先补基础再推进",
            "result": "当前日主力量偏弱，单靠硬撑容易消耗较大；先补充资源、建立支持和稳定节奏，比马上扩大目标更稳妥。",
            "advice": "优先稳住作息、资源和协作关系，再逐步提高目标。",
        },
        "中和": {
            "stance": "保持平衡、按计划推进",
            "result": "当前日主力量处在相对中和的区间，没有明显的一边倒信号；成败更依赖具体选择、执行节奏和现实反馈。",
            "advice": "维持稳定节奏，遇到新信息时及时调整，不必过度押注单一方向。",
        },
    }.get(label, {
        "stance": "先补充信息再判断",
        "result": "当前规则库没有给出足够明确的旺衰倾向，暂时不适合下确定结论。",
        "advice": "补充经过审核的规则和现实信息后再细分。",
    })
    category = _normalize_question_category(question_category)
    question = _question_label(category)
    category_reading = _bazi_category_reading(chart, category, strength_text)
    answer = f"针对{question}，本次按“{_category_focus(category)}”来读：{category_reading['result']}"
    action = f"{category_reading['advice']}{_bazi_category_action(category)}"
    month_branch = strength.get("month_branch", "未知")
    month_element = strength.get("month_element", "未知")
    element_text = "、".join(f"{key}{value}次" for key, value in chart.get("element_counts", {}).items())
    relation_text = "、".join(item.get("text", "") for item in chart.get("relations", [])) or "未命中本版基础地支关系"
    basis = [
        f"命盘结构：日主为{chart['day_master']['stem']}，五行属{chart['day_master']['element']}；月令为{month_branch}（{month_element}）。",
        f"旺衰依据：本版采用“{strength.get('method', '当前启发式')}”，综合月令、天干、地支本气和藏干，评分 {strength.get('score', '—')}，结果标为“{label}”。",
        f"五行统计：{element_text}；地支关系：{relation_text}。",
        f"问题视角：本次选择“{question}”，程序重点读取{category_reading['focus']}。",
        *_rule_basis(evidence),
    ]
    return {
        "question": question,
        "stance": category_reading["stance"],
        "answer": answer,
        "basis": basis,
        "suggestion": action,
        "scope": "这是当前规则版本根据命盘结构给出的趋势参考，不是对具体事件的确定预测；旺衰和用神仍需结合流派、案例和现实信息复核。",
        "technical_summary": technical_summary,
        "analysis_lens": category_reading["focus"],
    }


def _meihua_category_action(question_category: str) -> str:
    return _category_action(question_category)


def _meihua_category_reading(
    relation: str,
    question_category: str,
    relation_text: dict[str, str],
) -> dict[str, str]:
    category = _normalize_question_category(question_category)
    relation_signal = {
        "用生体": "外部资源、他人或环境对这一方有支持倾向",
        "体克用": "自身对外部事项的推动和掌控感较强",
        "比和": "双方因素同类，局面更容易保持协调",
        "体生用": "这一方需要先投入时间、精力或资源",
        "用克体": "外部条件对这一方形成压力或限制",
    }.get(relation, "体用关系暂未落入已解释的模式")
    category_signal = {
        "综合": "先看整体节奏和现实反馈",
        "命运": "把它当作阶段环境的提示，观察后续变化",
        "感情": "把它落到双方回应、沟通质量和边界上",
        "事业": "把它落到岗位目标、团队资源和交付责任上",
        "财运": "把它落到现金流、回款真实性和投入上限上",
        "学业": "把它落到学习方法、专注时段和复盘上",
        "出行": "把它落到时间、路线和备用安排上",
        "交易": "把它落到价格、交付、违约和退出条件上",
        "健康参考": "只把它落到休息和症状记录上，不作诊断",
        "失物": "把它落到最后位置、移动路径和可核验线索上",
        "选择判断": "把它落到选项条件、机会成本和可撤回性上",
    }.get(category, "先看整体节奏和现实反馈")
    focus = _category_focus(category)
    stance_prefix = {
        "综合": "卦象结构",
        "命运": "阶段节奏",
        "感情": "关系互动",
        "事业": "事业推进",
        "财运": "资金与回报",
        "学业": "学习投入",
        "出行": "行程条件",
        "交易": "交易条件",
        "健康参考": "身心节奏",
        "失物": "线索排查",
        "选择判断": "选择条件",
    }
    stance = f"{stance_prefix.get(category, '问题')}：{relation_text['stance']}"
    result = (
        f"针对{_question_label(category)}，{relation_signal}；本次{category_signal}，重点看{focus}。"
        f"因此更适合把‘{relation}’当成{stance_prefix.get(category, '问题')}上的结构提示，"
        "还要用现实信息核对，不能单靠卦名保证结果。"
    )
    return {"stance": stance, "result": result, "focus": focus}


def _meihua_plain_language(
    result: dict[str, Any],
    question_category: str,
    evidence: list[dict[str, Any]],
    technical_summary: str,
) -> dict[str, Any]:
    body_use = result["body_use"]
    relation = body_use["relation"]
    relation_text = {
        "用生体": {
            "stance": "外部有支持",
            "result": "外部条件、他人或环境对你有帮助，事情比较容易得到支持；关键是把这份支持接住并落实。",
            "advice": "可以推进，但要把口头帮助变成明确的时间、资源或行动。",
        },
        "体克用": {
            "stance": "自己较能掌控",
            "result": "你对事情的推动力较强，主动处理有机会打开局面；但如果控制过度，也可能增加摩擦。",
            "advice": "可以主动推进，同时给对方和环境留出协商空间。",
        },
        "比和": {
            "stance": "相对平稳",
            "result": "体用同类，事情更容易保持协调和稳定；它更像是稳步观察、逐渐推进的局面，不是突然翻盘的信号。",
            "advice": "保持现有节奏，先确认细节和持续性，不必急着做大幅调整。",
        },
        "体生用": {
            "stance": "先付出后见效",
            "result": "你这一方需要先投入时间、精力或资源，事情可能伴随消耗；短期不要只看马上得到的回报。",
            "advice": "可以推进，但要先算清成本、边界和自己能承受的投入。",
        },
        "用克体": {
            "stance": "有压力、需要谨慎",
            "result": "外部条件对你形成压力或阻碍，事情推进不会特别轻松；先处理风险和限制，比勉强硬推更重要。",
            "advice": "先降低风险、补足信息和准备备用方案，再决定是否继续投入。",
        },
    }.get(relation, {
        "stance": "暂不明确",
        "result": "当前体用关系没有落入已解释的模式，暂时不宜下确定结论。",
        "advice": "补充问题背景并由人工复核后再判断。",
    })
    category = _normalize_question_category(question_category)
    question = _question_label(category)
    category_reading = _meihua_category_reading(relation, category, relation_text)
    answer = category_reading["result"]
    action = f"{relation_text['advice']}{_meihua_category_action(category)}"
    variants = result.get("variants", {})
    base_name = variants.get("本卦", {}).get("name", "未知")
    changed_name = variants.get("变卦", {}).get("name", "未知")
    mutual_name = variants.get("互卦", {}).get("name", "未知")
    method = result.get("metadata", {}).get("method", "manual")
    method_text = {
        "time": "按农历年月日时取数",
        "numbers": "按输入的两个数字取数",
        "manual": "按手动指定的上下卦和动爻",
    }.get(method, method)
    basis = [
        f"卦象结构：本卦为{base_name}，第{result['moving_line']}爻动，变卦为{changed_name}；互卦为{mutual_name}。",
        f"体用关系：体卦为{body_use['body']['name']}（{body_use['body']['element']}），用卦为{body_use['use']['name']}（{body_use['use']['element']}），判断为“{relation}”。",
        f"起卦方式：{method_text}；动爻所在位置为{body_use.get('moving_zone', '未知')}。",
        f"问题视角：本次选择“{question}”，程序重点读取{category_reading['focus']}。",
        *_rule_basis(evidence),
    ]
    return {
        "question": question,
        "stance": category_reading["stance"],
        "answer": answer,
        "basis": basis,
        "suggestion": action,
        "scope": "这是当前规则版本根据卦象结构给出的趋势参考，不是确定承诺；取象仍需结合问题背景、现实证据和人工复核。",
        "technical_summary": technical_summary,
        "analysis_lens": category_reading["focus"],
    }


def _bazi_report(chart: dict[str, Any], question_category: str = "综合") -> dict[str, Any]:
    question_category = _normalize_question_category(question_category)
    features = {
        "day_master_element": chart["day_master"]["element"],
        "element_counts": chart["element_counts"],
        "relations": chart["relations"],
        "strength_label": chart["day_master_strength"]["label"],
        "strength_method": chart["day_master_strength"].get("method"),
        "month_element": chart["day_master_strength"].get("month_element"),
        "question_category": question_category,
    }
    evidence = evaluate("bazi", features, chart["school"], chart["rule_version"])
    conclusions = [item["conclusion"] for item in evidence]
    if not conclusions:
        conclusions = ["当前规则库没有命中足够的判断条件，建议补充经过审核的规则后再进行细分分析。"]
    counts = chart["element_counts"]
    strongest = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0]
    technical_summary = (
        f"日主为{chart['day_master']['stem']}（{chart['day_master']['element']}），"
        f"当前简化五行统计中{strongest[0]}出现{strongest[1]}次，"
        f"透明启发式旺衰判断为{chart['day_master_strength']['label']}。"
        "本报告仅呈现已加载规则的结构化判断，不替代人工辨证。"
    )
    plain_language = _bazi_plain_language(chart, question_category, evidence, technical_summary)
    return {
        "title": "八字规则分析",
        "domain": "bazi",
        "school": chart["school"],
        "version": chart["rule_version"],
        "summary": plain_language["answer"],
        "technical_summary": technical_summary,
        "plain_language": plain_language,
        "analysis_lens": plain_language.get("analysis_lens", _category_focus(question_category)),
        "sections": [
            {"title": "结构概览", "items": [technical_summary]},
            {"title": "规则判断", "items": conclusions},
            {"title": "使用说明", "items": [plain_language["scope"]]},
        ],
        "evidence": evidence,
        "question_category": question_category,
    }


def _meihua_report(result: dict[str, Any], question_category: str = "综合") -> dict[str, Any]:
    question_category = _normalize_question_category(question_category)
    body_use = result["body_use"]
    features = {
        "body_use_relation": body_use["relation"],
        "moving_zone": body_use["moving_zone"],
        "use_element": body_use["use"]["element"],
        "method": result["metadata"].get("method"),
        "moving_line": result["moving_line"],
        "question_category": question_category,
    }
    evidence = evaluate("meihua", features, result["school"], result["rule_version"])
    conclusions = [item["conclusion"] for item in evidence]
    if not conclusions:
        conclusions = ["当前规则库没有命中足够的判断条件，建议补充经过审核的规则后再进行细分分析。"]
    technical_summary = (
        f"体卦为{body_use['body']['name']}（{body_use['body']['element']}），"
        f"用卦为{body_use['use']['name']}（{body_use['use']['element']}），"
        f"体用关系为“{body_use['relation']}”。"
    )
    plain_language = _meihua_plain_language(result, question_category, evidence, technical_summary)
    return {
        "title": "梅花易数规则解读",
        "domain": "meihua",
        "school": result["school"],
        "version": result["rule_version"],
        "summary": plain_language["answer"],
        "technical_summary": technical_summary,
        "plain_language": plain_language,
        "analysis_lens": plain_language.get("analysis_lens", _category_focus(question_category)),
        "sections": [
            {"title": "体用概览", "items": [technical_summary]},
            {"title": "规则判断", "items": conclusions},
            {"title": "使用说明", "items": [plain_language["scope"]]},
        ],
        "evidence": evidence,
        "question_category": question_category,
    }


def _algorithm_evidence(domain: str, school: str, version: str, items: list[tuple[str, str, str, int]]) -> list[dict[str, Any]]:
    """Create evidence cards using the same source-bound rules Stone sees.

    The deterministic engines still provide the concrete values in
    ``conclusion``.  Rule metadata comes from the canonical knowledge pack so
    the UI, Stone context, and release gate all point to the same rule_id and
    source_id.
    """
    rule_index = {rule.get("rule_id"): rule for rule in all_rules()}
    cards = []
    for rule_id, name, conclusion, weight in items:
        canonical = rule_index.get(rule_id, {})
        source = {
            "id": canonical.get("source_id", f"{domain}-baseline"),
            "title": canonical.get("source_title", "本地确定性算法说明（待流派校勘）"),
            "author": canonical.get("source_author", "玄衡本地规则组"),
            "chapter": canonical.get("source_chapter", "基线公式与解释边界"),
            "page": canonical.get("source_page", ""),
            "url": canonical.get("source_url", ""),
            "status": canonical.get("source_status", "needs-edition-review"),
        }
        cards.append({
            "rule_id": rule_id,
            "rule_name": canonical.get("rule_name", name),
            "school": canonical.get("school", school),
            "version": canonical.get("version", version),
            "weight": weight,
            "conclusion": conclusion,
            "explanation": canonical.get("explanation", "本条为当前本地基线公式的可追溯说明，正式使用前需要按选定流派和授权底本复核。"),
            "source": source,
            "conditions": canonical.get("conditions", []),
        })
    return cards


def _qimen_report(result: dict[str, Any], question_category: str = "综合") -> dict[str, Any]:
    question_category = _normalize_question_category(question_category)
    focus = result["focus_palace"]
    door = focus["door"]
    if door in {"休门", "生门", "开门"}:
        door_class = "support"
        stance = "有空间，宜稳步推进"
        answer_text = "当前用门偏向支持和展开，事情有可利用的空间；先把资源、责任和时间安排落实，推进会更稳。"
        suggestion = "可以行动，但要把机会落实成明确的下一步，不要只停留在判断上。"
    elif door in {"伤门", "死门", "惊门"}:
        door_class = "risk"
        stance = "先控风险再行动"
        answer_text = "当前用门提示阻力、冲突或不确定性增加，事情不适合只凭一时冲动推进；先把风险和退路看清楚。"
        suggestion = "先补信息、留备用方案，再决定投入多少时间和资源。"
    else:
        door_class = "information"
        stance = "先理清信息和节奏"
        answer_text = "当前用门更强调信息、沟通和节奏，结果取决于是否把细节理顺；适合边核实边推进。"
        suggestion = "把关键人、关键时间和关键条件列清楚，再按轻重缓急行动。"
    category = _normalize_question_category(question_category)
    question = _question_label(category)
    category_focus = _category_focus(category)
    qimen_focus = {
        "综合": "整体局势和下一步行动",
        "命运": "阶段窗口和可调整的节奏",
        "感情": "沟通、边界和对方回应",
        "事业": "岗位目标、合作资源和交付时间",
        "财运": "资金流、成本、回款和止损条件",
        "学业": "学习安排、专注和反馈周期",
        "出行": "出发时间、路线和备用方案",
        "交易": "价格、交付、违约和退出条件",
        "健康参考": "休息、症状记录和专业检查",
        "失物": "最后出现位置、移动路径和可核验线索",
        "选择判断": "关键条件、机会成本和可撤回性",
    }.get(category, category_focus)
    category_stance = {
        "support": {"事业": "事业有窗口但先落责任", "财运": "财运有机会但先核现金流", "感情": "关系有回应但先讲清边界", "学业": "学习有进展但先定计划", "出行": "出行有条件但先核路线", "交易": "交易可谈但先写清条款"},
        "risk": {"事业": "事业先控冲突和风险", "财运": "财运先守住本金和退路", "感情": "关系先降温并核对事实", "学业": "学习先处理干扰和压力", "出行": "出行先排除路线风险", "交易": "交易先暂停并核验条款"},
        "information": {"事业": "事业先补信息再定节奏", "财运": "财运先核数据和回款", "感情": "关系先把话说明白", "学业": "学习先整理方法和节奏", "出行": "出行先确认时间和交通", "交易": "交易先补齐关键条件"},
    }.get(door_class, {})
    lens_stance = category_stance.get(category, f"{question}先看{qimen_focus}")
    category_result = {
        "综合": "先用现实反馈检验整体节奏",
        "命运": "只把它看作阶段窗口，不把局式当成宿命安排",
        "感情": "把门的信号落到沟通和边界，不替对方表态",
        "事业": "把门的信号落到职责、资源和交付，不直接判定升降",
        "财运": "把门的信号落到现金流、回款和止损，不承诺收益",
        "学业": "把门的信号落到计划、专注和复盘，不保证成绩",
        "出行": "把门的信号落到路线和备用安排，不替代实时安全信息",
        "交易": "把门的信号落到合同和退出条件，不替代法律核验",
        "健康参考": "只作为休息和就医信息整理，不作医学判断",
        "失物": "只作为线索排序，不把宫位当成物品定位",
        "选择判断": "把门的信号拆成可比较条件，保留退出方案",
    }.get(category, "先用现实反馈检验整体节奏")
    answer = f"针对{question}，奇门结果给出的重点是“{lens_stance}”：{answer_text}{category_result}。本次只按{qimen_focus}读取，不把用门单独当成确定结果。"
    evidence = _algorithm_evidence("qimen", result["school"], result["rule_version"], [
        ("qimen_layout_v1", "九宫排布", f"当前为{result['dun_type']}第{result['ju_number']}局，按本地透明公式生成九宫。", 4),
        ("qimen_focus_v1", "值时宫与用门", f"当前重点宫为{focus['name']}宫，落{focus['door']}、{focus['star']}、{focus['deity']}。", 3),
        ("qimen_boundary_v1", "流派校勘边界", result["metadata"]["interpretation_boundary"], 2),
    ])
    technical = f"{result['dun_type']}第{result['ju_number']}局；重点宫为{focus['name']}（{focus['direction']}），用门为{focus['door']}，值星为{focus['star']}，值神为{focus['deity']}。"
    plain = {
        "question": question,
        "stance": lens_stance,
        "answer": answer,
        "basis": [
            f"起局信息：{result['metadata']['solar_datetime']}，农历{result['metadata']['lunar_date']}，时支为{result['metadata']['lunar_hour_branch']}。",
            f"局式信息：{result['dun_type']}第{result['ju_number']}局；日干为{result['day_stem']}，时干为{result['hour_stem']}。",
            f"重点宫信息：{focus['name']}宫（{focus['direction']}）落{focus['door']}、{focus['star']}、{focus['deity']}，因此先按“{stance}”理解。",
            f"问题视角：本次选择“{question}”，重点核对{qimen_focus}。",
            *[f"规则依据：{item['rule_name']}。{item['conclusion']}（版本 {item['version']}，来源：{item['source']['title']}）" for item in evidence],
        ],
        "suggestion": f"{suggestion}{_category_action(category)}",
        "scope": result["metadata"]["interpretation_boundary"],
        "technical_summary": technical,
        "analysis_lens": qimen_focus,
    }
    return {
        "title": "奇门遁甲局式解读",
        "domain": "qimen",
        "school": result["school"],
        "version": result["rule_version"],
        "summary": answer,
        "technical_summary": technical,
        "plain_language": plain,
        "analysis_lens": plain.get("analysis_lens", _category_focus(question_category)),
        "sections": [
            {"title": "局式概览", "items": [technical]},
            {"title": "规则判断", "items": [item["conclusion"] for item in evidence]},
            {"title": "使用说明", "items": [plain["scope"]]},
        ],
        "evidence": evidence,
        "question_category": question_category,
    }


def _liuren_report(result: dict[str, Any], question_category: str = "综合") -> dict[str, Any]:
    question_category = _normalize_question_category(question_category)
    focus = result["focus"]
    tone_text = {
        "稳": ("先稳住再推进", "当前落在大安，事情更看重稳定、秩序和按计划推进。"),
        "缓": ("耐心等条件成熟", "当前落在留连，事情容易反复或延后，过早催促反而增加消耗。"),
        "喜": ("抓住窗口快速行动", "当前落在速喜，消息和进展偏快，及时回应更容易接住机会。"),
        "慎": ("先沟通再决定", "当前落在赤口，沟通摩擦和误解风险较高，先确认事实再做决定。"),
        "顺": ("小步推进见成效", "当前落在小吉，有渐进的小幅帮助，适合把事情拆小并持续推进。"),
        "空": ("先补信息再下结论", "当前落在空亡，条件或信息尚不完整，急着定论容易落空。"),
    }
    stance, answer_text = tone_text.get(focus["tone"], ("先补充信息", "当前结果需要更多现实信息配合判断。"))
    category = _normalize_question_category(question_category)
    question = _question_label(category)
    category_focus = {
        "综合": "整体节奏和下一步行动",
        "命运": "阶段变化和等待/行动的节奏",
        "感情": "沟通回应和关系温度",
        "事业": "任务推进、协作和时间窗口",
        "财运": "回款速度、成本和风险控制",
        "学业": "学习进度和专注时间",
        "出行": "出发时机、路况和备用安排",
        "交易": "对方回应、交付和退出条件",
        "健康参考": "休息和症状变化，不作诊断",
        "失物": "最后接触时间、位置和移动线索",
        "选择判断": "信息是否齐全以及是否值得马上决定",
    }.get(category, _category_focus(category))
    category_stance = {
        "稳": {"事业": "事业先按计划稳步推进", "财运": "财运先守现金流再扩张", "感情": "关系先保持稳定沟通", "出行": "出行按计划并留余量"},
        "缓": {"事业": "事业先等条件成熟", "财运": "财运先等数据和回款确认", "感情": "关系先给彼此时间", "交易": "交易先不要催促"},
        "喜": {"事业": "事业及时抓住窗口", "财运": "财运及时核实机会", "感情": "关系及时回应互动", "交易": "交易及时确认条款"},
        "慎": {"事业": "事业先处理沟通摩擦", "财运": "财运先核对风险信息", "感情": "关系先避免误会升级", "交易": "交易先把争议写清楚"},
        "顺": {"事业": "事业适合小步积累", "财运": "财运适合小额验证", "感情": "关系适合持续回应", "交易": "交易适合分段确认"},
        "空": {"事业": "事业先补岗位和资源信息", "财运": "财运先补数据再判断", "感情": "关系先确认真实意愿", "交易": "交易先补齐关键条件"},
    }.get(focus["tone"], {})
    lens_stance = category_stance.get(category, f"{question}：{stance}")
    category_objective = {
        "综合": "先把课位当作整体节奏提示，再核对现实反馈",
        "命运": "把它当作阶段节奏参考，不把课位当成宿命安排",
        "感情": "先看双方是否持续回应和尊重边界，不替对方表态",
        "事业": "先核对任务、协作和时间节点，再决定是否加码",
        "财运": "先守住现金流、成本和回款，再考虑扩张或投入",
        "学业": "先安排专注时段和复习节奏，再用反馈调整方法",
        "出行": "先核对出发时间、路况和备用路线，再安排出发",
        "交易": "先确认交付、回款、违约和退出条款，再决定是否成交",
        "健康参考": "先看休息和实际症状，必要时及时咨询专业人士，不作诊断",
        "失物": "先按最后接触时间、位置和移动路径逐项排查",
        "选择判断": "先补齐关键条件、成本和退出方案，再做决定",
    }.get(category, "先把课位当作整体节奏提示，再核对现实反馈")
    tone_guidance = {
        "稳": "当前节奏偏稳，适合按计划推进",
        "缓": "当前节奏偏慢，先等关键条件成熟",
        "喜": "当前窗口偏快，抓住机会但先核实关键条件",
        "慎": "当前沟通或执行风险偏高，先核对事实再行动",
        "顺": "当前有小幅助力，适合小步试行并持续复核",
        "空": "当前信息还不完整，先补证据再下结论",
    }.get(focus["tone"], "当前信息仍需补充，先核对事实再行动")
    answer = (
        f"针对{question}，本次小六壬落在{focus['name']}。{tone_guidance}；{category_objective}。"
        f"课位本身的基础提示是：{answer_text}重点核对{category_focus}，不能把课位当成结果保证。"
    )
    evidence = _algorithm_evidence("liuren", result["school"], result["rule_version"], [
        ("xiaoliuren_steps_v1", "三步落位", "按月份、日期、时辰依次顺数，最终时辰落位作为当前结果。", 4),
        ("xiaoliuren_position_v1", "六位象义", f"当前落在{focus['name']}，对应“{focus['meaning']}”。", 3),
        ("xiaoliuren_boundary_v1", "解释边界", result["metadata"]["interpretation_boundary"], 2),
    ])
    technical = f"月份落{result['steps'][0]['name']}，日期落{result['steps'][1]['name']}，时辰落{result['steps'][2]['name']}；最终结果为{focus['name']}。"
    plain = {
        "question": question,
        "stance": lens_stance,
        "answer": answer,
        "basis": [
            f"取数信息：月份 {result['numbers']['month']}、日期 {result['numbers']['day']}、时辰 {result['numbers']['hour']}。",
            f"三步落位：月份为{result['steps'][0]['name']}，日期为{result['steps'][1]['name']}，时辰为{result['steps'][2]['name']}。",
            f"六位含义：{focus['name']}属{focus['element']}，方向取{focus['direction']}，本版解释为“{focus['meaning']}”。",
            f"问题视角：本次选择“{question}”，重点核对{category_focus}。",
            *[f"规则依据：{item['rule_name']}。{item['conclusion']}（版本 {item['version']}，来源：{item['source']['title']}）" for item in evidence],
        ],
        "suggestion": f"{focus['meaning']}{_category_action(category)}",
        "scope": result["metadata"]["interpretation_boundary"],
        "technical_summary": technical,
        "analysis_lens": category_focus,
    }
    return {
        "title": "小六壬三传解读",
        "domain": "liuren",
        "school": result["school"],
        "version": result["rule_version"],
        "summary": answer,
        "technical_summary": technical,
        "plain_language": plain,
        "analysis_lens": plain.get("analysis_lens", _category_focus(question_category)),
        "sections": [
            {"title": "三传概览", "items": [technical]},
            {"title": "规则判断", "items": [item["conclusion"] for item in evidence]},
            {"title": "使用说明", "items": [plain["scope"]]},
        ],
        "evidence": evidence,
        "question_category": question_category,
    }


def _liuyao_report(result: dict[str, Any], question_category: str = "综合") -> dict[str, Any]:
    question_category = _normalize_question_category(question_category)
    moving_count = len(result["moving_lines"])
    if moving_count == 0:
        stance = "局面相对稳定"
        answer_text = "当前没有动爻，事情更像是在既有条件中运行；重点是把现状看清楚、把细节做好。"
        suggestion = "先保持节奏，观察现实反馈，不必为了求变而强行改变。"
    elif moving_count <= 2:
        stance = "有变化，抓住关键点"
        answer_text = f"当前有 {moving_count} 个动爻，事情存在明确变化；先抓住动爻对应的关键环节，再看后续如何转化。"
        suggestion = "把变化集中到具体的人、事和时间点上，先处理最关键的一项。"
    else:
        stance = "变化较多，先稳住"
        answer_text = f"当前有 {moving_count} 个动爻，局面变化较多；先稳住基本盘，避免同时做太多决定。"
        suggestion = "先降低变量、保留退路，再按优先级逐项处理。"
    category = _normalize_question_category(question_category)
    question = _question_label(category)
    category_focus = {
        "综合": "整体变化和下一步行动",
        "命运": "阶段变化、可调整空间和后续反馈",
        "感情": "双方态度、互动变化和沟通节点",
        "事业": "岗位任务、合作关系和交付节点",
        "财运": "收支变化、回款节点和止损边界",
        "学业": "学习方法、考试节点和持续投入",
        "出行": "行程变化、交通节点和备用路线",
        "交易": "价格变化、交付节点和退出条件",
        "健康参考": "休息变化和就医信息，不作诊断",
        "失物": "物品移动节点、最后线索和排查顺序",
        "选择判断": "每个选项的变化成本和可逆性",
    }.get(category, _category_focus(category))
    change_focus = {
        0: "变化信号少，先把现状和事实核对清楚",
        1: "变化集中在一个关键节点，先处理该节点",
        2: "变化集中在少数环节，逐项验证不要扩散",
    }.get(moving_count, "变化分散在多个环节，先降低同时变动的事项")
    lens_stance = {
        "事业": f"事业：{change_focus}",
        "财运": f"财运：{change_focus}",
        "感情": f"感情：{change_focus}",
        "交易": f"交易：{change_focus}",
        "学业": f"学业：{change_focus}",
        "出行": f"出行：{change_focus}",
        "选择判断": f"选择：{change_focus}",
    }.get(category, f"{question}：{stance}")
    category_result = {
        "综合": "先把变化拆成现实中的下一步行动",
        "命运": "把变化当作阶段反馈，不把它写成不可改变的命运",
        "感情": "把动爻对应到互动和沟通节点，不替对方下结论",
        "事业": "把动爻对应到任务、合作和交付节点，不直接判定升职",
        "财运": "把动爻对应到收支、回款和止损节点，不承诺收益",
        "学业": "把动爻对应到方法、考试节点和投入，不保证分数",
        "出行": "把动爻对应到行程变化和交通节点，不替代实时路况",
        "交易": "把动爻对应到价格、交付和退出节点，不替代合同核验",
        "健康参考": "只把动爻作为休息变化记录，不作医学判断",
        "失物": "把动爻作为移动线索排序，不当作定位保证",
        "选择判断": "把动爻对应到每个选项的成本和可逆性",
    }.get(category, "先把变化拆成现实中的下一步行动")
    answer = f"针对{question}，六爻本次重点看{category_focus}，判断为“{lens_stance}”：{answer_text}{category_result}。这只说明本卦到变卦的结构变化，不能脱离现实信息保证结果。"
    base_name = result["variants"]["本卦"]["name"]
    changed_name = result["variants"]["变卦"]["name"]
    mutual_name = result["variants"]["互卦"]["name"]
    evidence = _algorithm_evidence("liuyao", result["school"], result["rule_version"], [
        ("liuyao_lines_v1", "六爻取值", "6、7、8、9分别表示老阴、少阳、少阴、老阳；6和9标记为动爻。", 4),
        ("liuyao_variants_v1", "本变互卦", f"本卦为{base_name}，变卦为{changed_name}，互卦为{mutual_name}。", 3),
        ("liuyao_boundary_v1", "排盘边界", result["metadata"]["interpretation_boundary"], 2),
    ])
    technical = f"本卦{base_name}，变卦{changed_name}，互卦{mutual_name}；动爻为{','.join(f'第{line}爻' for line in result['moving_lines']) if result['moving_lines'] else '无'}。"
    plain = {
        "question": question,
        "stance": lens_stance,
        "answer": answer,
        "basis": [
            f"爻值记录：{'、'.join(str(value) for value in result['values'])}（从初爻到上爻）。",
            f"卦象变化：本卦为{base_name}，变卦为{changed_name}，互卦为{mutual_name}。",
            f"动爻数量：{moving_count} 个；{technical}",
            f"问题视角：本次选择“{question}”，重点核对{category_focus}。",
            *[f"规则依据：{item['rule_name']}。{item['conclusion']}（版本 {item['version']}，来源：{item['source']['title']}）" for item in evidence],
        ],
        "suggestion": f"{suggestion}{_category_action(category)}",
        "scope": result["metadata"]["interpretation_boundary"],
        "technical_summary": technical,
        "analysis_lens": category_focus,
    }
    return {
        "title": "六爻卦象解读",
        "domain": "liuyao",
        "school": result["school"],
        "version": result["rule_version"],
        "summary": answer,
        "technical_summary": technical,
        "plain_language": plain,
        "analysis_lens": plain.get("analysis_lens", _category_focus(question_category)),
        "sections": [
            {"title": "卦象概览", "items": [technical]},
            {"title": "规则判断", "items": [item["conclusion"] for item in evidence]},
            {"title": "使用说明", "items": [plain["scope"]]},
        ],
        "evidence": evidence,
        "question_category": question_category,
    }


def build_report(domain: str, result: dict[str, Any], question_category: str = "综合") -> dict[str, Any]:
    if domain == "bazi":
        return _bazi_report(result, question_category)
    if domain == "meihua":
        return _meihua_report(result, question_category)
    if domain == "qimen":
        return _qimen_report(result, question_category)
    if domain == "liuren":
        return _liuren_report(result, question_category)
    if domain == "liuyao":
        return _liuyao_report(result, question_category)
    raise ValueError("不支持的报告类型")
