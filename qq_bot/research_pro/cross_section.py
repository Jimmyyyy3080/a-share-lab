"""Cross-section comparison helpers for Research Pro."""

from __future__ import annotations

from typing import Any

from qq_bot.research_pro.capital_migration import build_capital_migration_story
from qq_bot.research_pro.cross_section_matrix import build_cross_section_matrix


def _num(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _value(value: Any, default: float = 0.0) -> float:
    parsed = _num(value)
    return default if parsed is None else parsed


def _score(row: dict[str, Any]) -> float:
    return (
        _value(row.get("change_pct")) * 3
        + max(_value(row.get("main_flow_1d_yi")), 0) * 2
        + _value(row.get("breadth")) * 0.08
        + _value(row.get("leader_count")) * 1.5
    )


def _label(row: dict[str, Any]) -> str:
    change = _value(row.get("change_pct"))
    flow = _value(row.get("main_flow_1d_yi"))
    breadth = _value(row.get("breadth"))
    leaders = _value(row.get("leader_count"))
    if change > 3 and flow <= 0 and breadth < 25:
        return "假强"
    if change <= 0 or flow < 0:
        return "掉队"
    if change >= 3 and flow > 5 and breadth >= 40 and leaders >= 2:
        return "带队"
    return "补涨"


def _reason(row: dict[str, Any], label: str) -> str:
    name = row.get("name") or "该方向"
    change = _value(row.get("change_pct"))
    flow = _value(row.get("main_flow_1d_yi"))
    breadth = _value(row.get("breadth"))
    leaders = _value(row.get("leader_count"))
    if label == "带队":
        return f"{name}涨幅 {change:.2f}%，资金净流入约 {flow:.2f} 亿，扩散 {int(breadth)}，前排 {int(leaders)} 个，队形最完整。"
    if label == "补涨":
        return f"{name}有跟随强度，涨幅 {change:.2f}%，资金约 {flow:.2f} 亿，扩散 {int(breadth)}，但带队力度弱于第一梯队。"
    if label == "假强":
        return f"{name}涨幅 {change:.2f}% 但资金约 {flow:.2f} 亿、扩散 {int(breadth)}，更像价格先冲，资金确认不足。"
    return f"{name}涨幅 {change:.2f}%，资金约 {flow:.2f} 亿，扩散 {int(breadth)}，暂时掉出主线节奏。"


def _summary(rows: list[dict[str, Any]], label: str, fallback: str) -> str:
    if not rows:
        return fallback
    names = "、".join(str(item.get("name") or "") for item in rows[:3] if item.get("name"))
    return f"{label}：{names}。{rows[0].get('reason') or ''}".strip()


def _capital_migration(ranked: list[dict[str, Any]]) -> str:
    if not ranked:
        return "本次没有可横向比较的板块资金记录，先不判断资金迁移方向。"
    positive = [item for item in ranked if _num(item.get("main_flow_1d_yi")) is not None and _value(item.get("main_flow_1d_yi")) > 0]
    negative = [item for item in ranked if _num(item.get("main_flow_1d_yi")) is not None and _value(item.get("main_flow_1d_yi")) < 0]
    if positive:
        strongest = max(positive, key=lambda item: _value(item.get("main_flow_1d_yi")))
        line = f"资金最集中在{strongest.get('name')}，1 日净流入约 {_value(strongest.get('main_flow_1d_yi')):.2f} 亿"
        followers = [item for item in positive if item is not strongest][:2]
        if followers:
            line += "；" + "、".join(str(item.get("name")) for item in followers) + "偏跟随"
        if negative:
            weakest = min(negative, key=lambda item: _value(item.get("main_flow_1d_yi")))
            line += f"；{weakest.get('name')}资金流出，暂时掉队"
        return line + "。"
    weakest = min(ranked, key=lambda item: _value(item.get("main_flow_1d_yi")))
    return f"暂未看到明确资金集中方向，{weakest.get('name')}资金压力最大，先按快速轮动处理。"


def _observation_dates(rows: list[dict[str, Any]]) -> set[str]:
    dates: set[str] = set()
    for row in rows:
        value = row.get("trade_date") or row.get("as_of") or row.get("quote_time")
        text = str(value or "").strip()
        if text:
            dates.add(text[:10])
    return dates


def _empty_comparison(
    rows: list[dict[str, Any]],
    *,
    status: str,
    reason: str,
) -> dict[str, Any]:
    matrix = build_cross_section_matrix(rows)
    empty_groups = {
        "leaders": "带队：样本不足，不生成带队结论。",
        "followers": "补涨：样本不足，不生成补涨结论。",
        "laggards": "掉队：样本不足，不生成掉队结论。",
        "false_strength": "假强：样本不足，不生成假强结论。",
        "watch_only": f"观察：{reason}",
    }
    return {
        "status": status,
        "reason": reason,
        "sample_size": len(matrix.get("rows") or []),
        "ranking": [],
        "leaders": [],
        "followers": [],
        "laggards": [],
        "false_strength": [],
        "capital_migration": reason,
        "capital_migration_story": {
            "migration_type": "insufficient_evidence",
            "summary": reason,
            "confidence": "low",
        },
        "matrix": matrix,
        "matrix_summary": empty_groups,
        "group_summaries": empty_groups,
    }


def compare_research_targets(rows: list[dict[str, Any]]) -> dict[str, Any]:
    valid_rows = [row for row in rows if isinstance(row, dict) and str(row.get("name") or "").strip()]
    if len(valid_rows) < 2:
        return _empty_comparison(
            valid_rows,
            status="insufficient_evidence",
            reason="横向样本不足，本次只保留单体观察，不生成梯队或资金迁移结论。",
        )
    dates = _observation_dates(valid_rows)
    if len(dates) > 1:
        return _empty_comparison(
            valid_rows,
            status="incomparable_evidence",
            reason="横向样本时间口径不一致，本次不生成梯队或资金迁移结论。",
        )
    matrix = build_cross_section_matrix(valid_rows)
    ranked = []
    for row in matrix.get("rows") or []:
        item = dict(row)
        item["score"] = item.get("ranking_score") if item.get("ranking_score") is not None else round(_score(item), 2)
        item["label"] = item.get("role") or _label(item)
        item["reason"] = item.get("reason") or _reason(item, item["label"])
        ranked.append(item)
    ranked.sort(key=lambda item: item["score"], reverse=True)
    leaders = [item for item in ranked if item["label"] == "带队"]
    followers = [item for item in ranked if item["label"] == "补涨"]
    laggards = [item for item in ranked if item["label"] == "掉队"]
    false_strength = [item for item in ranked if item["label"] == "假强"]
    matrix_summary = matrix.get("summary") if isinstance(matrix.get("summary"), dict) else {}
    migration_story = build_capital_migration_story(matrix)
    return {
        "status": "ok",
        "reason": "横向样本满足同口径比较要求。",
        "sample_size": len(ranked),
        "as_of": next(iter(dates), ""),
        "ranking": ranked,
        "leaders": leaders,
        "followers": followers,
        "laggards": laggards,
        "false_strength": false_strength,
        "capital_migration": migration_story.get("summary") or _capital_migration(ranked),
        "capital_migration_story": migration_story,
        "matrix": matrix,
        "matrix_summary": matrix_summary,
        "group_summaries": {
            "leaders": matrix_summary.get("leaders") or _summary(leaders, "带队", "带队：暂未形成明确主攻方向。"),
            "followers": matrix_summary.get("followers") or _summary(followers, "补涨", "补涨：暂未形成明确补涨方向。"),
            "laggards": matrix_summary.get("laggards") or _summary(laggards, "掉队", "掉队：暂未发现明显掉队方向。"),
            "false_strength": matrix_summary.get("false_strength") or _summary(false_strength, "假强", "假强：暂未发现明显假强方向。"),
            "watch_only": matrix_summary.get("watch_only") or "观察：暂无证据完整的观察方向。",
        },
    }
