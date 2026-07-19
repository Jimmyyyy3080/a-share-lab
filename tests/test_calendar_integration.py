from __future__ import annotations

from datetime import date, datetime
import unittest


class FakeCalendar:
    def __init__(self, sessions: set[date], latest: date | None = None, available: bool = True):
        self.sessions = sessions
        self.latest = latest
        self.available = available

    def is_session(self, value: date) -> bool:
        return self.available and value in self.sessions

    def latest_completed_session(self, now: datetime) -> date | None:
        return self.latest if self.available else None

    def session_state(self, now: datetime) -> str:
        if not self.available:
            return "calendar_unavailable"
        return "open" if now.date() in self.sessions and 9 <= now.hour < 15 else "closed"

    def health(self) -> dict:
        return {"available": self.available, "source": "fake"}


class CalendarIntegrationTest(unittest.TestCase):
    def test_market_sync_skips_weekday_holiday_and_allows_explicit_audited_date(self) -> None:
        from qq_bot.market_sync import resolve_target_date

        holiday = datetime(2026, 10, 1, 16, 0)
        calendar = FakeCalendar(set())

        self.assertEqual(resolve_target_date(holiday, calendar_service=calendar), "")
        self.assertEqual(resolve_target_date(holiday, explicit="2026-09-30", calendar_service=calendar), "2026-09-30")

    def test_expected_trade_date_uses_latest_completed_exchange_session(self) -> None:
        from qq_bot.data_trust import expected_trade_date

        calendar = FakeCalendar(set(), latest=date(2026, 9, 30))

        self.assertEqual(expected_trade_date(datetime(2026, 10, 1, 16, 0), calendar_service=calendar), "2026-09-30")

    def test_realtime_and_market_watcher_share_calendar_state(self) -> None:
        from qq_bot.market_watcher import is_trading_time
        from qq_bot.trading_time import is_a_share_trading_time

        current = datetime(2026, 10, 1, 10, 0)
        holiday_calendar = FakeCalendar(set())
        open_calendar = FakeCalendar({current.date()})

        self.assertFalse(is_a_share_trading_time(current, calendar_service=holiday_calendar))
        self.assertFalse(is_trading_time(current, calendar_service=holiday_calendar))
        self.assertTrue(is_a_share_trading_time(current, calendar_service=open_calendar))
        self.assertTrue(is_trading_time(current, calendar_service=open_calendar))

    def test_calendar_unavailable_blocks_automatic_target(self) -> None:
        from qq_bot.market_sync import resolve_target_date

        unavailable = FakeCalendar(set(), available=False)

        self.assertEqual(resolve_target_date(datetime(2026, 6, 26, 16, 0), calendar_service=unavailable), "")


if __name__ == "__main__":
    unittest.main()
