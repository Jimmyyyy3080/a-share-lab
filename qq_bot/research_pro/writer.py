"""QQ-native Research Pro writing helpers."""

from __future__ import annotations

import json
import re
from typing import Any


RISK_NOTE = "仅供研究观察，不构成投资建议，需结合人工复核。"
NO_CATALYST_LINE = (
    "当前事件数据未匹配到可用于解释本轮波动的公告、政策或产业消息；"
    "因此不强行贴催化标签，先按资金、量价与板块扩散结构解释。"
)
FORBIDDEN_FRONTEND_TERMS = (
    "cache",
    "artifact",
    "fresh",
    "stale",
    "open_not_checked",
    "market_sync_status",
    "risk_off",
    "risk_on",
    "**",
    "#",
)

DIMENSION_LABELS = {
    "market_environment": "市场环境",
    "industry_theme": "板块题材",
    "price_volume": "量价结构",
    "capital": "资金流向",
    "fundamentals_events": "基本面事件",
    "technical": "技术位置",
    "risk": "风险约束",
    "sector_market": "板块盘面",
    "leaders": "前排强度",
    "catalysts": "催化归因",
}

CONFIDENCE_LABELS = {
    "high": "高可信",
    "medium": "中可信",
    "low": "低可信",
}

CATALYST_LEVEL_LABELS = {
    "strong": "强",
    "medium": "中等",
    "weak": "偏弱",
    "none": "暂无",
}

REGIME_LABELS = {
    "risk_on": "风险偏好回升",
    "risk_off": "风险偏好降温",
    "neutral": "多空相对均衡",
}

MISSING_DOMAIN_LABELS = {
    "capital_flow": "资金流向",
    "fundamentals": "财务",
    "financials": "财务",
    "announcements": "公告",
    "reports": "研报",
    "industry": "行业与板块归属",
    "news": "新闻",
    "stock_news": "个股新闻",
    "events": "事件",
    "stock_events": "个股事件",
    "catalysts": "催化事件",
    "sector_flow": "板块资金流向",
    "sector_realtime_snapshot": "板块实时行情",
    "sector_context": "所属板块与强度",
    "market_context": "市场环境",
    "market_status": "市场状态",
    "market_sentiment": "市场情绪",
    "daily_technical": "历史日线与技术指标",
    "realtime_quote": "实时行情",
    "leaders": "前排个股",
    "dragon_tiger": "龙虎榜",
    "dragon_tiger_detail": "龙虎榜席位",
}


def _fmt_pct(value: Any) -> str:
    try:
        return f"{float(value):+.2f}%"
    except (TypeError, ValueError):
        return "未核验"


def _number(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _fmt_yi(value: Any) -> str:
    try:
        return f"{float(value) / 100000000:.2f} 亿"
    except (TypeError, ValueError):
        return "未核验"


def _fmt_price(value: Any) -> str:
    try:
        return f"{float(value):.2f} 元"
    except (TypeError, ValueError):
        return "未核验"


def _fmt_plain_yi(value: Any) -> str:
    try:
        return f"{float(value) / 100000000:.2f} 亿"
    except (TypeError, ValueError):
        return "未核验"


def _display_value(value: Any, *, fallback: str = "未核验") -> str:
    return fallback if value is None or value == "" else str(value)


def _clean_text(value: Any) -> str:
    text = str(value or "").strip()
    backend_labels = {
        "research_pro_comparison.leaders": "前排个股",
        "research_pro_comparison": "横向比较",
        "daily_basis": "已确认历史日线",
        "intraday_overlay": "盘中行情",
        "confirmed_close": "收盘确认状态",
    }
    for backend_term, reader_label in backend_labels.items():
        text = text.replace(backend_term, reader_label)
    text = re.sub(
        r"[（(]?\s*根据\s*research_pro_pack(?:\.[A-Za-z0-9_]+)+\s*[）)]?",
        "",
        text,
    )
    text = re.sub(
        r"research_pro_pack(?:\.[A-Za-z0-9_]+)*",
        "研究数据",
        text,
    )
    for term in FORBIDDEN_FRONTEND_TERMS:
        text = text.replace(term, "")
    text = (
        text.replace("strong", "强")
        .replace("medium", "中等")
        .replace("weak", "偏弱")
        .replace("none", "暂无")
    )
    return text.strip()


def _public_missing_text(value: Any) -> str:
    text = _clean_text(value)
    if not text:
        return ""
    if text in MISSING_DOMAIN_LABELS:
        return f"{MISSING_DOMAIN_LABELS[text]}数据本次未取到。"
    for key, label in sorted(MISSING_DOMAIN_LABELS.items(), key=lambda item: len(item[0]), reverse=True):
        text = text.replace(key, label)
    return (
        text.replace("证据不完整", "数据覆盖未达评分门槛")
        .replace("证据不足", "数据覆盖未达该维度要求")
        .replace("证据缺失", "数据未取到")
        .replace("暂无证据", "本次未取到对应数据")
        .replace("状态为false", "状态为未确认")
        .replace("状态为true", "状态为已确认")
    )


def _score_counter_and_gap_lines(score: dict[str, Any]) -> tuple[list[str], list[str]]:
    counters: list[str] = []
    gaps: list[str] = []
    for raw in score.get("negative_contributors") or []:
        text = _clean_text(raw)
        if not text:
            continue
        if any(
            marker in text
            for marker in (
                "证据不足",
                "证据不完整",
                "证据缺失",
                "数据缺失",
                "未取到",
                "未覆盖",
                "不可用",
                "未评分",
            )
        ):
            public = _public_missing_text(text)
            if public and public not in gaps:
                gaps.append(public)
        elif text not in counters:
            counters.append(text)
    for raw in score.get("missing_evidence") or []:
        public = _public_missing_text(raw)
        if public and public not in gaps:
            gaps.append(public)
    return counters, gaps


PLACEHOLDER_PHRASES = (
    "所属方向",
    "样本不足",
    "等待确认",
    "待验证",
    "暂无",
    "未核验",
)


def _has_meaningful_text(value: Any) -> bool:
    text = _clean_text(value)
    if not text:
        return False
    for phrase in PLACEHOLDER_PHRASES:
        text = text.replace(phrase, "")
    text = re.sub(
        r"(?:谁带队|谁补涨|谁掉队|假强观察|带队|补涨|掉队|假强|观察|方向|失效|触发|逻辑)",
        "",
        text,
    )
    return bool(re.sub(r"[\W_]+", "", text, flags=re.UNICODE))


def _line_items(items: list[str], limit: int = 4, *, fallback: str = "等待更多有效证据。") -> str:
    cleaned = [_clean_text(item) for item in items if _clean_text(item)]
    if not cleaned:
        cleaned = [fallback]
    return "\n".join(f"{idx}. {item}" for idx, item in enumerate(cleaned[:limit], start=1))


def _driver_attribution_lines(attribution: Any, *, fallback: str = NO_CATALYST_LINE) -> list[str]:
    if not isinstance(attribution, dict):
        return [fallback]
    drivers = attribution.get("drivers") if isinstance(attribution.get("drivers"), list) else []
    lines: list[str] = []
    for item in drivers[:6]:
        if not isinstance(item, dict):
            continue
        emoji = _clean_text(item.get("emoji") or "📌")
        label = _clean_text(item.get("label") or "")
        summary = _clean_text(item.get("summary") or "")
        if label and summary:
            lines.append(f"{emoji} {label}：{summary}")
    unverified = [
        _clean_text(label)
        for label in attribution.get("unverified_labels") or []
        if _clean_text(label)
    ]
    if unverified:
        lines.append(
            f"🧭 当前事件记录未匹配到{'、'.join(unverified)}对应的可核验条目；"
            "补齐事件日期和来源前，不将其计入归因。"
        )
    if not lines:
        lines = [fallback]
    return lines


def _catalyst_pack_lines(catalyst_pack: Any) -> list[str]:
    if not isinstance(catalyst_pack, dict):
        return [NO_CATALYST_LINE]
    items = catalyst_pack.get("items") if isinstance(catalyst_pack.get("items"), list) else []
    lines: list[str] = []
    for item in items[:6]:
        if not isinstance(item, dict):
            continue
        label = _clean_text(item.get("label") or item.get("type") or "催化证据")
        summary = _clean_text(item.get("summary") or item.get("title") or "")
        date = _clean_text(item.get("date") or "")
        confidence = CONFIDENCE_LABELS.get(str(item.get("confidence") or "medium"), "中可信")
        if not label or not summary or not date:
            continue
        related = item.get("related_themes") if isinstance(item.get("related_themes"), list) else []
        related_text = ""
        if related:
            related_text = f"，关联 {'、'.join(_clean_text(value) for value in related[:3] if _clean_text(value))}"
        lines.append(f"{label}：{summary}（{date}，{confidence}{related_text}）")
    return lines or [NO_CATALYST_LINE]


def _catalyst_conviction_lines(conviction: Any) -> list[str]:
    if not isinstance(conviction, dict):
        return [NO_CATALYST_LINE]
    summary = _clean_text(conviction.get("summary") or "")
    level = CATALYST_LEVEL_LABELS.get(str(conviction.get("level") or ""), _clean_text(conviction.get("level") or "暂无"))
    score = conviction.get("score")
    lines: list[str] = []
    if summary:
        score_text = f"，强度 {score}/100" if isinstance(score, (int, float)) else ""
        lines.append(f"催化可信度：{level}{score_text}。{summary}")
    verified = conviction.get("verified_drivers") if isinstance(conviction.get("verified_drivers"), list) else []
    for item in verified[:3]:
        if not isinstance(item, dict):
            continue
        label = _clean_text(item.get("label") or "已验证线索")
        detail = _clean_text(item.get("summary") or item.get("title") or "")
        if detail:
            lines.append(f"已验证：{label}，{detail}")
    watch_only = conviction.get("watch_only_drivers") if isinstance(conviction.get("watch_only_drivers"), list) else []
    if watch_only:
        labels = [
            _clean_text(item.get("label") or item.get("summary") or "")
            for item in watch_only
            if isinstance(item, dict) and _clean_text(item.get("label") or item.get("summary") or "")
        ]
        if labels:
            lines.append(f"观察线索：{'、'.join(labels[:3])}，还需要资金或事件继续确认。")
    missing = [
        _clean_text(value)
        for value in (conviction.get("missing_drivers") or [])
        if _clean_text(value)
    ]
    if missing:
        lines.append(
            f"待补事件记录：{'、'.join(missing[:3])}；"
            "当前先不把这些线索计入催化强度。"
        )
    return lines or [NO_CATALYST_LINE]


def _score_label(score: dict[str, Any]) -> str:
    if score.get("show_score"):
        return f"{score.get('total')}/100，{score.get('rating')}"
    valid_count = int(_number(score.get("valid_dimension_count")) or 0)
    dimension_count = int(_number(score.get("dimension_count")) or 0)
    if dimension_count:
        return f"有效覆盖 {valid_count}/{dimension_count}，暂不定级"
    return str(score.get("rating") or "暂不定级")


def _dimension_lines(score: dict[str, Any], *, limit: int = 7) -> list[str]:
    dimensions = score.get("dimensions") if isinstance(score.get("dimensions"), dict) else {}
    lines: list[str] = []
    for key, item in dimensions.items():
        if not isinstance(item, dict):
            continue
        if item.get("human_line"):
            lines.append(_clean_text(item.get("human_line")))
            continue
        label = _clean_text(item.get("label") or DIMENSION_LABELS.get(str(key), ""))
        if not label:
            continue
        valid = bool(item.get("valid"))
        score_value = item.get("contribution") if item.get("contribution") is not None else item.get("score")
        weight = item.get("weight")
        if not valid or score_value is None:
            explanation = _public_missing_text(item.get("explanation") or "")
            lines.append(
                f"{label} 未覆盖{f'/{weight}' if weight else ''}："
                f"{explanation or '该维度所需数据本次未取到。'}"
            )
            continue
        if weight:
            lines.append(f"{label} {score_value}/{weight}：{_clean_text(item.get('explanation') or '按当前可用指标计算。')}")
        else:
            lines.append(f"{label} {score_value} 分：{_clean_text(item.get('explanation') or '按当前可用指标计算。')}")
    return lines[:limit]


def _formal_scorecard_lines(scorecard: Any, *, limit: int = 7) -> list[str]:
    if not isinstance(scorecard, dict):
        return []
    dimensions = scorecard.get("dimensions") if isinstance(scorecard.get("dimensions"), dict) else {}
    lines: list[str] = []
    for item in dimensions.values():
        if not isinstance(item, dict):
            continue
        label = _clean_text(item.get("label") or "")
        weight = item.get("weight")
        score = item.get("score")
        status = _clean_text(item.get("status") or "")
        explanation = _public_missing_text(item.get("explanation") or "")
        confidence = CONFIDENCE_LABELS.get(str(item.get("confidence") or ""), "中可信")
        if label and weight is not None:
            if score is None:
                lines.append(f"{label} 未覆盖/{weight}：{status or '未覆盖'}，{confidence}。{explanation}")
                continue
            try:
                score_text = f"{float(score):g}"
            except (TypeError, ValueError):
                score_text = str(score)
            lines.append(f"{label} {score_text}/{weight}：{status}，{confidence}。{explanation}")
    return lines[:limit]


def _name_list(rows: object, fallback: str) -> str:
    if not isinstance(rows, list) or not rows:
        return fallback
    names = [
        str(item.get("name") or "").strip()
        for item in rows
        if isinstance(item, dict) and item.get("name")
    ]
    return "、".join(names) or fallback


def _matrix_structure_lines(comparison: dict[str, Any]) -> list[str]:
    summaries = comparison.get("matrix_summary") if isinstance(comparison.get("matrix_summary"), dict) else {}
    if summaries:
        mapping = (
            ("谁带队", summaries.get("leaders")),
            ("谁补涨", summaries.get("followers")),
            ("谁掉队", summaries.get("laggards")),
            ("假强观察", summaries.get("false_strength")),
        )
        return [f"{label}：{_clean_text(value)}" for label, value in mapping if _clean_text(value)]
    matrix = comparison.get("matrix") if isinstance(comparison.get("matrix"), dict) else {}
    rows = matrix.get("rows") if isinstance(matrix.get("rows"), list) else []
    lines: list[str] = []
    for role, title in (("带队", "谁带队"), ("补涨", "谁补涨"), ("掉队", "谁掉队"), ("假强", "假强观察")):
        names = [
            _clean_text(item.get("name") or "")
            for item in rows
            if isinstance(item, dict) and item.get("role") == role and _clean_text(item.get("name") or "")
        ]
        if names:
            lines.append(f"{title}：{'、'.join(names[:4])}")
    return lines


def _capital_migration_story_lines(story: Any) -> list[str]:
    if not isinstance(story, dict):
        return []
    lines: list[str] = []
    summary = _clean_text(story.get("summary") or "")
    if summary:
        lines.append(summary)
    evidence_lines = [
        _clean_text(value)
        for value in (story.get("evidence_lines") or [])
        if _clean_text(value)
    ]
    lines.extend(evidence_lines[:3])
    watch_points = [
        _clean_text(value)
        for value in (story.get("watch_points") or [])
        if _clean_text(value)
    ]
    if watch_points:
        lines.append(f"接下来盯：{'；'.join(watch_points[:2])}")
    return lines


def _comparison_sections(comparison: dict[str, Any]) -> list[str]:
    summaries = comparison.get("group_summaries") if isinstance(comparison.get("group_summaries"), dict) else {}
    sections = []
    structure_lines = [
        line for line in _matrix_structure_lines(comparison) if _has_meaningful_text(line)
    ]
    if structure_lines:
        sections.append(f"【盘面结构】\n{_line_items(structure_lines, limit=5)}")
    story_lines = _capital_migration_story_lines(comparison.get("capital_migration_story"))
    if story_lines:
        sections.append(f"【资金迁移】\n{_line_items(story_lines, limit=5)}")
    elif comparison.get("capital_migration"):
        sections.append(f"【资金迁移】\n{_clean_text(comparison.get('capital_migration'))}")
    if not structure_lines:
        mapping = (
            ("谁带队", summaries.get("leaders") or _name_list(comparison.get("leaders"), "")),
            ("谁补涨", summaries.get("followers") or _name_list(comparison.get("followers"), "")),
            ("谁掉队", summaries.get("laggards") or _name_list(comparison.get("laggards"), "")),
            ("假强观察", summaries.get("false_strength") or _name_list(comparison.get("false_strength"), "")),
        )
        for title, value in mapping:
            cleaned = _clean_text(value)
            if _has_meaningful_text(cleaned):
                sections.append(f"【{title}】\n{cleaned}")
    return sections


def _usable_comparison(comparison: dict[str, Any]) -> bool:
    if any(_has_meaningful_text(line) for line in _matrix_structure_lines(comparison)):
        return True
    for key in ("leaders", "followers", "laggards", "false_strength"):
        rows = comparison.get(key)
        if isinstance(rows, list) and any(
            isinstance(item, dict) and _has_meaningful_text(item.get("name"))
            for item in rows
        ):
            return True
    return bool(_capital_migration_story_lines(comparison.get("capital_migration_story")))


def _usable_scenarios(scenarios: list[dict[str, Any]]) -> list[dict[str, Any]]:
    usable: list[dict[str, Any]] = []
    for item in scenarios:
        if not isinstance(item, dict):
            continue
        values: list[Any] = [
            item.get("evidence_basis"),
            item.get("role_read"),
            item.get("desk_read"),
            item.get("capital_read"),
        ]
        values.extend(item.get("trigger_conditions") or [])
        values.extend(item.get("failure_signals") or [])
        values.extend(item.get("next_days") or [])
        if any(_has_meaningful_text(value) for value in values):
            usable.append(item)
    return usable


def _scenario_sections(scenarios: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    calibration_note = ""
    for item in scenarios[:3]:
        horizon = _clean_text(item.get("horizon") or "")
        likelihood = _clean_text(item.get("likelihood") or "")
        if item.get("calibration_status") == "calibrated" and item.get("probability"):
            likelihood = _clean_text(item.get("probability"))
        likelihood = likelihood or "待验证"
        if horizon:
            lines.append(f"路径 {item.get('path')}：{item.get('name')}（{likelihood}，{horizon}）")
        else:
            lines.append(f"路径 {item.get('path')}：{item.get('name')}（{likelihood}）")
        role_read = _clean_text(item.get("role_read") or "")
        desk_read = _clean_text(item.get("desk_read") or "")
        capital_read = _clean_text(item.get("capital_read") or "")
        basis = _clean_text(item.get("evidence_basis") or "")
        if role_read:
            lines.append(f"  盘面角色：{role_read}")
        if desk_read:
            lines.append(f"  演化：{desk_read}")
        if capital_read:
            lines.append(f"  资金：{capital_read}")
        if basis:
            lines.append(f"  逻辑：{basis}")
        triggers = item.get("trigger_conditions") or []
        failures = item.get("failure_signals") or []
        if triggers:
            lines.append(f"  触发：{'；'.join(_clean_text(value) for value in triggers[:2])}")
        if failures:
            lines.append(f"  失效：{'；'.join(_clean_text(value) for value in failures[:2])}")
        next_days = [
            _clean_text(value)
            for value in (item.get("next_days") or [])
            if _clean_text(value)
        ]
        if next_days:
            lines.append(f"  接下来盯：{'；'.join(next_days[:3])}")
        if not calibration_note:
            calibration_note = _clean_text(item.get("calibration_note") or "")
    if calibration_note:
        lines.append(f"说明：{calibration_note}")
    return "\n".join(lines) if lines else "暂不做路径推演，等待证据补齐。"


def _stock_conclusion(name: str, sector_name: str, score: dict[str, Any]) -> str:
    label = _score_label(score)
    if score.get("show_score"):
        return f"{name}当前研究强度为 {label}。重点不在单点涨跌，而在{sector_name}、资金和成交能否互相确认。"
    return f"{name}目前证据还不够完整，先按研究观察处理；缺失证据补齐前，不做确定性判断。"


def _market_lines(market: dict[str, Any]) -> list[str]:
    regime = str(market.get("regime") or market.get("risk_regime") or "").strip()
    lines: list[str] = []
    if regime:
        lines.append(f"市场状态：{REGIME_LABELS.get(regime, regime)}")
    up_count = market.get("up_count")
    down_count = market.get("down_count")
    breadth: list[str] = []
    if up_count is not None:
        breadth.append(f"上涨 {up_count} 家")
    if down_count is not None:
        breadth.append(f"下跌 {down_count} 家")
    if breadth:
        lines.append(f"涨跌家数：{'，'.join(breadth)}")
    limit_breadth: list[str] = []
    sample_count = _number(market.get("sample_count"))
    if sample_count is None or sample_count > 0:
        if market.get("limit_up_count") is not None:
            limit_breadth.append(f"涨停 {market.get('limit_up_count')} 家")
        if market.get("limit_down_count") is not None:
            limit_breadth.append(f"跌停 {market.get('limit_down_count')} 家")
    if limit_breadth:
        lines.append(f"极端涨跌：{'，'.join(limit_breadth)}")
    return lines


def _fundamental_lines(fundamentals: dict[str, Any], announcements: list[Any], reports: list[Any]) -> list[str]:
    lines: list[str] = []
    if fundamentals:
        period = fundamentals.get("latest_period") or fundamentals.get("report_period") or "最近一期"
        metrics: list[str] = []
        if fundamentals.get("revenue") is not None:
            metrics.append(f"营业收入 {_fmt_plain_yi(fundamentals.get('revenue'))}")
        if fundamentals.get("net_profit") is not None:
            metrics.append(f"净利润 {_fmt_plain_yi(fundamentals.get('net_profit'))}")
        if fundamentals.get("gross_margin") is not None:
            metrics.append(f"毛利率 {_fmt_pct(fundamentals.get('gross_margin'))}")
        if fundamentals.get("roe") is not None:
            metrics.append(f"净资产收益率 {_fmt_pct(fundamentals.get('roe'))}")
        if fundamentals.get("eps") is not None:
            metrics.append(f"每股收益 {fundamentals.get('eps')}")
        if metrics:
            lines.append(f"{period}：{'，'.join(metrics)}")
    for row in announcements[:2]:
        if isinstance(row, dict) and (row.get("title") or row.get("summary")):
            prefix = f"{row.get('date')} " if row.get("date") else ""
            lines.append(f"公告：{prefix}{row.get('title') or row.get('summary')}")
    for row in reports[:2]:
        if not isinstance(row, dict):
            continue
        org = row.get("organization") or row.get("org") or "研报"
        rating = row.get("rating") or row.get("recommendation") or "观点"
        title = row.get("title") or row.get("summary") or ""
        lines.append(f"研报：{org}：{rating}{'，' + str(title) if title else ''}")
    return lines


def _dragon_tiger_lines(dragon_tiger: Any) -> list[str]:
    records: list[Any]
    if isinstance(dragon_tiger, dict):
        records = dragon_tiger.get("records") if isinstance(dragon_tiger.get("records"), list) else []
    elif isinstance(dragon_tiger, list):
        records = dragon_tiger
    else:
        records = []
    lines: list[str] = []
    for row in records[:3]:
        if not isinstance(row, dict):
            continue
        net = row.get("net_buy_yuan")
        if net is None:
            net = row.get("net_buy")
        if net is not None:
            direction = "净流入" if float(net) >= 0 else "净流出"
            lines.append(f"龙虎榜{direction} {_fmt_plain_yi(abs(float(net)))}")
        elif row.get("reason"):
            lines.append(f"龙虎榜：{row.get('reason')}")
    return lines


def _dragon_tiger_detail_lines(detail: Any) -> list[str]:
    if not isinstance(detail, dict):
        return []
    totals = detail.get("totals") if isinstance(detail.get("totals"), dict) else {}
    if not detail.get("records") and not totals:
        return []
    classification = detail.get("classification") if isinstance(detail.get("classification"), dict) else {}
    lines: list[str] = []
    date = _clean_text(detail.get("latest_date") or "")
    reason = _clean_text(detail.get("reason") or "")
    if date or reason:
        description = "，".join(value for value in (date, reason) if value)
        lines.append(f"上榜：{description}")
    if totals:
        amount_parts: list[str] = []
        for key, label in (("net_yuan", "净额"), ("buy_yuan", "承接额"), ("sell_yuan", "流出额")):
            if totals.get(key) is not None:
                amount_parts.append(f"{label} {_fmt_plain_yi(totals.get(key))}")
        if amount_parts:
            lines.append(f"席位资金：{'，'.join(amount_parts)}")
        if totals.get("institution_net_yuan") is not None:
            lines.append(f"机构席位 {_fmt_plain_yi(totals.get('institution_net_yuan'))}")
    summary = _clean_text(classification.get("summary") or "")
    if summary:
        lines.append(f"解读：{summary}")
    return lines


def _capital_timeline_lines(timeline: Any) -> list[str]:
    if not isinstance(timeline, dict):
        return []
    points = timeline.get("points") if isinstance(timeline.get("points"), list) else []
    if not points:
        return []
    lines: list[str] = []
    continuity = timeline.get("continuity") if isinstance(timeline.get("continuity"), dict) else {}
    explanation = _clean_text(continuity.get("explanation") or "")
    if explanation:
        lines.append(f"节奏：{explanation}")
    for point in points[-5:]:
        if not isinstance(point, dict):
            continue
        date = _clean_text(point.get("date") or "")
        try:
            value = float(point.get("main_net_yuan"))
        except (TypeError, ValueError):
            continue
        direction = "净流入" if value >= 0 else "净流出"
        if date:
            lines.append(f"{date}：{direction} {_fmt_plain_yi(abs(value))}")
    return lines


def _intent_set(evidence: dict[str, Any]) -> set[str]:
    return {
        str(value).strip()
        for value in (evidence.get("requested_intents") or [])
        if str(value).strip()
    }


def _result_texts(result: dict[str, Any] | None, key: str, *, limit: int = 4) -> list[str]:
    if not isinstance(result, dict):
        return []
    value = result.get(key)
    rows = value if isinstance(value, list) else [value]
    texts: list[str] = []
    for row in rows:
        if isinstance(row, dict):
            text = row.get("text") or row.get("body") or row.get("summary")
        else:
            text = row
        cleaned = _clean_text(text or "")
        cleaned = re.sub(r"(?:处于|呈现)状态(?=[，,])", "", cleaned)
        cleaned = re.sub(r"状态为(?=[，,])", "", cleaned)
        if cleaned and cleaned not in texts:
            texts.append(cleaned)
    return texts[:limit]


def _result_summary(result: dict[str, Any] | None) -> str:
    return (_result_texts(result, "summary", limit=1) or [""])[0]


def _reasoning_attribution_lines(
    result: dict[str, Any] | None,
    *,
    limit: int = 9,
) -> list[str]:
    if not isinstance(result, dict):
        return []
    lines = _unique_lines(
        _result_texts(result, "interpretations", limit=5),
        [f"横向对比：{text}" for text in _result_texts(result, "cross_section", limit=3)],
        [f"资金迁移：{text}" for text in _result_texts(result, "capital_migration", limit=3)],
        limit=limit,
    )
    hypotheses = result.get("hypotheses") if isinstance(result.get("hypotheses"), list) else []
    for item in hypotheses:
        if not isinstance(item, dict):
            continue
        text = _clean_text(item.get("text") or "")
        verification = _clean_text(
            item.get("verification_needed")
            or item.get("verification_method")
            or ""
        )
        if not text:
            continue
        line = f"待验证：{text}"
        if verification:
            line += f"；验证方法：{verification}"
        if line not in lines:
            lines.append(line)
        if len(lines) >= limit:
            break
    return lines[:limit]


def _data_boundary_lines(
    result: dict[str, Any] | None,
    *,
    limit: int = 5,
) -> list[str]:
    gaps = [
        _public_missing_text(value)
        for value in _result_texts(result, "data_gaps", limit=limit)
    ]
    caveats = [
        _public_missing_text(value)
        for value in _result_texts(result, "data_caveats", limit=limit)
    ]
    return _unique_lines(
        gaps,
        caveats,
        limit=limit,
    )


def _unique_lines(*groups: list[str], limit: int = 6) -> list[str]:
    lines: list[str] = []
    for group in groups:
        for value in group:
            cleaned = _clean_text(value)
            if cleaned and cleaned not in lines:
                lines.append(cleaned)
    return lines[:limit]


def _append_section(
    blocks: list[str],
    title: str,
    lines: list[str],
    *,
    limit: int = 6,
) -> None:
    cleaned = _unique_lines(lines, limit=limit)
    if cleaned:
        blocks.append(f"【{title}】\n{_line_items(cleaned, limit=limit)}")


def _source_scope_lines(evidence: dict[str, Any], pack: dict[str, Any]) -> list[str]:
    quote = pack.get("quote") if isinstance(pack.get("quote"), dict) else {}
    technical = pack.get("daily_technical") if isinstance(pack.get("daily_technical"), dict) else {}
    fundamentals = pack.get("fundamentals") if isinstance(pack.get("fundamentals"), dict) else {}
    lines: list[str] = []
    quote_time = _clean_text(quote.get("quote_time") or quote.get("as_of") or "")
    if quote_time:
        lines.append(f"盘中行情截至 {quote_time}，当前行情可用。")
    daily_date = _clean_text(
        technical.get("trade_date")
        or technical.get("latest_trade_date")
        or technical.get("as_of")
        or ""
    )
    if daily_date:
        lines.append(f"历史日线截至 {daily_date}。")
    report_period = _clean_text(
        fundamentals.get("latest_period") or fundamentals.get("report_period") or ""
    )
    if report_period:
        lines.append(f"财务数据采用 {report_period} 报告期。")
    if not lines:
        source_dates = evidence.get("source_dates")
        if isinstance(source_dates, dict):
            dates = sorted(
                {
                    _clean_text(value)
                    for value in source_dates.values()
                    if _clean_text(value)
                },
                reverse=True,
            )
            if dates:
                lines.append(f"主要研究数据截至 {dates[0]}。")
    if not lines:
        evidence_dates = sorted(
            {
                _clean_text(item.get("as_of") or "")
                for item in evidence.get("evidence_items") or []
                if isinstance(item, dict) and _clean_text(item.get("as_of") or "")
            },
            reverse=True,
        )
        if evidence_dates:
            lines.append(f"主要研究数据最晚截至 {evidence_dates[0]}，各来源日期需分开阅读。")
    if not lines and _clean_text(evidence.get("latest_trade_date") or ""):
        lines.append(f"主要研究数据截至 {_clean_text(evidence.get('latest_trade_date'))}。")
    return lines


def _quote_lines(quote: dict[str, Any]) -> list[str]:
    parts: list[str] = []
    if quote.get("price") is not None:
        parts.append(f"实时价格 {_fmt_price(quote.get('price'))}")
    if quote.get("change_pct") is not None:
        parts.append(f"涨跌幅 {_fmt_pct(quote.get('change_pct'))}")
    if quote.get("amount") is not None:
        parts.append(f"成交额 {_fmt_plain_yi(quote.get('amount'))}")
    return ["，".join(parts) + "。"] if parts else []


def _sector_context_lines(sector: dict[str, Any]) -> list[str]:
    name = _clean_text(sector.get("name") or "")
    if not name:
        return []
    parts = [name]
    if sector.get("change_pct") is not None:
        parts.append(f"涨跌幅 {_fmt_pct(sector.get('change_pct'))}")
    if sector.get("up_count") is not None:
        parts.append(f"上涨 {sector.get('up_count')} 只")
    if sector.get("down_count") is not None:
        parts.append(f"下跌 {sector.get('down_count')} 只")
    main_net = _number(sector.get("main_net_yuan"))
    if main_net is not None:
        direction = "净流入" if main_net > 0 else "净流出" if main_net < 0 else "持平"
        parts.append(f"所属板块主力{direction} {abs(main_net) / 100000000:.2f} 亿元")
    return ["，".join(parts) + "。"] if len(parts) > 1 else []


def _capital_flow_lines(periods: dict[str, Any]) -> list[str]:
    labels = (("1d", "1 日"), ("3d", "3 日"), ("5d", "5 日"), ("10d", "10 日"))
    lines: list[str] = []
    for key, label in labels:
        value = _number(periods.get(key))
        if value is None:
            continue
        if value > 0:
            direction = "净流入"
        elif value < 0:
            direction = "净流出"
        else:
            direction = "持平"
        lines.append(f"近 {label}主力{direction} {abs(value) / 100000000:.2f} 亿元。")
    return lines


def _margin_flow_lines(margin: dict[str, Any]) -> list[str]:
    latest = _number(margin.get("latest_balance_yuan"))
    if latest is None:
        return []
    as_of = _clean_text(margin.get("as_of") or "")
    line = f"融资余额：{as_of + ' 为 ' if as_of else ''}{latest / 100000000:.2f} 亿元"
    change = _number(margin.get("change_yuan"))
    if change is not None:
        absolute = abs(change)
        if absolute >= 10_000_000:
            change_text = f"{absolute / 100_000_000:.2f} 亿元"
        elif absolute >= 10_000:
            change_text = f"{absolute / 10_000:.2f} 万元"
        else:
            change_text = f"{absolute:.0f} 元"
        if change > 0:
            line += f"，较上一交易日增加 {change_text}"
        elif change < 0:
            line += f"，较上一交易日减少 {change_text}"
        else:
            line += "，较上一交易日持平"
    return [line + "。"]


def _technical_lines(technical: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    averages: list[str] = []
    if technical.get("ma5") is not None:
        averages.append(f"MA5 {float(technical.get('ma5')):.2f}")
    if technical.get("ma20") is not None:
        averages.append(f"MA20 {float(technical.get('ma20')):.2f}")
    if averages:
        lines.append(f"均线：{'，'.join(averages)}。")
    r5 = technical.get("r5") if technical.get("r5") is not None else technical.get("return_5d")
    if r5 is not None:
        lines.append(f"近 5 日表现 {_fmt_pct(r5)}。")
    for key, label in (("rsi", "RSI"), ("macd", "MACD"), ("atr", "ATR")):
        if technical.get(key) is not None:
            lines.append(f"{label}：{technical.get(key)}。")
    return lines


def _fallback_stock_attribution(
    name: str,
    quote: dict[str, Any],
    sector: dict[str, Any],
    capital: dict[str, Any],
    technical: dict[str, Any],
) -> list[str]:
    lines: list[str] = []
    stock_change = _number(quote.get("change_pct"))
    sector_change = _number(sector.get("change_pct"))
    sector_name = _clean_text(sector.get("name") or "")
    if stock_change is not None:
        lines.append(
            f"价格层：{name}当前涨跌幅 {_fmt_pct(stock_change)}；"
            "这只能确认当下强弱，不能单独证明是资金、板块还是事件驱动。"
        )
    if sector_name and sector_change is not None:
        relation = (
            "同向"
            if stock_change is None or stock_change * sector_change >= 0
            else "背离"
        )
        lines.append(
            f"板块层：{sector_name}涨跌幅 {_fmt_pct(sector_change)}，与个股表现{relation}；"
            "同向时板块环境解释力更强，背离时要优先核对个股公告、成交异动和资金结构。"
        )
    one_day = _number(capital.get("1d"))
    if one_day is not None:
        direction = "净流入" if one_day > 0 else "净流出" if one_day < 0 else "持平"
        relation = (
            "与价格同向，形成短线共振"
            if stock_change is not None and stock_change * one_day > 0
            else "与价格背离，说明价格与资金尚未互相确认"
        )
        lines.append(
            f"资金层：近 1 日主力{direction} {abs(one_day) / 100000000:.2f} 亿元，{relation}；"
            "还需用 3 日、5 日连续性排除单日噪声。"
        )
    price = _number(quote.get("price"))
    ma5 = _number(technical.get("ma5"))
    ma20 = _number(technical.get("ma20"))
    if price is not None and (ma5 is not None or ma20 is not None):
        references = []
        if ma5 is not None:
            references.append(f"MA5 {ma5:.2f}")
        if ma20 is not None:
            references.append(f"MA20 {ma20:.2f}")
        position = "均线上方" if all(price >= value for value in (ma5, ma20) if value is not None) else "至少一条关键均线下方"
        lines.append(
            f"技术层：现价 {price:.2f}，参考{'、'.join(references)}，处于{position}；"
            "均线只用于确认趋势位置，不能替代资金和基本面归因。"
        )
    return lines


def _deterministic_stock_judgment_lines(
    name: str,
    quote: dict[str, Any],
    sector: dict[str, Any],
    capital: dict[str, Any],
    technical: dict[str, Any],
) -> list[str]:
    lines: list[str] = []
    stock_change = _number(quote.get("change_pct"))
    sector_change = _number(sector.get("change_pct"))
    sector_name = _clean_text(sector.get("name") or "所属板块")
    if stock_change is not None and sector_change is not None:
        if stock_change < 0 and sector_change < 0:
            lines.append(
                f"个股与{sector_name}当前同步走弱，说明压力不只来自{name}自身；"
                "止跌需要个股价格、板块扩散和成交承接同时改善。"
            )
        elif stock_change > 0 and sector_change > 0:
            lines.append(
                f"个股与{sector_name}当前同步走强，板块环境提供了顺风；"
                "持续性仍取决于资金是否连续、后排是否扩散。"
            )
        else:
            lines.append(
                f"个股与{sector_name}当前表现背离，不能直接用板块涨跌解释个股；"
                "应继续核对公司事件、成交异动和个股资金。"
            )
    sector_flow = _number(sector.get("main_net_yuan"))
    if sector_flow is not None and sector_change is not None:
        if sector_flow > 0 and sector_change < 0:
            lines.append(
                f"{sector_name}主力净流入但板块下跌，板块资金与价格背离；"
                "这可能是承接或低位换手，只有随后价格企稳和上涨家数增加才能确认。"
            )
        elif sector_flow < 0 and sector_change > 0:
            lines.append(
                f"{sector_name}价格上涨但主力净流出，属于价格与资金背离；"
                "若后续资金不回流，当前强度容易衰减。"
            )
    one_day = _number(capital.get("1d"))
    if one_day is not None:
        direction = "净流入" if one_day > 0 else "净流出" if one_day < 0 else "持平"
        lines.append(
            f"个股近 1 日主力资金{direction} {abs(one_day) / 100000000:.2f} 亿元；"
            "单日数据只确认当日方向，需用 3 日和 5 日连续性判断是否形成趋势。"
        )
    price = _number(quote.get("price"))
    ma5 = _number(technical.get("ma5"))
    ma20 = _number(technical.get("ma20"))
    if price is not None and ma5 is not None and ma20 is not None:
        if price < ma5 and price < ma20:
            lines.append(
                f"现价低于 MA5 和 MA20，短中期价格结构均偏弱；"
                "至少要先收复短期均线，再观察能否修复中期趋势。"
            )
        elif price >= ma5 and price >= ma20:
            lines.append(
                "现价位于 MA5 和 MA20 上方，趋势位置相对占优；"
                "若成交缩量或资金转弱，均线上方状态仍可能失效。"
            )
        else:
            lines.append(
                "现价位于 MA5 与 MA20 之间，短中期信号尚未统一；"
                "需要价格突破较高一条均线并获得成交确认。"
            )
    return lines


def _has_catalyst_evidence(pack: dict[str, Any]) -> bool:
    attribution = pack.get("driver_attribution")
    catalyst_pack = pack.get("catalyst_pack")
    conviction = pack.get("catalyst_conviction")
    return bool(
        isinstance(attribution, dict)
        and (attribution.get("drivers") or attribution.get("unverified_labels"))
        or isinstance(catalyst_pack, dict)
        and catalyst_pack.get("items")
        or isinstance(conviction, dict)
        and (
            conviction.get("summary")
            or conviction.get("verified_drivers")
            or conviction.get("watch_only_drivers")
            or conviction.get("missing_drivers")
        )
    )


def _research_state(score: dict[str, Any], positives: list[str], negatives: list[str]) -> str:
    rating = _clean_text(score.get("rating") or "")
    total = _number(score.get("total"))
    if "风险" in rating or (not positives and len(negatives) >= 2):
        return "风险偏高"
    if "值得" in rating or "主线" in rating or (total is not None and total >= 65):
        return "可继续研究"
    return "等待确认"


def _stock_conclusion_from_evidence(
    name: str,
    quote: dict[str, Any],
    sector: dict[str, Any],
    capital: dict[str, Any],
    score: dict[str, Any],
    research_result: dict[str, Any] | None,
) -> str:
    verified = _result_summary(research_result)
    if verified:
        return verified
    facts: list[str] = []
    if quote.get("change_pct") is not None:
        facts.append(f"盘中涨跌幅 {_fmt_pct(quote.get('change_pct'))}")
    sector_name = _clean_text(sector.get("name") or "")
    if sector_name and sector.get("change_pct") is not None:
        facts.append(f"{sector_name}涨跌幅 {_fmt_pct(sector.get('change_pct'))}")
    one_day = _number(capital.get("1d"))
    if one_day is not None:
        direction = "净流入" if one_day > 0 else "净流出" if one_day < 0 else "持平"
        facts.append(f"近 1 日主力资金{direction}")
    state = _research_state(
        score,
        [str(value) for value in score.get("positive_contributors") or []],
        [str(value) for value in score.get("negative_contributors") or []],
    )
    quote_change = _number(quote.get("change_pct"))
    sector_change = _number(sector.get("change_pct"))
    if state == "等待确认":
        if (quote_change is not None and quote_change <= -3) or (
            sector_change is not None and sector_change <= -3
        ):
            state = "承压观察"
        elif (
            quote_change is not None
            and sector_change is not None
            and quote_change >= 3
            and sector_change >= 1
        ):
            state = "偏强观察"
    if facts:
        conclusion = f"{name}当前更接近“{state}”：{'，'.join(facts)}。"
        if (
            quote_change is not None
            and sector_change is not None
            and quote_change < 0
            and sector_change < 0
        ):
            conclusion += (
                "个股与板块同步走弱，当前压力同时来自个股和行业层面；"
                "先看个股能否缩窄跌幅、板块上涨家数能否回升，再判断是否真正止跌。"
            )
        elif quote_change is not None and sector_change is not None and quote_change < sector_change:
            conclusion += "个股表现弱于所属板块，先核对个股自身资金、公告和成交承接。"
        else:
            conclusion += "持续性仍要看资金、成交和板块是否继续互相确认。"
        return conclusion
    return f"{name}当前研究状态为“{state}”；本次未取到足以完成方向判断的行情与核心指标，先列出需要补取的数据。"


def render_comparison_research_pro(
    evidence: dict[str, Any],
    research_result: dict[str, Any] | None = None,
) -> str:
    comparison = (
        evidence.get("research_pro_comparison")
        if isinstance(evidence.get("research_pro_comparison"), dict)
        else {}
    )
    subjects = [
        row
        for row in comparison.get("subjects") or []
        if isinstance(row, dict) and (row.get("code") or row.get("name"))
    ]
    leader_code = str(comparison.get("leader_code") or "")
    leader = next((row for row in subjects if str(row.get("code") or "") == leader_code), None)
    condition = _clean_text(comparison.get("condition_text") or "")
    decisive_count = int(_number(comparison.get("decisive_metric_count")) or 0)
    names = "、".join(_clean_text(row.get("name") or row.get("code") or "研究对象") for row in subjects)
    if leader and decisive_count:
        leader_name = _clean_text(leader.get("name") or leader.get("code") or "领先对象")
        premise = f"在“{condition}”这一前提成立时，" if condition else ""
        conclusion = (
            f"{premise}{leader_name}在当前同日期、同口径的可比指标中相对占优，"
            f"共在 {decisive_count} 项可分胜负的指标中取得更多优势。"
            "这是横向研究结论，不代表之后一定上涨。"
        )
    elif len(subjects) >= 2:
        premise = f"在“{condition}”这一前提成立时，" if condition else ""
        conclusion = (
            f"{premise}{names}目前没有形成唯一领先者；"
            "现有同口径指标更适合逐项比较，不能强行给出确定性胜负。"
        )
    else:
        conclusion = "当前只取得一个或更少的有效研究对象，不能形成可靠横向比较。"

    blocks = [f"🔎 横向比较｜{names or '研究对象'}", f"【结论】\n{conclusion}"]
    dates = sorted({_clean_text(row.get("as_of") or "") for row in subjects if _clean_text(row.get("as_of") or "")})
    market_as_of = _clean_text(comparison.get("market_as_of") or "")
    if dates:
        date_text = dates[0] if len(dates) == 1 else "、".join(dates)
        market_text = f"；本地市场数据可信日截至 {market_as_of}" if market_as_of else ""
        blocks.append(
            f"【数据范围】\n个股横向指标截至 {date_text}{market_text}。这是历史同口径比较，不是盘中实时强弱。"
        )

    evidence_lines: list[str] = []
    for row in subjects:
        identity = _clean_text(row.get("name") or row.get("code") or "研究对象")
        code = _clean_text(row.get("code") or "")
        as_of = _clean_text(row.get("as_of") or "")
        metrics: list[str] = []
        if _number(row.get("price")) is not None:
            metrics.append(f"价格 {_fmt_price(row.get('price'))}")
        if _number(row.get("pct_20d")) is not None:
            metrics.append(f"20日涨跌 {_fmt_pct(row.get('pct_20d'))}")
        if _number(row.get("pct_60d")) is not None:
            metrics.append(f"60日涨跌 {_fmt_pct(row.get('pct_60d'))}")
        if _number(row.get("drawdown_20d")) is not None:
            metrics.append(f"20日回撤 {_fmt_pct(row.get('drawdown_20d'))}")
        if _number(row.get("volatility_20d")) is not None:
            metrics.append(f"20日波动 {_fmt_pct(row.get('volatility_20d'))}")
        if _number(row.get("rps20")) is not None:
            metrics.append(f"RPS20 {_number(row.get('rps20')):.1f}")
        if _number(row.get("rps60")) is not None:
            metrics.append(f"RPS60 {_number(row.get('rps60')):.1f}")
        if _number(row.get("final_score")) is not None:
            metrics.append(f"综合分 {_number(row.get('final_score')):.1f}")
        date_suffix = f"，{as_of}" if as_of else ""
        identity_text = f"{identity}（{code}）" if code and code != identity else identity
        evidence_lines.append(f"{identity_text}{date_suffix}：{'；'.join(metrics) if metrics else '缺少同口径量化指标'}。")
    _append_section(blocks, "对比证据", evidence_lines, limit=max(2, len(subjects)))

    advantage_lines: list[str] = []
    for row in subjects:
        name = _clean_text(row.get("name") or row.get("code") or "研究对象")
        advantages = [_clean_text(value) for value in row.get("advantages") or [] if _clean_text(value)]
        advantage_lines.append(
            f"{name}：{'、'.join(advantages)}相对占优。"
            if advantages
            else f"{name}：现有可比指标中暂未取得独立优势。"
        )
    _append_section(blocks, "优势拆解", advantage_lines, limit=max(2, len(subjects)))

    confirmation_lines: list[str] = []
    failure_lines: list[str] = []
    if condition:
        confirmation_lines.append(f"先确认前提“{condition}”是否真实发生，再复核对象间强弱。")
        failure_lines.append(f"如果前提“{condition}”没有发生，本次条件式结论不适用。")
    if leader:
        leader_name = _clean_text(leader.get("name") or leader.get("code") or "领先对象")
        other_names = "、".join(
            _clean_text(row.get("name") or row.get("code") or "")
            for row in subjects
            if row is not leader
        )
        confirmation_lines.append(
            f"下一数据日继续用同口径比较；若{leader_name}仍在20日趋势、回撤或RPS等现有优势项领先{other_names}，当前相对强势才算延续。"
        )
        failure_lines.append(
            f"若{leader_name}现有优势项被{other_names}反超，或证据日期无法对齐，当前领先结论失效。"
        )
    else:
        confirmation_lines.append("等待至少两项同日期指标指向同一对象，再确认相对领先者。")
        failure_lines.append("若后续数据仍无法同日期、同口径对齐，就继续保留无唯一胜负结论。")
    _append_section(blocks, "确认条件", confirmation_lines, limit=3)
    _append_section(blocks, "失效条件", failure_lines, limit=3)

    limitations = [
        _clean_text(value)
        for value in comparison.get("limitations") or []
        if _clean_text(value)
    ]
    if limitations:
        _append_section(blocks, "数据限制", limitations, limit=4)
    blocks.append(RISK_NOTE)
    return "\n\n".join(blocks)


def render_multi_sector_capital_research(rows: list[dict[str, Any]]) -> str:
    subjects = [row for row in rows if isinstance(row, dict) and _clean_text(row.get("name") or "")]
    names = "、".join(_clean_text(row.get("name") or "") for row in subjects)
    available: list[tuple[dict[str, Any], float]] = []
    missing_names: list[str] = []
    for row in subjects:
        periods = row.get("periods") if isinstance(row.get("periods"), dict) else {}
        one_day = _number(periods.get("1d"))
        if one_day is None:
            missing_names.append(_clean_text(row.get("name") or ""))
        else:
            available.append((row, one_day))
    if not available:
        conclusion = (
            f"{names or '这些板块'}的可核验资金数据均暂不可用，当前不能判断资金往哪里走。"
            "板块涨跌只能说明价格表现，不能替代主力净流入或净流出。"
        )
    elif len(available) == len(subjects):
        strongest_row, strongest_value = max(available, key=lambda item: item[1])
        strongest_name = _clean_text(strongest_row.get("name") or "")
        direction = "净流入" if strongest_value > 0 else "净流出最少" if strongest_value < 0 else "持平"
        conclusion = (
            f"按近 1 日同口径资金比较，{strongest_name}{direction}，相对最强；"
            "但仍要结合 3 日和 5 日窗口确认持续性。"
        )
    else:
        known_names = "、".join(_clean_text(row.get("name") or "") for row, _ in available)
        conclusion = (
            f"目前只有{known_names}取得近 1 日可核验资金数据；"
            f"{('、'.join(missing_names))}仍缺数据，因此不能做完整排名。"
        )
    blocks = [f"📊 多板块资金对比｜{names or '研究对象'}", f"【结论】\n{conclusion}"]
    dates = sorted({_clean_text(row.get("as_of") or "") for row in subjects if _clean_text(row.get("as_of") or "")})
    if dates:
        blocks.append(f"【数据范围】\n本次横向证据截至 {'、'.join(dates)}，仅比较有同口径数据的板块。")
    result_lines: list[str] = []
    for row in subjects:
        name = _clean_text(row.get("name") or "板块")
        periods = row.get("periods") if isinstance(row.get("periods"), dict) else {}
        one_day = _number(periods.get("1d"))
        change = _number(row.get("change_pct"))
        if one_day is None:
            capital_text = "资金数据暂不可用"
        else:
            direction = "净流入" if one_day > 0 else "净流出" if one_day < 0 else "持平"
            capital_text = f"近 1 日主力{direction} {_fmt_plain_yi(abs(one_day))}"
        change_text = f"；板块涨跌 {_fmt_pct(change)}" if change is not None else ""
        result_lines.append(f"{name}：{capital_text}{change_text}。")
    _append_section(blocks, "横向结果", result_lines, limit=max(2, len(subjects)))
    limitations: list[str] = []
    if missing_names:
        limitations.append(f"{'、'.join(missing_names)}缺少同口径板块资金数据，未参与资金强弱排序。")
    if len(dates) > 1:
        limitations.append("板块证据日期不完全一致，不能按同一时点硬比较。")
    if limitations:
        _append_section(blocks, "数据限制", limitations, limit=3)
    _append_section(
        blocks,
        "后续观察",
        [
            "补齐各板块 1 日、3 日和 5 日资金后再比较持续性",
            "观察资金方向是否与板块涨跌和前排强度同向",
        ],
        limit=2,
    )
    blocks.append(RISK_NOTE)
    return "\n\n".join(blocks)


def render_stock_research_pro(
    evidence: dict[str, Any],
    research_result: dict[str, Any] | None = None,
) -> str:
    pack = evidence.get("research_pro_pack") if isinstance(evidence.get("research_pro_pack"), dict) else {}
    score = (
        evidence.get("research_pro_score_v2")
        if isinstance(evidence.get("research_pro_score_v2"), dict)
        else evidence.get("research_pro_score")
        if isinstance(evidence.get("research_pro_score"), dict)
        else {}
    )
    target = pack.get("target") if isinstance(pack.get("target"), dict) else {}
    quote = pack.get("quote") if isinstance(pack.get("quote"), dict) else {}
    sector = (pack.get("sector_context") or {}).get("primary") if isinstance(pack.get("sector_context"), dict) else {}
    sector = sector if isinstance(sector, dict) else {}
    capital_pack = pack.get("capital_flow") if isinstance(pack.get("capital_flow"), dict) else {}
    capital = capital_pack.get("periods") if isinstance(capital_pack.get("periods"), dict) else {}
    capital = capital if isinstance(capital, dict) else {}
    margin = capital_pack.get("margin") if isinstance(capital_pack.get("margin"), dict) else {}
    capital_timeline = pack.get("capital_timeline") if isinstance(pack.get("capital_timeline"), dict) else {}
    technical = pack.get("daily_technical") if isinstance(pack.get("daily_technical"), dict) else {}
    market = pack.get("market_context") if isinstance(pack.get("market_context"), dict) else {}
    fundamentals = pack.get("fundamentals") if isinstance(pack.get("fundamentals"), dict) else {}
    announcements = pack.get("announcements") if isinstance(pack.get("announcements"), list) else []
    reports = pack.get("reports") if isinstance(pack.get("reports"), list) else []
    dragon_tiger = pack.get("dragon_tiger")
    dragon_tiger_detail = pack.get("dragon_tiger_detail")
    scorecard = evidence.get("research_pro_scorecard") if isinstance(evidence.get("research_pro_scorecard"), dict) else {}
    name = str(target.get("name") or target.get("code") or "研究对象")
    code = str(target.get("code") or "")
    sector_name = _clean_text(sector.get("name") or "")
    positives = _unique_lines([str(item) for item in score.get("positive_contributors") or []])
    score_negatives, score_gaps = _score_counter_and_gap_lines(score)
    negatives = _unique_lines(score_negatives)
    follow = _unique_lines(
        _result_texts(research_result, "watch_points"),
        [str(item) for item in score.get("follow_up_signals") or []],
    )
    failure_signals = _result_texts(research_result, "failure_signals")
    interpretations = _result_texts(research_result, "interpretations")
    confirmed_facts = _result_texts(research_result, "confirmed_facts", limit=6)
    trigger_conditions = _result_texts(research_result, "trigger_conditions", limit=5)
    reasoning_attribution = _reasoning_attribution_lines(research_result)
    data_boundaries = _unique_lines(
        _data_boundary_lines(research_result),
        score_gaps,
        limit=6,
    )
    intents = _intent_set(evidence)
    full = not intents or bool(intents & {"deep_analysis", "screening", "overview"})
    overview = "overview" in intents
    blocks = [
        f"🔎 个股研究｜{name}{f'（{code}）' if code else ''}",
        (
            "【结论】\n"
            + _stock_conclusion_from_evidence(
                name, quote, sector, capital, score, research_result
            )
        ),
    ]
    scope_lines = _source_scope_lines(evidence, pack)
    if scope_lines:
        _append_section(blocks, "数据范围", scope_lines, limit=3)
    _append_section(blocks, "已确认事实", confirmed_facts, limit=6)
    if full or overview or intents & {"quote", "trend", "capital_flow", "technical", "risk", "buyability"}:
        _append_section(blocks, "盘面", _quote_lines(quote), limit=2)
    if full or overview or intents & {"market_outlook"}:
        _append_section(blocks, "市场环境", _market_lines(market), limit=3)
    if full or overview or intents & {"sector_outlook", "comparison", "catalyst"}:
        _append_section(blocks, "产业与题材", _sector_context_lines(sector), limit=3)
    if full or overview or intents & {"capital_flow", "risk", "buyability"}:
        capital_lines = _capital_flow_lines(capital)
        capital_lines.extend(_margin_flow_lines(margin))
        capital_lines.extend(_dragon_tiger_lines(dragon_tiger))
        _append_section(blocks, "资金流向", capital_lines, limit=6)
        _append_section(blocks, "资金时间线", _capital_timeline_lines(capital_timeline), limit=6)
        _append_section(blocks, "龙虎榜", _dragon_tiger_detail_lines(dragon_tiger_detail), limit=5)
    if full or overview or intents & {"fundamentals", "valuation", "announcement", "news"}:
        _append_section(
            blocks,
            "基本面与事件",
            _fundamental_lines(fundamentals, announcements, reports),
            limit=6,
        )
    if full or intents & {"catalyst", "news", "announcement"}:
        if _has_catalyst_evidence(pack):
            _append_section(
                blocks,
                "催化强度",
                _catalyst_conviction_lines(pack.get("catalyst_conviction")),
                limit=5,
            )
            _append_section(
                blocks,
                "催化归因",
                _catalyst_pack_lines(pack.get("catalyst_pack")),
                limit=6,
            )
        else:
            blocks.append(f"【催化归因】\n{NO_CATALYST_LINE}")
    deterministic_attribution = (
        _driver_attribution_lines(pack.get("driver_attribution"))
        if _has_catalyst_evidence(pack)
        else []
    )
    if deterministic_attribution == [NO_CATALYST_LINE]:
        deterministic_attribution = []
    _append_section(
        blocks,
        "归因拆解",
        _unique_lines(
            deterministic_attribution,
            reasoning_attribution,
            _fallback_stock_attribution(name, quote, sector, capital, technical)
            if not deterministic_attribution and not reasoning_attribution
            else [],
            limit=10,
        ),
        limit=10,
    )
    if full or overview or intents & {"technical", "trend"}:
        _append_section(blocks, "技术面", _technical_lines(technical), limit=5)
    if full:
        formal_scorecard_lines = _formal_scorecard_lines(scorecard)
        if formal_scorecard_lines:
            _append_section(blocks, "完整评分表", formal_scorecard_lines, limit=7)
        else:
            _append_section(blocks, "多维评分", _dimension_lines(score), limit=7)
        _append_section(blocks, "正面证据", positives, limit=5)
        _append_section(blocks, "反面证据", negatives, limit=5)
    comparison = (
        evidence.get("research_pro_comparison")
        if isinstance(evidence.get("research_pro_comparison"), dict)
        else {}
    )
    scenarios = (
        evidence.get("research_pro_scenarios")
        if isinstance(evidence.get("research_pro_scenarios"), list)
        else []
    )
    if comparison and _usable_comparison(comparison) and (full or "comparison" in intents):
        blocks.extend(_comparison_sections(comparison))
    scenarios = _usable_scenarios(scenarios)
    if scenarios and full:
        blocks.append(f"【路径推演】\n{_scenario_sections(scenarios)}")
        scenario_triggers = _unique_lines(
            *[
                [str(value) for value in item.get("trigger_conditions") or []]
                for item in scenarios
                if isinstance(item, dict)
            ],
            limit=5,
        )
        scenario_failures = _unique_lines(
            *[
                [str(value) for value in item.get("failure_signals") or []]
                for item in scenarios
                if isinstance(item, dict)
            ],
            limit=5,
        )
        _append_section(blocks, "确认信号", scenario_triggers, limit=5)
        trigger_conditions = _unique_lines(
            trigger_conditions,
            scenario_triggers,
            limit=5,
        )
        failure_signals = _unique_lines(failure_signals, scenario_failures, limit=5)
    used_follow_lines: set[str] = set()
    if "buyability" in intents:
        state = _research_state(score, positives, negatives)
        blocks.append(
            f"【研究状态】\n当前更接近“{state}”。这是研究分层，不是个性化交易指令。"
        )
        support = positives or _unique_lines(_quote_lines(quote), _capital_flow_lines(capital), limit=4)
        opposition = (
            negatives
            or failure_signals
            or data_boundaries
            or ["本次未记录到反向量价或资金变化；这不等于没有风险，仍需按失效条件继续监控。"]
        )
        confirmations = trigger_conditions or follow or ["等待量价、资金与板块表现形成同向确认。"]
        used_follow_lines.update(_clean_text(value) for value in confirmations if _clean_text(value))
        failures = failure_signals or ["若资金转弱且价格结构同步破坏，当前研究逻辑失效。"]
        _append_section(blocks, "支持证据", support, limit=4)
        _append_section(blocks, "反对证据", opposition, limit=4)
        _append_section(blocks, "确认条件", confirmations, limit=4)
        _append_section(blocks, "失效条件", failures, limit=4)
    judgment_lines = _unique_lines(
        interpretations,
        _deterministic_stock_judgment_lines(
            name,
            quote,
            sector,
            capital,
            technical,
        ),
        limit=4,
    )
    if not judgment_lines:
        one_day = _number(capital.get("1d"))
        if one_day is not None:
            direction = "回流" if one_day > 0 else "撤出" if one_day < 0 else "持平"
            judgment_lines.append(
                f"短期资金呈{direction}，但单日资金不能独立确认趋势，仍要结合价格、成交和板块扩散。"
            )
            stock_change = _number(quote.get("change_pct"))
            sector_change = _number(sector.get("change_pct"))
            if stock_change is not None and sector_change is not None:
                relation = "同向" if stock_change * sector_change >= 0 else "背离"
                judgment_lines.append(
                    f"个股与{sector_name or '所属板块'}当前表现{relation}；"
                    f"{'这提高了板块驱动解释力' if relation == '同向' else '这要求继续核对个股独立事件或资金异动'}。"
                )
            judgment_lines.append(
                "下一步不是只看涨跌，而是检查 3 日、5 日资金是否延续、成交是否配合，以及关键均线是否守住。"
            )
        elif sector_name:
            judgment_lines.append(
                f"当前判断重点是{name}能否跟随{sector_name}形成量价共振，而不是只看单日涨跌。"
            )
        else:
            judgment_lines.append("现有证据只够做条件式观察，暂不做确定性方向判断。")
    _append_section(blocks, "我的判断", judgment_lines, limit=4)
    if trigger_conditions and "buyability" not in intents:
        _append_section(blocks, "确认条件", trigger_conditions, limit=5)
    if not follow:
        follow = _unique_lines(
            ([f"观察{sector_name}是否继续扩散"] if sector_name else []),
            (["观察短期资金方向能否延续"] if capital else []),
            (["观察成交额是否维持"] if quote.get("amount") is not None else []),
            limit=4,
        )
    if used_follow_lines:
        follow = [value for value in follow if _clean_text(value) not in used_follow_lines]
    _append_section(blocks, "后续观察", follow, limit=5)
    if failure_signals and "buyability" not in intents:
        _append_section(blocks, "失效条件", failure_signals, limit=4)
    _append_section(blocks, "数据边界", data_boundaries, limit=5)
    blocks.append(RISK_NOTE)
    return "\n\n".join(blocks)


def render_sector_research_pro(
    evidence: dict[str, Any],
    research_result: dict[str, Any] | None = None,
) -> str:
    pack = evidence.get("research_pro_pack") if isinstance(evidence.get("research_pro_pack"), dict) else {}
    score = evidence.get("research_pro_score") if isinstance(evidence.get("research_pro_score"), dict) else {}
    sector = pack.get("sector") if isinstance(pack.get("sector"), dict) else {}
    market = pack.get("market") if isinstance(pack.get("market"), dict) else {}
    leaders = pack.get("leaders") if isinstance(pack.get("leaders"), list) else []
    capital = (pack.get("capital_flow") or {}).get("periods") if isinstance(pack.get("capital_flow"), dict) else {}
    capital = capital if isinstance(capital, dict) else {}
    catalysts = pack.get("catalysts") if isinstance(pack.get("catalysts"), list) else []
    driver_attribution = pack.get("driver_attribution")
    intents = _intent_set(evidence)
    capital_focus = "capital_flow" in intents
    name = str(sector.get("name") or "板块")
    leader_lines: list[str] = []
    for row in leaders[:5]:
        if not isinstance(row, dict):
            continue
        leader_name = str(row.get("name") or "前排")
        code = str(row.get("code") or "").strip()
        identity = f"{leader_name}({code})" if code else leader_name
        leader_change = _number(row.get("change_pct"))
        details: list[str] = []
        if leader_change is not None:
            if leader_change > 0:
                details.append(f"上涨 {leader_change:.2f}%")
            elif leader_change < 0:
                details.append(f"下跌 {abs(leader_change):.2f}%")
            else:
                details.append("涨跌幅 0.00%")
        if row.get("amount") is not None:
            details.append(f"成交额 {_fmt_plain_yi(row.get('amount'))}")
        leader_lines.append(f"{identity}{'，' + '，'.join(details) if details else ''}")
    catalyst_lines = [
        str(item.get("title") or item.get("summary") or "")
        for item in catalysts
        if isinstance(item, dict) and (item.get("title") or item.get("summary"))
    ]
    positives = [str(item) for item in score.get("positive_contributors") or []]
    negatives, score_gaps = _score_counter_and_gap_lines(score)
    follow = [str(item) for item in score.get("follow_up_signals") or []]
    dimension_lines = _dimension_lines(score, limit=5)
    confirmed_facts = _result_texts(research_result, "confirmed_facts", limit=6)
    reasoning_attribution = _reasoning_attribution_lines(research_result)
    trigger_conditions = _result_texts(research_result, "trigger_conditions", limit=5)
    failure_signals = _result_texts(research_result, "failure_signals", limit=5)
    data_boundaries = _unique_lines(
        _data_boundary_lines(research_result),
        score_gaps,
        limit=6,
    )
    market_change = _number(market.get("change_pct"))
    capital_lines = _capital_flow_lines(capital)
    one_day_flow = _number(capital.get("1d"))
    if capital_focus and not capital_lines:
        conclusion = (
            f"{name}资金方向目前无法确认：本次资金数据暂不可用。"
            + (
                f"当前只能确认板块涨跌幅 {_fmt_pct(market_change)}，不能用价格涨跌替代资金净流入或净流出。"
                if market_change is not None
                else "当前也缺少足够盘面数据，先不判断资金去向。"
            )
        )
        judgment = "先补齐同一日期的 1 日、3 日和 5 日板块资金，再判断是持续流入、短线回流还是撤退。"
    elif capital_focus and one_day_flow is not None:
        direction = "净流入" if one_day_flow > 0 else "净流出" if one_day_flow < 0 else "持平"
        conclusion = (
            f"{name}近 1 日主力资金{direction} {_fmt_plain_yi(abs(one_day_flow))}。"
            + (f"同期板块涨跌幅 {_fmt_pct(market_change)}；" if market_change is not None else "")
            + "资金与价格是否同向，要结合 3 日、5 日窗口继续确认。"
        )
        judgment = "单日资金只说明当前方向；若 3 日和 5 日窗口同向，持续性才更可信。"
    elif market_change is not None and market_change < 0:
        conclusion = (
            f"{name}当前下跌 {abs(market_change):.2f}%，短线处于承压状态，研究强度 {_score_label(score)}。"
            "判断重点不是一句“能否止跌”，而是先区分普跌还是局部回撤，再检查前排是否率先企稳、"
            "上涨家数是否恢复、资金是否由流出转为回流；三者不能互相确认时，单只个股反抽不等于板块修复。"
        )
        judgment = (
            "当前不是进攻结构，先按退潮或分歧看待。真正的修复要同时看到前排止跌、"
            "后排不再扩大下跌、资金重新回流；只有单只个股反抽，还不能说明板块已经转强。"
        )
    else:
        conclusion = (
            f"{name}当前涨幅 {_fmt_pct(market.get('change_pct'))}，研究强度 {_score_label(score)}。"
            "接下来要验证上涨是否有队形：前排能否维持强度、后排是否跟随扩散、资金是否从少数个股扩展到板块；"
            "只有价格、资金和扩散同向，持续性判断才会提高。"
        )
        judgment = (
            "现在不是简单问“涨没涨”，而是看这条线有没有队形。前排继续放量、后排跟上、"
            "资金还在进，才像一条能延续的线；如果只有一两只票冲，更多是短线资金试探。"
        )
    verified_summary = _result_summary(research_result)
    if verified_summary and not capital_focus:
        conclusion = verified_summary
    if "leader_identification" in intents and leader_lines:
        conclusion += f" 当前前排：{leader_lines[0]}。"
    blocks = [f"📡 主题研究｜{name}", f"【结论】\n{conclusion}"]
    scope_lines = _source_scope_lines(evidence, {"quote": market})
    _append_section(blocks, "数据范围", scope_lines, limit=2)
    _append_section(blocks, "已确认事实", confirmed_facts, limit=6)
    market_lines: list[str] = []
    if market.get("change_pct") is not None:
        market_lines.append(f"板块涨跌幅 {_fmt_pct(market.get('change_pct'))}。")
    breadth: list[str] = []
    if market.get("up_count") is not None:
        breadth.append(f"上涨 {market.get('up_count')} 只")
    if market.get("down_count") is not None:
        breadth.append(f"下跌 {market.get('down_count')} 只")
    if breadth:
        market_lines.append(f"扩散情况：{'，'.join(breadth)}。")
    _append_section(blocks, "盘面表现", market_lines, limit=3)
    if capital_lines:
        _append_section(blocks, "资金流向", capital_lines, limit=4)
    elif capital_focus:
        blocks.append("【资金流向】\n资金数据暂不可用，不能把板块涨跌幅当成资金方向。")
    if capital_focus:
        interpretation_lines = _result_texts(research_result, "interpretations") or [judgment]
        _append_section(blocks, "我的判断", interpretation_lines, limit=3)
        _append_section(blocks, "确认条件", trigger_conditions, limit=5)
        capital_follow = (
            ["核对 1 日、3 日和 5 日资金是否同向", "观察资金恢复后能否与板块涨跌和前排强度互相确认"]
            if not capital_lines
            else ["观察 3 日和 5 日资金方向是否与近 1 日一致", "观察资金与板块涨跌、前排强度是否同向"]
        )
        _append_section(blocks, "后续观察", capital_follow, limit=3)
        _append_section(blocks, "数据边界", data_boundaries, limit=5)
        blocks.append(RISK_NOTE)
        return "\n\n".join(blocks)
    _append_section(blocks, "前排个股", leader_lines, limit=5)
    if catalyst_lines:
        _append_section(blocks, "催化与归因", catalyst_lines, limit=3)
    else:
        blocks.append(f"【催化与归因】\n{NO_CATALYST_LINE}")
    attribution_lines = _driver_attribution_lines(driver_attribution)
    if attribution_lines == [NO_CATALYST_LINE]:
        attribution_lines = []
    _append_section(
        blocks,
        "归因拆解",
        _unique_lines(attribution_lines, reasoning_attribution, limit=10),
        limit=10,
    )
    _append_section(blocks, "多维评分", dimension_lines, limit=5)
    _append_section(blocks, "正面证据", positives, limit=4)
    _append_section(blocks, "反面证据", negatives, limit=4)
    if "buyability" in intents:
        state = _research_state(score, positives, negatives)
        blocks.append(
            f"【研究状态】\n当前更接近“{state}”。这是板块研究分层，不是个性化交易指令。"
        )
        deterministic_support: list[str] = []
        if market_change is not None and market_change > 0:
            deterministic_support.append(f"板块上涨 {market_change:.2f}%")
        if one_day_flow is not None and one_day_flow > 0:
            deterministic_support.append(
                f"近 1 日主力净流入 {_fmt_plain_yi(one_day_flow)}"
            )
        for row in leaders[:3]:
            if not isinstance(row, dict):
                continue
            leader_change = _number(row.get("change_pct"))
            if leader_change is not None and leader_change > 0:
                deterministic_support.append(
                    f"{row.get('name') or '前排'}上涨 {leader_change:.2f}%"
                )
        support = _unique_lines(positives, deterministic_support, limit=4)
        deterministic_opposition: list[str] = []
        if market_change is not None and market_change < 0:
            deterministic_opposition.append(f"板块下跌 {abs(market_change):.2f}%")
        if one_day_flow is not None and one_day_flow < 0:
            deterministic_opposition.append(
                f"近 1 日主力净流出 {_fmt_plain_yi(abs(one_day_flow))}"
            )
        up_count = _number(market.get("up_count"))
        down_count = _number(market.get("down_count"))
        if up_count is not None and down_count is not None and down_count > up_count:
            deterministic_opposition.append(
                f"扩散偏弱：上涨 {int(up_count)} 只、下跌 {int(down_count)} 只"
            )
        opposition = _unique_lines(
            negatives,
            deterministic_opposition,
            failure_signals,
            limit=4,
        )
        if not support:
            blockers = deterministic_opposition or opposition
            detail = "、".join(blockers[:3]) if blockers else "价格、资金和扩散尚未同向转强"
            support = [
                f"当前未形成支持信号：{detail}；需要前排企稳、资金转为流入且上涨家数恢复。"
            ]
        if not opposition:
            opposition = (
                data_boundaries
                or ["当前未记录到反向资金或扩散变化；仍需按失效条件继续监控。"]
            )
        confirmations = (
            trigger_conditions
            or follow
            or ["等待前排、资金和板块扩散形成同向确认。"]
        )
        failures = failure_signals or [
            "若前排继续走弱、资金延续流出且下跌家数维持高位，当前修复逻辑失效。"
        ]
        _append_section(blocks, "支持证据", support, limit=4)
        _append_section(blocks, "反对证据", opposition, limit=4)
        _append_section(blocks, "确认条件", confirmations, limit=4)
        _append_section(blocks, "失效条件", failures, limit=4)
    interpretation_lines = _result_texts(research_result, "interpretations") or [judgment]
    _append_section(blocks, "我的判断", interpretation_lines, limit=4)
    if "buyability" not in intents:
        _append_section(blocks, "确认条件", trigger_conditions, limit=5)
    follow = _unique_lines(
        _result_texts(research_result, "watch_points"),
        follow,
        limit=5,
    )
    _append_section(blocks, "后续观察", follow, limit=5)
    if "buyability" not in intents:
        _append_section(blocks, "失效条件", failure_signals, limit=4)
    _append_section(blocks, "数据边界", data_boundaries, limit=5)
    blocks.append(RISK_NOTE)
    return "\n\n".join(blocks)


def build_research_pro_llm_payload(evidence: dict[str, Any], answer_type: str) -> dict[str, Any]:
    return {
        "answer_type": answer_type,
        "question": _clean_text(evidence.get("query_text") or evidence.get("original_text") or ""),
        "requested_intents": sorted(_intent_set(evidence)),
        "style": (
            "盘中交易员 + 研究员风格，像给老板发简报：先给结论，再拆证据，最后讲接下来盯什么。"
            "语气直接、克制、接地气，可适当使用 emoji；不喊单，不承诺收益，不补造催化。"
        ),
        "research_pro_pack": evidence.get("research_pro_pack") or {},
        "research_pro_score": evidence.get("research_pro_score") or {},
        "research_pro_score_v2": evidence.get("research_pro_score_v2") or {},
        "research_pro_scorecard": evidence.get("research_pro_scorecard") or {},
        "research_pro_comparison": evidence.get("research_pro_comparison") or {},
        "research_pro_scenarios": evidence.get("research_pro_scenarios") or [],
        "driver_attribution": (
            (evidence.get("research_pro_pack") or {}).get("driver_attribution")
            if isinstance(evidence.get("research_pro_pack"), dict)
            else {}
        ),
        "allowed_output_keys": [
            "title",
            "conclusion",
            "sections",
            "positive_evidence",
            "counter_evidence",
            "follow_up_signals",
            "failure_signals",
            "missing_evidence",
            "risk_note",
            "numeric_claims",
        ],
        "hard_rules": [
            "不得修改证据包中的数字",
            "不得编造催化、公告、资金或研报",
            "不得输出买入、卖出、荐股、带单、保证收益等措辞",
            "不得输出后台字段名、token、secret、缓存路径或源码字段",
        ],
    }


def _path_get(value: dict[str, Any], dotted: str) -> Any:
    current: Any = value
    for part in dotted.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def verify_numeric_claims(result: dict[str, Any], evidence: dict[str, Any]) -> bool:
    pack = evidence.get("research_pro_pack") if isinstance(evidence.get("research_pro_pack"), dict) else {}
    claims = result.get("numeric_claims") or []
    if not isinstance(claims, list):
        return False
    for claim in claims:
        if not isinstance(claim, dict):
            return False
        path = str(claim.get("path") or "")
        expected = _path_get(pack, path)
        claimed = claim.get("value")
        try:
            if expected is None or abs(float(expected) - float(claimed)) > 1e-6:
                return False
        except (TypeError, ValueError):
            return False
    return True


_NUMBER_PATTERN = re.compile(r"(?<![A-Za-z])[-+]?\d+(?:\.\d+)?")


def _numeric_values(value: Any) -> set[float]:
    values: set[float] = set()
    for token in _NUMBER_PATTERN.findall(json.dumps(value, ensure_ascii=False, sort_keys=True)):
        try:
            values.add(float(token))
        except ValueError:
            continue
    return values


def _visible_llm_text(result: dict[str, Any]) -> str:
    visible: list[str] = []
    for key in ("title", "conclusion", "risk_note"):
        value = result.get(key)
        if isinstance(value, str):
            visible.append(value)
    for key in (
        "sections",
        "positive_evidence",
        "counter_evidence",
        "follow_up_signals",
        "failure_signals",
        "missing_evidence",
    ):
        value = result.get(key)
        if not isinstance(value, list):
            continue
        for item in value:
            if isinstance(item, dict):
                visible.extend(str(item.get(field) or "") for field in ("title", "body", "text"))
            elif isinstance(item, str):
                visible.append(item)
    return "\n".join(visible)


def verify_llm_body_numbers(result: dict[str, Any], evidence: dict[str, Any], answer_type: str) -> bool:
    allowed = _numeric_values(build_research_pro_llm_payload(evidence, answer_type))
    for token in _NUMBER_PATTERN.findall(_visible_llm_text(result)):
        try:
            number = float(token)
        except ValueError:
            continue
        if not any(abs(number - value) <= max(0.01, abs(value) * 0.0005) for value in allowed):
            return False
    return True


def render_research_pro_with_llm(evidence: dict[str, Any], llm_provider: Any, answer_type: str) -> str:
    payload = build_research_pro_llm_payload(evidence, answer_type=answer_type)
    try:
        response = llm_provider.summarize(payload)
        text = str((response or {}).get("text") or "").strip()
        parsed = json.loads(text) if text else {}
    except (AttributeError, TypeError, ValueError, json.JSONDecodeError):
        parsed = {}
    if (
        not isinstance(parsed, dict)
        or not verify_numeric_claims(parsed, evidence)
        or not verify_llm_body_numbers(parsed, evidence, answer_type)
    ):
        if answer_type.startswith("sector"):
            return render_sector_research_pro(evidence)
        return render_stock_research_pro(evidence)
    verified_result = {
        "summary": parsed.get("conclusion"),
        "interpretations": parsed.get("sections") or [],
        "positive_evidence": parsed.get("positive_evidence") or [],
        "counter_evidence": parsed.get("counter_evidence") or [],
        "watch_points": parsed.get("follow_up_signals") or [],
        "failure_signals": parsed.get("failure_signals") or [],
        "data_gaps": parsed.get("missing_evidence") or [],
    }
    if answer_type.startswith("sector"):
        return render_sector_research_pro(evidence, research_result=verified_result)
    return render_stock_research_pro(evidence, research_result=verified_result)
