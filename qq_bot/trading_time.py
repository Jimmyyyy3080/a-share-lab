"""A-share trading session and realtime quote freshness helpers."""

from __future__ import annotations

from datetime import datetime, time
from typing import Any

from qq_bot.trading_calendar import TradingCalendarService, get_trading_calendar


MORNING_START = time(9, 30)
MORNING_END = time(11, 30)
AFTERNOON_START = time(13, 0)
AFTERNOON_END = time(15, 0)


def is_a_share_trading_time(
    now: datetime | None = None,
    *,
    calendar_service: TradingCalendarService | Any | None = None,
) -> bool:
    current = now or datetime.now()
    calendar = calendar_service or get_trading_calendar()
    return calendar.session_state(current) == "open"


def parse_quote_time(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(text)
        return parsed.replace(tzinfo=None)
    except ValueError:
        return None


def is_quote_stale(
    latest_quote_time: Any,
    *,
    now: datetime | None = None,
    max_delay_seconds: int = 180,
) -> bool:
    latest = parse_quote_time(latest_quote_time)
    if latest is None:
        return True
    current = now or datetime.now()
    if not is_a_share_trading_time(current):
        return False
    if latest.date() != current.date():
        return True
    return (current - latest).total_seconds() > max(0, int(max_delay_seconds))
