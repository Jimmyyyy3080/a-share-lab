"""Canonical XSHG trading-calendar service with local operational overrides."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import json
import os
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo


SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
SESSION_COMPLETE_TIME = time(15, 20)


def _as_date(value: date | datetime | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def _local_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(SHANGHAI_TZ).replace(tzinfo=None)


def _override_dates(raw: Any) -> dict[str, str]:
    if isinstance(raw, dict):
        return {str(key)[:10]: str(reason or "manual override") for key, reason in raw.items()}
    if isinstance(raw, list):
        return {str(item)[:10]: "manual override" for item in raw}
    return {}


class TradingCalendarService:
    """Fail-closed exchange calendar used by every automatic market workflow."""

    def __init__(
        self,
        *,
        overrides_path: str | Path | None = None,
        provider_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.overrides_path = Path(overrides_path) if overrides_path else None
        self.closed_sessions: dict[str, str] = {}
        self.open_sessions: dict[str, str] = {}
        self._error = ""
        self._provider: Any | None = None
        self._load_overrides()
        try:
            if provider_factory is not None:
                self._provider = provider_factory()
            else:
                import exchange_calendars as xcals  # type: ignore

                self._provider = xcals.get_calendar("XSHG")
        except Exception as exc:  # noqa: BLE001 - fail-closed boundary.
            self._error = f"{type(exc).__name__}: {exc}"

    def _load_overrides(self) -> None:
        if not self.overrides_path or not self.overrides_path.exists():
            return
        try:
            payload = json.loads(self.overrides_path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("override root must be an object")
            self.closed_sessions = _override_dates(payload.get("closed_sessions"))
            self.open_sessions = _override_dates(payload.get("open_sessions"))
        except Exception as exc:  # noqa: BLE001
            self._error = f"override error: {type(exc).__name__}: {exc}"

    def health(self) -> dict[str, Any]:
        available = self._provider is not None and not self._error
        return {
            "available": available,
            "source": "exchange_calendars/XSHG",
            "reason": self._error,
            "override_path": str(self.overrides_path or ""),
            "override_count": len(self.closed_sessions) + len(self.open_sessions),
        }

    def is_session(self, value: date | datetime | str) -> bool:
        day = _as_date(value).isoformat()
        if day in self.closed_sessions:
            return False
        if day in self.open_sessions:
            return True
        if not self.health()["available"]:
            return False
        try:
            return bool(self._provider.is_session(day))
        except Exception:
            return False

    def previous_session(self, value: date | datetime | str, *, include_current: bool = False) -> date | None:
        current = _as_date(value)
        if not include_current or not self.is_session(current):
            current -= timedelta(days=1)
        for _ in range(370):
            if self.is_session(current):
                return current
            current -= timedelta(days=1)
        return None

    def latest_completed_session(self, now: datetime) -> date | None:
        current = _local_datetime(now)
        if not self.health()["available"]:
            return None
        if self.is_session(current.date()) and current.time() >= SESSION_COMPLETE_TIME:
            return current.date()
        return self.previous_session(current.date(), include_current=False)

    def resolve_automatic_target(self, now: datetime) -> str:
        current = _local_datetime(now)
        if not self.health()["available"] or not self.is_session(current.date()):
            return ""
        return current.date().isoformat()

    def session_state(self, now: datetime) -> str:
        current = _local_datetime(now)
        if not self.health()["available"]:
            return "calendar_unavailable"
        if not self.is_session(current.date()):
            return "non_trading_day"
        value = current.time()
        if value < time(9, 30):
            return "pre_open"
        if time(9, 30) <= value <= time(11, 30) or time(13, 0) <= value <= time(15, 0):
            return "open"
        if time(11, 30) < value < time(13, 0):
            return "lunch_break"
        return "closed"


_DEFAULT_CALENDAR: TradingCalendarService | None = None
_DEFAULT_KEY = ""


def get_trading_calendar() -> TradingCalendarService:
    global _DEFAULT_CALENDAR, _DEFAULT_KEY
    path = os.environ.get("TRADING_CALENDAR_OVERRIDES_PATH", "").strip()
    if _DEFAULT_CALENDAR is None or path != _DEFAULT_KEY:
        _DEFAULT_CALENDAR = TradingCalendarService(overrides_path=path or None)
        _DEFAULT_KEY = path
    return _DEFAULT_CALENDAR
