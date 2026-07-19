"""Capital timeline helpers for Research Pro evidence packs."""

from __future__ import annotations

from datetime import datetime
from typing import Any


def _date(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    candidate = text[:10]
    try:
        datetime.strptime(candidate, "%Y-%m-%d")
    except ValueError:
        return ""
    return candidate


def _number(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _net_yuan(row: dict[str, Any]) -> float | None:
    yuan_keys = (
        "main_net_yuan",
        "main_net_inflow",
        "net_main_inflow",
        "main_net_1d_yuan",
        "net_buy_yuan",
    )
    for key in yuan_keys:
        value = _number(row.get(key))
        if value is not None:
            return value
    yi_keys = (
        "main_net_yi",
        "main_net_inflow_yi",
        "main_flow_1d_yi",
        "net_main_inflow_yi",
    )
    for key in yi_keys:
        value = _number(row.get(key))
        if value is not None:
            return value * 100_000_000
    wan_keys = (
        "main_net_wan",
        "main_net_inflow_wan",
        "net_main_inflow_wan",
    )
    for key in wan_keys:
        value = _number(row.get(key))
        if value is not None:
            return value * 10_000
    return None


def _direction(value: float | None) -> str:
    if value is None:
        return "unknown"
    if value > 0:
        return "inflow"
    if value < 0:
        return "outflow"
    return "flat"


def _confidence(point_count: int, flags: list[str]) -> str:
    if point_count >= 5 and not flags:
        return "high"
    if point_count >= 2:
        return "medium"
    return "low"


def build_capital_timeline(records: list[dict[str, Any]]) -> dict[str, Any]:
    by_date: dict[str, dict[str, Any]] = {}
    flags: list[str] = []
    for row in records:
        if not isinstance(row, dict):
            flags.append("invalid_row")
            continue
        date = (
            _date(row.get("date"))
            or _date(row.get("trade_date"))
            or _date(row.get("stat_date"))
            or _date(row.get("as_of"))
        )
        value = _net_yuan(row)
        if not date:
            flags.append("missing_date")
            continue
        if value is None:
            flags.append("missing_main_net_yuan")
            continue
        point_flags: list[str] = []
        if not row.get("source"):
            point_flags.append("missing_source")
        by_date[date] = {
            "date": date,
            "target": row.get("target") or row.get("code") or row.get("name"),
            "target_type": row.get("target_type") or row.get("type"),
            "main_net_yuan": value,
            "direction": _direction(value),
            "source": row.get("source"),
            "as_of": row.get("as_of") or row.get("quote_time") or row.get("update_time"),
            "quality_flags": point_flags,
        }

    points = [by_date[date] for date in sorted(by_date)]
    if not points:
        return {
            "points": [],
            "latest": {},
            "window_totals": {},
            "quality_flags": sorted(set(flags or ["no_capital_timeline_rows"])),
            "confidence": "low",
        }

    window_totals: dict[str, float] = {}
    for window in (1, 3, 5, 10):
        recent = points[-window:]
        if recent:
            window_totals[f"{window}d"] = sum(float(point["main_net_yuan"]) for point in recent)
    continuity = classify_capital_timeline(points)
    all_flags = sorted(set(flags))
    return {
        "points": points,
        "latest": points[-1],
        "window_totals": window_totals,
        "quality_flags": all_flags,
        "confidence": _confidence(len(points), all_flags),
        "continuity": continuity,
    }


def classify_capital_timeline(points: list[dict[str, Any]]) -> dict[str, Any]:
    normalized = [
        {"date": _date(point.get("date")), "main_net_yuan": _number(point.get("main_net_yuan"))}
        for point in points
        if isinstance(point, dict)
    ]
    normalized = [
        point
        for point in sorted(normalized, key=lambda item: item["date"])
        if point["date"] and point["main_net_yuan"] is not None
    ]
    total_days = len(normalized)
    if total_days < 2:
        return {
            "label": "insufficient",
            "explanation": "至少需要 2 个交易日资金证据，才能判断资金连续性。",
            "confidence": "low",
        }

    values = [float(point["main_net_yuan"]) for point in normalized]
    inflow_days = sum(1 for value in values if value > 0)
    outflow_days = sum(1 for value in values if value < 0)
    last = values[-1]
    previous = values[:-1]
    previous_positive = sum(value for value in previous if value > 0)

    if last < 0 and previous_positive > 0 and abs(last) >= previous_positive:
        label = "cliff_outflow"
        explanation = f"最后一日出现断崖流出，前面净流入合计被单日流出明显覆盖。"
    elif last > 0 and values[-2] < 0:
        label = "rebound"
        explanation = f"最后一日转为净流入，资金从流出转回流入，属于反弹确认信号。"
    elif last > 0 and inflow_days >= max(2, int(total_days * 0.75 + 0.999)):
        label = "continuous_inflow"
        explanation = f"{total_days} 天里 {inflow_days} 天净流入，资金连续性较好。"
    elif outflow_days >= max(2, int(total_days * 0.75 + 0.999)):
        label = "continuous_outflow"
        explanation = f"{total_days} 天里 {outflow_days} 天净流出，资金承接偏弱。"
    else:
        label = "mixed"
        explanation = f"{total_days} 天里 {inflow_days} 天净流入、{outflow_days} 天净流出，资金节奏仍偏反复。"

    return {
        "label": label,
        "explanation": explanation,
        "inflow_days": inflow_days,
        "outflow_days": outflow_days,
        "sample_days": total_days,
        "confidence": _confidence(total_days, []),
    }
