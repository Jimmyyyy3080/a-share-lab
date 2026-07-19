from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class QQBotIntradayLiveV2Test(unittest.TestCase):
    def test_runtime_state_records_sanitized_alerts_and_builds_today_summary(self) -> None:
        from qq_bot.runtime_state import append_alert_event, read_today_alert_summary

        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "alerts.jsonl"
            append_alert_event(
                {
                    "event_type": "watch_pool_stock_move",
                    "target": "天华新能(300390)",
                    "severity": "high",
                    "event_time": "2026-06-26 10:00:00",
                    "reason": "观察池标的盘中异动",
                    "source": "a-stock-data",
                    "cooldown_key": "secret-cache-key",
                    "evidence": {"code": "300390", "token": "SHOULD_NOT_LEAK"},
                },
                {"status": "fresh"},
                path=path,
                now=datetime(2026, 6, 26, 10, 0),
            )
            summary = read_today_alert_summary(path=path, today=date(2026, 6, 26))
            raw = path.read_text(encoding="utf-8")

        self.assertEqual(summary["count"], 1)
        self.assertEqual(summary["highest_severity"], "high")
        self.assertEqual(summary["latest_event"]["target"], "天华新能(300390)")
        self.assertEqual(summary["latest_event"]["evidence_count"], 1)
        self.assertNotIn("token", raw.lower())
        self.assertNotIn("SHOULD_NOT_LEAK", raw)
        self.assertNotIn("cooldown_key", raw)

    def test_market_watcher_records_alert_event_before_push(self) -> None:
        from qq_bot.market_watcher import MarketWatcher

        event = {
            "event_type": "sector_lift",
            "target": "锂电池",
            "severity": "medium",
            "event_time": "2026-06-26 10:01:00",
            "reason": "板块拉升",
            "source": "a-stock-data",
            "cooldown_key": "sector_lift:锂电池",
        }
        trust = {"status": "fresh", "latest_trade_date": "2026-06-26"}
        watcher = MarketWatcher(debug=True)

        with patch("qq_bot.market_watcher.append_alert_event") as record, patch.object(watcher, "push_to_groups") as push:
            watcher._push_alert_event([1017570665], event, trust)

        record.assert_called_once_with(event, trust)
        push.assert_called_once()


if __name__ == "__main__":
    unittest.main()
