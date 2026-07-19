"""Read-only realtime-source validation for operations and QQ commands."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from qq_bot.realtime_adapters import RealtimeAdapter, create_realtime_adapter
from qq_bot.trading_time import is_a_share_trading_time


BAD_STATUSES = {"failed", "disabled"}
DEGRADED_STATUSES = {"degraded", "empty", "stale", "unknown"}


def _first_latest_quote_time(payload: dict[str, Any]) -> str:
    quotes = payload.get("quotes")
    if isinstance(quotes, dict):
        for item in quotes.values():
            if isinstance(item, dict) and item.get("latest_quote_time"):
                return str(item.get("latest_quote_time"))
    sectors = payload.get("sectors")
    if isinstance(sectors, list):
        for item in sectors:
            if isinstance(item, dict) and item.get("latest_quote_time"):
                return str(item.get("latest_quote_time"))
    return ""


def _has_stale(payload: dict[str, Any], item_key: str) -> bool:
    values = payload.get(item_key)
    if isinstance(values, dict):
        return any(bool(item.get("stale")) for item in values.values() if isinstance(item, dict))
    if isinstance(values, list):
        return any(bool(item.get("stale")) for item in values if isinstance(item, dict))
    return False


def validate_realtime_source(
    *,
    codes: list[str] | None = None,
    adapter: RealtimeAdapter | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    realtime = adapter or create_realtime_adapter()
    current = now or datetime.now()
    codes = codes or ["300390"]
    try:
        quote_payload = realtime.quote(codes)
    except Exception as exc:
        quote_payload = {"status": "failed", "source": "unknown", "reason": str(exc), "quotes": {}}
    try:
        sector_payload = realtime.sectors()
    except Exception as exc:
        sector_payload = {"status": "failed", "source": quote_payload.get("source") or "unknown", "reason": str(exc), "sectors": []}

    quote_status = str(quote_payload.get("status") or "unknown")
    sector_status = str(sector_payload.get("status") or "unknown")
    source = str(quote_payload.get("source") or sector_payload.get("source") or "unknown")
    quote_stale = _has_stale(quote_payload, "quotes") or quote_status == "stale"
    sector_stale = _has_stale(sector_payload, "sectors") or sector_status == "stale"
    reasons = [
        str(item.get("reason") or "")
        for item in [quote_payload, sector_payload]
        if str(item.get("reason") or "").strip()
    ]
    if quote_status in BAD_STATUSES or sector_status in BAD_STATUSES:
        status = "failed"
    elif quote_status in DEGRADED_STATUSES or sector_status in DEGRADED_STATUSES or quote_stale or sector_stale:
        status = "degraded"
    else:
        status = "healthy"
    return {
        "status": status,
        "source": source,
        "trading_time": is_a_share_trading_time(current),
        "quote_status": quote_status,
        "sector_status": sector_status,
        "quote_stale": quote_stale,
        "sector_stale": sector_stale,
        "latest_quote_time": _first_latest_quote_time(quote_payload) or _first_latest_quote_time(sector_payload),
        "reason": "；".join(reasons),
        "sample_codes": codes,
    }
