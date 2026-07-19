from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
import tempfile
import unittest


class TradingCalendarServiceTest(unittest.TestCase):
    def test_xshg_sessions_cover_holidays_weekends_and_adjusted_workdays(self) -> None:
        from qq_bot.trading_calendar import TradingCalendarService

        calendar = TradingCalendarService()

        self.assertTrue(calendar.is_session(date(2026, 6, 26)))
        self.assertFalse(calendar.is_session(date(2026, 6, 27)))
        self.assertFalse(calendar.is_session(date(2026, 2, 17)))
        self.assertFalse(calendar.is_session(date(2026, 10, 1)))
        self.assertFalse(calendar.is_session(date(2026, 9, 27)))
        self.assertTrue(calendar.is_session(date(2026, 10, 9)))
        self.assertTrue(calendar.health()["available"])
        self.assertEqual(calendar.health()["source"], "exchange_calendars/XSHG")

    def test_override_can_close_or_open_a_session(self) -> None:
        from qq_bot.trading_calendar import TradingCalendarService

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "overrides.json"
            path.write_text(
                json.dumps(
                    {
                        "closed_sessions": {"2026-06-26": "temporary closure"},
                        "open_sessions": {"2026-06-27": "approved exceptional session"},
                    }
                ),
                encoding="utf-8",
            )
            calendar = TradingCalendarService(overrides_path=path)

            self.assertFalse(calendar.is_session(date(2026, 6, 26)))
            self.assertTrue(calendar.is_session(date(2026, 6, 27)))
            self.assertEqual(calendar.health()["override_count"], 2)

    def test_latest_completed_session_and_session_state(self) -> None:
        from qq_bot.trading_calendar import TradingCalendarService

        calendar = TradingCalendarService()

        self.assertEqual(calendar.latest_completed_session(datetime(2026, 6, 26, 14, 0)), date(2026, 6, 25))
        self.assertEqual(calendar.latest_completed_session(datetime(2026, 6, 26, 15, 20)), date(2026, 6, 26))
        self.assertEqual(calendar.latest_completed_session(datetime(2026, 6, 27, 10, 0)), date(2026, 6, 26))
        self.assertEqual(calendar.session_state(datetime(2026, 6, 26, 9, 0)), "pre_open")
        self.assertEqual(calendar.session_state(datetime(2026, 6, 26, 10, 0)), "open")
        self.assertEqual(calendar.session_state(datetime(2026, 6, 26, 12, 0)), "lunch_break")
        self.assertEqual(calendar.session_state(datetime(2026, 6, 26, 14, 0)), "open")
        self.assertEqual(calendar.session_state(datetime(2026, 6, 26, 15, 1)), "closed")
        self.assertEqual(calendar.session_state(datetime(2026, 6, 27, 10, 0)), "non_trading_day")

    def test_unavailable_provider_fails_closed(self) -> None:
        from qq_bot.trading_calendar import TradingCalendarService

        def unavailable() -> object:
            raise RuntimeError("calendar unavailable")

        calendar = TradingCalendarService(provider_factory=unavailable)

        self.assertFalse(calendar.health()["available"])
        self.assertFalse(calendar.is_session(date(2026, 6, 26)))
        self.assertIsNone(calendar.latest_completed_session(datetime(2026, 6, 26, 16, 0)))
        self.assertEqual(calendar.session_state(datetime(2026, 6, 26, 10, 0)), "calendar_unavailable")


if __name__ == "__main__":
    unittest.main()
