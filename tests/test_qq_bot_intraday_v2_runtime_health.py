from __future__ import annotations

from datetime import datetime
import importlib
import os
import unittest
from unittest.mock import patch


class QQBotIntradayV2RuntimeHealthTest(unittest.TestCase):
    def test_stock_and_sector_health_are_isolated_for_same_provider(self) -> None:
        from qq_bot.market_watcher import _HealthTrackingAdapter
        from qq_bot.source_health import SourceHealthMonitor

        class MixedAdapter:
            def quote(self, codes: list[str]) -> dict:
                return {"status": "ok", "quotes": {}, "source": "a-stock-data", "reason": ""}

            def sectors(self) -> dict:
                return {"status": "failed", "sectors": [], "source": "a-stock-data", "reason": "timeout"}

        monitor = SourceHealthMonitor(failure_threshold=2)
        health_events: list[dict] = []
        adapter = _HealthTrackingAdapter(MixedAdapter(), monitor, health_events, datetime(2026, 6, 25, 10, 0))

        adapter.quote(["300390"])
        adapter.sectors()
        adapter.quote(["300390"])
        adapter.sectors()

        self.assertEqual(monitor.state_for("stock:a-stock-data").status, "healthy")
        self.assertEqual(monitor.state_for("sector:a-stock-data").failure_count, 2)
        self.assertTrue(any(event["source"] == "sector:a-stock-data" for event in health_events))

    def test_source_health_state_tracks_failure_empty_stale_and_recovery(self) -> None:
        from qq_bot.source_health import SourceHealthMonitor

        monitor = SourceHealthMonitor(failure_threshold=2, stale_threshold=2, empty_threshold=2)
        now = datetime(2026, 6, 25, 10, 0)

        self.assertIsNone(monitor.observe({"status": "failed", "source": "a-stock-data", "reason": "timeout"}, now=now))
        fault = monitor.observe({"status": "failed", "source": "a-stock-data", "reason": "timeout"}, now=now)
        self.assertIsNotNone(fault)
        self.assertEqual(fault["event_type"], "source_health_fault")
        self.assertEqual(fault["source"], "a-stock-data")
        self.assertEqual(fault["evidence"]["failure_count"], 2)

        recovered = monitor.observe({"status": "ok", "source": "a-stock-data"}, now=now)
        self.assertIsNotNone(recovered)
        self.assertEqual(recovered["event_type"], "source_health_recovered")

        self.assertIsNone(monitor.observe({"status": "empty", "source": "a-stock-data"}, now=now))
        empty = monitor.observe({"status": "empty", "source": "a-stock-data"}, now=now)
        self.assertEqual(empty["event_type"], "source_health_fault")

        monitor = SourceHealthMonitor(failure_threshold=2, stale_threshold=2)
        self.assertIsNone(monitor.observe({"status": "stale", "source": "a-stock-data", "reason": "late"}, now=now))
        stale = monitor.observe({"status": "stale", "source": "a-stock-data", "reason": "late"}, now=now)
        self.assertEqual(stale["event_type"], "source_health_stale")
        self.assertEqual(stale["evidence"]["stale_count"], 2)

    def test_market_watcher_registers_old_or_v2_job_from_feature_flag(self) -> None:
        import qq_bot.config as config
        import qq_bot.market_watcher as market_watcher

        with patch.dict(os.environ, {"QQ_BOT_INTRADAY_V2_ENABLED": "false"}):
            importlib.reload(config)
            importlib.reload(market_watcher)
            watcher = market_watcher.MarketWatcher(debug=True)
            watcher.start([123456])
            job_ids = sorted(job.id for job in watcher.scheduler.get_jobs())
            self.assertEqual(job_ids, ["rocket_watch"])

        with patch.dict(os.environ, {"QQ_BOT_INTRADAY_V2_ENABLED": "true"}):
            importlib.reload(config)
            importlib.reload(market_watcher)
            watcher = market_watcher.MarketWatcher(debug=True)
            watcher.start([123456])
            job_ids = sorted(job.id for job in watcher.scheduler.get_jobs())
            self.assertEqual(
                job_ids,
                [
                    "intraday_v2_sector_watch",
                    "rocket_full_market_discovery",
                    "rocket_priority_confirmation",
                ],
            )
            self.assertEqual(
                watcher.scheduler.get_job("rocket_full_market_discovery").trigger.interval.total_seconds(),
                60,
            )
            self.assertEqual(
                watcher.scheduler.get_job("rocket_priority_confirmation").trigger.interval.total_seconds(),
                10,
            )

    def test_v2_source_failure_emits_health_event_and_can_fallback_without_bypassing_trust(self) -> None:
        from qq_bot.market_watcher import MarketWatcher

        class FailedAdapter:
            def quote(self, codes: list[str]) -> dict:
                return {"status": "failed", "quotes": {}, "source": "a-stock-data", "reason": "timeout"}

            def sectors(self) -> dict:
                return {"status": "failed", "sectors": [], "source": "a-stock-data", "reason": "timeout"}

        pushed: list[tuple[list[int], dict]] = []
        watcher = MarketWatcher(debug=True)

        def fake_push(groups: list[int], event: dict, trust: dict) -> None:
            pushed.append((groups, event))

        with patch.object(watcher, "_push_alert_event", side_effect=fake_push), patch(
            "qq_bot.market_watcher.query_data_trust_status",
            return_value={"status": "fresh", "official_push_allowed": True, "latest_trade_date": "2026-06-25"},
        ), patch(
            "qq_bot.market_watcher.load_watch_pool_snapshot",
            return_value=type("Snapshot", (), {"items": [type("Item", (), {"code": "300390", "name": "天华新能"})()]})(),
        ), patch.object(
            watcher,
            "check_intraday_alerts",
            return_value=[
                {
                    "event_type": "watch_pool_stock",
                    "target": "旧版候选",
                    "severity": "info",
                    "event_time": "2026-06-25 10:00:00",
                    "latest_trade_time": "",
                    "reason": "fallback",
                    "source": "professional_signals",
                    "cooldown_key": "fallback",
                }
            ],
        ) as fallback:
            first = watcher.check_intraday_alerts_v2(
                [123456],
                require_trading_time=False,
                now=datetime(2026, 6, 25, 10, 0),
                adapter=FailedAdapter(),
            )
            second = watcher.check_intraday_alerts_v2(
                [123456],
                require_trading_time=False,
                now=datetime(2026, 6, 25, 10, 1),
                adapter=FailedAdapter(),
            )
            third = watcher.check_intraday_alerts_v2(
                [123456],
                require_trading_time=False,
                now=datetime(2026, 6, 25, 10, 2),
                adapter=FailedAdapter(),
            )

        self.assertGreaterEqual(len(first), 1)
        self.assertTrue(any(event["event_type"] == "source_fault" for event in first))
        self.assertFalse(any(event["event_type"] == "source_health_fault" for event in second))
        self.assertTrue(any(event["event_type"] == "source_health_fault" for event in third))
        self.assertTrue(fallback.called)
        self.assertTrue(any(event["event_type"] == "source_health_fault" for _, event in pushed))

    def test_v2_source_recovery_emits_recovered_event(self) -> None:
        from qq_bot.market_watcher import MarketWatcher

        class FailedAdapter:
            def quote(self, codes: list[str]) -> dict:
                return {"status": "failed", "quotes": {}, "source": "a-stock-data", "reason": "timeout"}

            def sectors(self) -> dict:
                return {"status": "failed", "sectors": [], "source": "a-stock-data", "reason": "timeout"}

        class OkAdapter:
            def quote(self, codes: list[str]) -> dict:
                return {"status": "ok", "quotes": {}, "source": "a-stock-data", "reason": ""}

            def sectors(self) -> dict:
                return {"status": "ok", "sectors": [], "source": "a-stock-data", "reason": ""}

        watcher = MarketWatcher(debug=True)
        pushed: list[dict] = []
        with patch.object(watcher, "_push_alert_event", side_effect=lambda groups, event, trust: pushed.append(event)), patch(
            "qq_bot.market_watcher.query_data_trust_status",
            return_value={"status": "fresh", "official_push_allowed": True, "latest_trade_date": "2026-06-25"},
        ), patch("qq_bot.market_watcher.load_watch_pool_snapshot", return_value=type("Snapshot", (), {"items": []})()):
            watcher.check_intraday_alerts_v2([123456], require_trading_time=False, adapter=FailedAdapter())
            watcher.check_intraday_alerts_v2([123456], require_trading_time=False, adapter=FailedAdapter())
            events = watcher.check_intraday_alerts_v2([123456], require_trading_time=False, adapter=OkAdapter())

        self.assertTrue(any(event["event_type"] == "source_health_recovered" for event in events))
        self.assertTrue(any(event["event_type"] == "source_health_recovered" for event in pushed))


if __name__ == "__main__":
    unittest.main()
