from __future__ import annotations

from datetime import datetime
from pathlib import Path
import tempfile
import unittest


class IntradayAlertEvaluationTest(unittest.TestCase):
    def test_event_id_is_stable_for_same_event_and_changes_with_event_time(self) -> None:
        from qq_bot.alert_evaluation import ensure_event_id

        event = {
            "event_type": "watch_pool_stock_move",
            "target": "天华新能(300390)",
            "event_time": "2026-06-26 10:01:00",
            "source": "a-stock-data/tencent",
        }

        first = ensure_event_id(dict(event))
        second = ensure_event_id(dict(event))
        later = ensure_event_id({**event, "event_time": "2026-06-26 10:02:00"})

        self.assertEqual(first["event_id"], second["event_id"])
        self.assertNotEqual(first["event_id"], later["event_id"])
        self.assertEqual(len(first["event_id"]), 16)

    def test_poll_metrics_report_latency_and_source_switches_by_channel(self) -> None:
        from qq_bot.alert_evaluation import AlertEvaluationStore

        with tempfile.TemporaryDirectory() as tmp:
            store = AlertEvaluationStore(Path(tmp))
            now = datetime(2026, 6, 26, 10, 0)
            store.record_poll(
                {
                    "stock_source": "tencent",
                    "sector_source": "eastmoney-a",
                    "watched_count": 20,
                    "emitted_count": 2,
                    "suppressed_count": 1,
                    "processing_latency_ms": 100,
                    "quote_age_seconds": 3,
                },
                now=now,
            )
            store.record_poll(
                {
                    "stock_source": "tencent",
                    "sector_source": "eastmoney-b",
                    "watched_count": 20,
                    "emitted_count": 1,
                    "suppressed_count": 0,
                    "processing_latency_ms": 300,
                    "quote_age_seconds": 9,
                    "fallback_count": 1,
                },
                now=now.replace(minute=5),
            )
            summary = store.daily_summary(day=now.date())

        self.assertEqual(summary["poll_count"], 2)
        self.assertEqual(summary["emitted_count"], 3)
        self.assertEqual(summary["sector_source_switches"], 1)
        self.assertEqual(summary["stock_source_switches"], 0)
        self.assertEqual(summary["fallback_count"], 1)
        self.assertEqual(summary["processing_latency_ms"]["average"], 200.0)
        self.assertEqual(summary["processing_latency_ms"]["p95"], 300.0)

    def test_sector_exception_does_not_block_stock_alerts(self) -> None:
        from qq_bot.market_watcher import MarketWatcher
        from qq_bot.watch_pool_snapshot import WatchPoolItem, WatchPoolSnapshot

        class Adapter:
            def quote(self, codes: list[str]) -> dict:
                return {
                    "status": "ok",
                    "source": "tencent",
                    "quotes": {
                        "300390": {
                            "change_pct": 6.0,
                            "amount_yi": 3.0,
                            "source": "tencent",
                            "latest_trade_time": "2026-06-26 10:00:00",
                        }
                    },
                }

            def sectors(self) -> dict:
                raise RuntimeError("sector source down")

        snapshot = WatchPoolSnapshot(
            items={"300390": WatchPoolItem(code="300390", name="天华新能", score=80, level="A", amount_yi=1.0)},
        )
        watcher = MarketWatcher(debug=True)
        watcher.groups = [1001]
        watcher._load_snapshot = lambda: snapshot
        watcher._trust_status = lambda: {"status": "fresh", "official_push_allowed": True}
        watcher._push_alert_event = lambda groups, event, trust: None

        events = watcher.check_intraday_alerts_v2(
            [1001],
            require_trading_time=False,
            now=datetime(2026, 6, 26, 10, 0),
            adapter=Adapter(),
        )

        self.assertTrue(any(event["event_type"] == "watch_pool_stock_move" for event in events))
        self.assertTrue(any(event["event_type"] == "source_fault" for event in events))


if __name__ == "__main__":
    unittest.main()
