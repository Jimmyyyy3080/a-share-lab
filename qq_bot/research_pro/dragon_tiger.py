"""Dragon Tiger List detail helpers for Research Pro."""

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


def _amount(row: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = _number(row.get(key))
        if value is not None:
            if key.endswith("_wan"):
                return value * 10_000
            if key.endswith("_yi"):
                return value * 100_000_000
            return value
    return None


def _clean_seats(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    seats: list[dict[str, Any]] = []
    for item in value[:10]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("seat") or "").strip()
        category = str(item.get("category") or item.get("type") or "").strip()
        if name or category:
            seats.append({"name": name, "category": category})
    return seats


def _sum_known(rows: list[dict[str, Any]], key: str) -> float | None:
    values = [_number(row.get(key)) for row in rows]
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def normalize_dragon_tiger(records: list[dict[str, Any]]) -> dict[str, Any]:
    normalized: list[dict[str, Any]] = []
    flags: list[str] = []
    for row in records:
        if not isinstance(row, dict):
            flags.append("invalid_row")
            continue
        date = _date(row.get("date") or row.get("trade_date") or row.get("as_of"))
        net = _amount(row, "net_yuan", "net_buy_yuan", "net_buy", "net_buy_wan", "net_buy_yi")
        buy = _amount(row, "buy_yuan", "buy_amount_yuan", "buy", "buy_wan", "buy_yi")
        sell = _amount(row, "sell_yuan", "sell_amount_yuan", "sell", "sell_wan", "sell_yi")
        institution = _amount(
            row,
            "institution_net_yuan",
            "institutional_net_buy_yuan",
            "org_net_yuan",
            "institution_net_wan",
        )
        row_flags: list[str] = []
        if not date:
            row_flags.append("missing_date")
        if net is None and (buy is None or sell is None):
            row_flags.append("missing_amount")
        if not row.get("seats"):
            row_flags.append("missing_seat_detail")
        if not date and net is None and buy is None and sell is None:
            flags.extend(row_flags)
            continue
        if net is None and buy is not None and sell is not None:
            net = buy - sell
        normalized.append(
            {
                "date": date,
                "reason": row.get("reason"),
                "net_yuan": net,
                "buy_yuan": buy,
                "sell_yuan": sell,
                "institution_net_yuan": institution,
                "turnover_pct": row.get("turnover_pct"),
                "seats": _clean_seats(row.get("seats")),
                "quality_flags": row_flags,
            }
        )
        flags.extend(row_flags)

    totals = {
        "net_yuan": _sum_known(normalized, "net_yuan"),
        "buy_yuan": _sum_known(normalized, "buy_yuan"),
        "sell_yuan": _sum_known(normalized, "sell_yuan"),
        "institution_net_yuan": _sum_known(normalized, "institution_net_yuan"),
    }
    latest = normalized[-1] if normalized else {}
    return {
        "records": normalized,
        "latest_date": latest.get("date") or "",
        "reason": latest.get("reason") or "",
        "totals": totals if normalized else {},
        "quality_flags": sorted(set(flags or (["no_dragon_tiger_rows"] if not normalized else []))),
    }


def classify_dragon_tiger(detail: dict[str, Any]) -> dict[str, Any]:
    records = detail.get("records") if isinstance(detail.get("records"), list) else []
    totals = detail.get("totals") if isinstance(detail.get("totals"), dict) else {}
    if not records or not totals:
        return {
            "interpretation_label": "insufficient_detail",
            "summary": "本次未取到可用于席位解读的龙虎榜明细，暂不解读席位结构。",
            "positive": [],
            "negative": ["本次未取到龙虎榜席位明细"],
            "confidence": "low",
        }
    net = _number(totals.get("net_yuan"))
    buy = _number(totals.get("buy_yuan"))
    sell = _number(totals.get("sell_yuan"))
    institution = _number(totals.get("institution_net_yuan"))

    if net is not None and institution is not None and net >= 100_000_000 and institution > 0:
        return {
            "interpretation_label": "institutional_support",
            "summary": "龙虎榜净额为正，且机构席位偏承接。",
            "positive": ["机构席位净参与为正", "龙虎榜净额为正"],
            "negative": [],
            "confidence": "high",
        }
    if (net is not None and net <= -100_000_000) or (
        buy is not None and sell is not None and sell > 0 and sell >= buy * 1.2
    ):
        return {
            "interpretation_label": "distribution_pressure",
            "summary": "龙虎榜净额为负，席位抛压更明显。",
            "positive": [],
            "negative": ["龙虎榜净额为负", "席位抛压偏强"],
            "confidence": "high",
        }
    if buy is not None and sell is not None and buy >= 300_000_000 and sell >= 300_000_000:
        return {
            "interpretation_label": "mixed_participation",
            "summary": "龙虎榜两边都有大额参与，资金分歧较强。",
            "positive": ["承接额不低"],
            "negative": ["兑现压力也不低"],
            "confidence": "medium",
        }
    return {
        "interpretation_label": "insufficient_detail",
        "summary": "龙虎榜金额可用，但席位结构还不够清晰。",
        "positive": [],
        "negative": ["席位明细不足"],
        "confidence": "low",
    }
