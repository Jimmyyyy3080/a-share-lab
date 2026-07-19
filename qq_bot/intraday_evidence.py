"""Normalized confirmed-daily plus temporary-intraday evidence contracts."""

from __future__ import annotations

from typing import Any, Iterable


def _number(value: Any) -> float | None:
    try:
        if value in (None, "", "--"):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _mean(values: list[float], window: int) -> float | None:
    if len(values) < window:
        return None
    return round(sum(values[-window:]) / window, 4)


def _return_pct(values: list[float], window: int) -> float | None:
    if len(values) < 2:
        return None
    size = min(max(2, int(window)), len(values))
    base = values[-size]
    return round((values[-1] / base - 1.0) * 100.0, 4) if base else None


def build_daily_basis(
    rows: Iterable[dict[str, Any]],
    *,
    trusted_trade_date: str,
    source: str,
) -> dict[str, Any]:
    """Build confirmed historical metrics without treating intraday prices as closes."""

    normalized: dict[str, dict[str, Any]] = {}
    for raw in rows:
        trade_date = str(raw.get("date") or "")[:10]
        close = _number(raw.get("close"))
        if not trade_date or close is None or close <= 0:
            continue
        if trusted_trade_date and trade_date > trusted_trade_date:
            continue
        normalized[trade_date] = dict(raw)
    ordered = [normalized[key] for key in sorted(normalized)]
    closes = [_number(row.get("close")) for row in ordered]
    valid_closes = [value for value in closes if value is not None]
    if not ordered or not valid_closes:
        return {
            "status": "missing",
            "confirmed": False,
            "temporary": False,
            "as_of": trusted_trade_date,
            "source": source,
            "reason": "可信历史日线暂不可用。",
        }

    latest = ordered[-1]
    close = valid_closes[-1]
    ma5 = _mean(valid_closes, 5)
    ma10 = _mean(valid_closes, 10)
    ma20 = _mean(valid_closes, 20)
    ma60 = _mean(valid_closes, 60)
    anchor = ma20 if ma20 is not None else ma5
    if anchor is None:
        trend = "历史样本较短"
    elif close >= anchor * 1.01:
        trend = "短线偏强"
    elif close <= anchor * 0.99:
        trend = "短线偏弱"
    else:
        trend = "短线震荡"
    recent = valid_closes[-20:]
    peak = max(recent) if recent else close
    drawdown = round((close / peak - 1.0) * 100.0, 4) if peak else None
    amount = _number(latest.get("amount"))

    return {
        "status": "ok",
        "confirmed": True,
        "temporary": False,
        "as_of": str(latest.get("date") or trusted_trade_date)[:10],
        "trade_date": str(latest.get("date") or trusted_trade_date)[:10],
        "source": source,
        "row_count": len(ordered),
        "close": round(close, 4),
        "open": _number(latest.get("open")),
        "high": _number(latest.get("high")),
        "low": _number(latest.get("low")),
        "amount_yi": round(amount / 100_000_000, 4) if amount is not None else None,
        "ma5": ma5,
        "ma10": ma10,
        "ma20": ma20,
        "ma60": ma60,
        "return_1d_pct": _return_pct(valid_closes, 2),
        "return_5d_pct": _return_pct(valid_closes, 5),
        "return_20d_pct": _return_pct(valid_closes, 20),
        "drawdown_20d_pct": drawdown,
        "trend": trend,
        "confidence": "high" if len(ordered) >= 20 else "medium" if len(ordered) >= 5 else "low",
    }


def build_intraday_overlay(data: dict[str, Any] | None, *, target: str = "") -> dict[str, Any]:
    """Normalize a realtime quote as temporary evidence, never as a confirmed close."""

    payload = data if isinstance(data, dict) else {}
    quotes = payload.get("quotes") or {}
    quote = quotes.get(target) if isinstance(quotes, dict) and target else None
    if not isinstance(quote, dict) and isinstance(quotes, dict):
        quote = next(iter(quotes.values()), {})
    if not isinstance(quote, dict) or _number(quote.get("price")) is None:
        return {
            "status": "missing",
            "temporary": True,
            "confirmed_close": False,
            "market_session": str(payload.get("market_session") or ""),
            "reason": str(payload.get("reason") or "盘中实时行情暂不可用。"),
        }

    amount = _number(quote.get("amount"))
    amount_yi = _number(quote.get("amount_yi"))
    if amount_yi is None and amount is not None:
        amount_yi = round(amount / 100_000_000, 4)
    quote_time = str(quote.get("latest_quote_time") or payload.get("latest_quote_time") or "")
    stale = bool(quote.get("stale") or payload.get("stale"))
    return {
        "status": "stale" if stale else "ok",
        "temporary": True,
        "confirmed_close": False,
        "as_of": quote_time,
        "trade_date": quote_time[:10],
        "source": str(quote.get("source") or payload.get("source") or ""),
        "market_session": str(payload.get("market_session") or quote.get("market_session") or ""),
        "stale": stale,
        "price": _number(quote.get("price")),
        "change_pct": _number(quote.get("change_pct")),
        "open": _number(quote.get("open")),
        "high": _number(quote.get("high")),
        "low": _number(quote.get("low")),
        "amount_yi": amount_yi,
        "turnover_pct": _number(quote.get("turnover_pct")),
        "movement_1m_pct": _number(quote.get("movement_1m_pct") or quote.get("change_1m_pct")),
        "movement_5m_pct": _number(quote.get("movement_5m_pct") or quote.get("change_5m_pct")),
        "confidence": "medium" if stale else "high",
    }
