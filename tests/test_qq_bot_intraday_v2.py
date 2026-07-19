from __future__ import annotations

from datetime import datetime, timedelta
import unittest
from unittest.mock import patch


FRESH_TRUST = {
    "status": "fresh",
    "latest_trade_date": "2026-06-25",
    "reason": "fresh",
    "sources": ["data_freshness"],
    "official_push_allowed": True,
}


class FakeAdapter:
    def __init__(self, quotes: dict | None = None, sectors: dict | None = None):
        self._quotes = quotes or {}
        self._sectors = sectors or {}

    def quote(self, codes: list[str]) -> dict:
        return self._quotes

    def sectors(self) -> dict:
        return self._sectors


class QQBotIntradayV2Test(unittest.TestCase):
    def test_disabled_realtime_adapter_returns_safe_source_fault(self) -> None:
        from qq_bot.realtime_adapters import DisabledRealtimeAdapter

        adapter = DisabledRealtimeAdapter()

        self.assertEqual(adapter.quote(["300390"])["status"], "disabled")
        self.assertEqual(adapter.sectors()["status"], "disabled")

    def test_existing_realtime_adapter_wraps_success_and_exceptions(self) -> None:
        from qq_bot.realtime_adapters import ExistingRealtimeAdapter

        with patch("qq_bot.realtime_adapters.realtime_service.query_stock_realtime", return_value={"code": "300390", "price": 10}):
            ok = ExistingRealtimeAdapter().quote(["300390"])
        with patch("qq_bot.realtime_adapters.realtime_service.query_stock_realtime", side_effect=RuntimeError("timeout")):
            failed = ExistingRealtimeAdapter().quote(["300390"])

        self.assertEqual(ok["status"], "ok")
        self.assertEqual(ok["quotes"]["300390"]["price"], 10)
        self.assertEqual(failed["status"], "failed")
        self.assertIn("timeout", failed["reason"])

    @patch("qq_bot.watch_pool_snapshot.query_rocket_candidates")
    def test_watch_pool_snapshot_loads_and_compares_state(self, candidates_mock) -> None:
        from qq_bot.watch_pool_snapshot import compare_snapshots, load_watch_pool_snapshot

        candidates_mock.return_value = [{"code": "300390", "name": "天华新能", "score": 80, "level": "B", "latest_trade_date": "2026-06-25"}]
        old = load_watch_pool_snapshot()
        candidates_mock.return_value = [{"code": "300390", "name": "天华新能", "score": 91, "level": "A", "latest_trade_date": "2026-06-25"}]
        new = load_watch_pool_snapshot()
        changes = compare_snapshots(old, new)

        self.assertEqual(old.items["300390"].name, "天华新能")
        self.assertEqual(changes[0]["event_type"], "watch_pool_state_change")
        self.assertIn("评分变化", changes[0]["reason"])

    def test_stock_movement_detector_emits_alert_and_source_faults(self) -> None:
        from qq_bot.alert_detectors import detect_stock_movements
        from qq_bot.watch_pool_snapshot import WatchPoolItem, WatchPoolSnapshot

        snapshot = WatchPoolSnapshot(
            items={
                "300390": WatchPoolItem(
                    code="300390",
                    name="天华新能",
                    score=88,
                    level="A",
                    sector="锂电",
                    latest_trade_date="2026-06-25",
                    price=10,
                    amount_yi=1,
                )
            }
        )
        ok_adapter = FakeAdapter(
            quotes={
                "status": "ok",
                "quotes": {
                    "300390": {
                        "code": "300390",
                        "price": 10.8,
                        "change_pct": 6.2,
                        "amount_yi": 2.4,
                        "latest_trade_time": "2026-06-25 10:30:00",
                        "source": "fake_realtime",
                    }
                },
            }
        )
        failed_adapter = FakeAdapter(quotes={"status": "failed", "reason": "source timeout", "source": "fake_realtime"})

        events = detect_stock_movements(snapshot, ok_adapter, now=datetime(2026, 6, 25, 10, 31))
        failed = detect_stock_movements(snapshot, failed_adapter, now=datetime(2026, 6, 25, 10, 31))

        self.assertEqual(events[0]["event_type"], "watch_pool_stock_move")
        self.assertEqual(events[0]["target"], "天华新能(300390)")
        self.assertIn("evidence", events[0])
        self.assertEqual(failed[0]["event_type"], "source_fault")
        self.assertIn("source timeout", failed[0]["reason"])

    def test_sector_lift_detector_includes_breadth_evidence(self) -> None:
        from qq_bot.alert_detectors import detect_sector_lifts

        adapter = FakeAdapter(
            sectors={
                "status": "ok",
                "sectors": [
                    {
                        "name": "锂电",
                        "change_pct": 3.6,
                        "breadth": 8,
                        "lead_stocks": ["天华新能", "宁德时代"],
                        "latest_trade_time": "2026-06-25 10:30:00",
                        "source": "fake_sector",
                    }
                ],
            }
        )

        events = detect_sector_lifts(adapter, now=datetime(2026, 6, 25, 10, 31))

        self.assertEqual(events[0]["event_type"], "sector_lift")
        self.assertEqual(events[0]["target"], "锂电")
        self.assertEqual(events[0]["evidence"]["breadth"], 8)

    def test_alert_aggregator_caps_duplicates_and_creates_digest(self) -> None:
        from qq_bot.alert_aggregator import AlertAggregator
        from qq_bot.market_watcher import build_intraday_alert_event

        now = datetime(2026, 6, 25, 10, 31)
        events = [
            build_intraday_alert_event(
                event_type="watch_pool_stock_move",
                target=f"标的{i}",
                severity="medium",
                reason="异动",
                source="fake",
                cooldown_key=f"watch_pool_stock_move:{i}",
                now=now,
            )
            for i in range(4)
        ]
        aggregator = AlertAggregator(cooldown_seconds=60, max_events=2, digest_threshold=3)

        first = aggregator.filter(events, now=now)
        second = aggregator.filter(events, now=now + timedelta(seconds=30))

        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["event_type"], "alert_digest")
        self.assertEqual(second, [])

    @patch("qq_bot.market_watcher.query_data_trust_status", return_value=FRESH_TRUST)
    @patch("qq_bot.market_watcher.load_watch_pool_snapshot")
    def test_market_watcher_v2_runs_in_debug_without_real_send(self, snapshot_mock, _trust_mock) -> None:
        from qq_bot.market_watcher import MarketWatcher
        from qq_bot.watch_pool_snapshot import WatchPoolItem, WatchPoolSnapshot

        snapshot_mock.return_value = WatchPoolSnapshot(
            items={
                "300390": WatchPoolItem(
                    code="300390",
                    name="天华新能",
                    score=88,
                    level="A",
                    sector="锂电",
                    latest_trade_date="2026-06-25",
                    price=10,
                    amount_yi=1,
                )
            }
        )
        adapter = FakeAdapter(
            quotes={
                "status": "ok",
                "quotes": {
                    "300390": {
                        "price": 10.8,
                        "change_pct": 6.2,
                        "amount_yi": 2.4,
                        "latest_trade_time": "2026-06-25 10:30:00",
                        "source": "fake_realtime",
                    }
                },
            }
        )
        watcher = MarketWatcher(debug=True, cooldown_seconds=60)
        pushed: list[str] = []
        watcher.push_to_groups = lambda groups, message: pushed.append(message)

        events = watcher.check_intraday_alerts_v2(
            [123456],
            require_trading_time=False,
            now=datetime(2026, 6, 25, 10, 31),
            adapter=adapter,
        )

        self.assertEqual(events[0]["event_type"], "watch_pool_stock_move")
        self.assertIn("个股异动", pushed[0])


if __name__ == "__main__":
    unittest.main()
