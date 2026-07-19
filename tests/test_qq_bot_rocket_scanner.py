from __future__ import annotations

from datetime import datetime
import unittest

from qq_bot.alert_detectors import (
    FULL_MARKET_THRESHOLDS,
    WATCH_THRESHOLDS,
    classify_rocket,
)
from qq_bot.rocket_state import RocketMetrics


class RocketClassifierTest(unittest.TestCase):
    def test_daily_gain_without_recent_acceleration_is_not_a_rocket(self) -> None:
        metrics = RocketMetrics(0.05, 0.10, 0.20, 20_000_000, 3.0, False, True, 20)

        self.assertIsNone(classify_rocket(metrics, tier="full_market"))

    def test_three_minute_acceleration_does_not_trigger_without_four_percent_one_minute_move(self) -> None:
        metrics = RocketMetrics(0.8, 2.2, 2.5, 18_000_000, 2.9, True, True, 20)

        self.assertIsNone(classify_rocket(metrics, tier="full_market"))

    def test_four_percent_one_minute_move_with_volume_is_a_rocket(self) -> None:
        metrics = RocketMetrics(4.1, 4.3, 4.5, 18_000_000, 2.9, True, True, 20)

        decision = classify_rocket(metrics, tier="full_market")

        self.assertIsNotNone(decision)
        self.assertEqual(decision.window, "1m")
        self.assertAlmostEqual(decision.price_move_pct, 4.1)
        self.assertEqual(decision.amount_delta_yuan, 18_000_000)

    def test_watch_pool_is_more_sensitive_but_still_requires_amount_confirmation(self) -> None:
        no_amount = RocketMetrics(4.2, 4.4, 4.6, None, None, True, False, 20)

        self.assertEqual(WATCH_THRESHOLDS.return_1m_pct, 4.0)
        self.assertEqual(FULL_MARKET_THRESHOLDS.return_1m_pct, 4.0)
        self.assertIsNone(classify_rocket(no_amount, tier="watch_pool"))

    def test_price_and_amount_thresholds_must_both_pass(self) -> None:
        weak_price = RocketMetrics(0.2, 0.5, 0.6, 20_000_000, 4.0, True, True, 20)
        weak_amount = RocketMetrics(4.2, 4.4, 4.6, 1_000_000, 4.0, True, True, 20)

        self.assertIsNone(classify_rocket(weak_price, tier="full_market"))
        self.assertIsNone(classify_rocket(weak_amount, tier="full_market"))


def at(clock: str) -> datetime:
    return datetime.fromisoformat(f"2026-07-02 {clock}")


def quotes_at(clock: str, price: float, amount_yuan: float) -> dict[str, dict]:
    return {
        "000977": {
            "code": "000977",
            "name": "浪潮信息",
            "price": price,
            "change_pct": 4.36,
            "amount_yuan": amount_yuan,
            "amount_yi": amount_yuan / 100_000_000,
            "latest_quote_time": f"2026-07-02 {clock}",
            "source": "fake",
            "stale": False,
        }
    }


class TwoLayerRocketScannerTest(unittest.TestCase):
    def test_full_market_discovery_promotes_candidates_for_fifteen_minutes(self) -> None:
        from qq_bot.rocket_scanner import TwoLayerRocketScanner

        scanner = TwoLayerRocketScanner(universe=["000977", "688002"], active_ttl_seconds=900)
        scanner.record_full_market(quotes_at("10:28:00", 100.0, 100_000_000), now=at("10:28:00"))
        scanner.record_full_market(quotes_at("10:29:00", 100.3, 105_000_000), now=at("10:29:00"))
        promoted = scanner.record_full_market(
            quotes_at("10:30:00", 102.0, 128_000_000), now=at("10:30:00")
        )

        self.assertEqual(promoted, ["000977"])
        self.assertIn("000977", scanner.priority_codes([], now=at("10:31:00")))
        self.assertNotIn("000977", scanner.priority_codes([], now=at("10:46:01")))

    def test_priority_scan_combines_watch_pool_and_promoted_candidates(self) -> None:
        from qq_bot.rocket_scanner import TwoLayerRocketScanner

        scanner = TwoLayerRocketScanner(universe=["000977"], active_ttl_seconds=900)
        scanner.promote("000977", now=at("10:30:00"))

        self.assertEqual(scanner.priority_codes(["300390"], now=at("10:31:00")), ["000977", "300390"])

    def test_repeat_requires_cooldown_and_another_point_eight_percent(self) -> None:
        from qq_bot.rocket_scanner import TwoLayerRocketScanner

        scanner = TwoLayerRocketScanner(
            universe=["000977"], active_ttl_seconds=900, cooldown_seconds=600
        )
        scanner.last_emitted["000977"] = (at("10:30:00"), 100.0)

        self.assertFalse(scanner.repeat_allowed("000977", price=101.0, now=at("10:39:59")))
        self.assertFalse(scanner.repeat_allowed("000977", price=100.7, now=at("10:41:00")))
        self.assertTrue(scanner.repeat_allowed("000977", price=100.8, now=at("10:41:00")))

    def test_priority_evaluation_emits_normalized_rocket_event(self) -> None:
        from qq_bot.rocket_scanner import TwoLayerRocketScanner

        scanner = TwoLayerRocketScanner(universe=["000977"], active_ttl_seconds=900)
        scanner.record_full_market(quotes_at("10:28:00", 100.0, 100_000_000), now=at("10:28:00"))
        scanner.record_full_market(quotes_at("10:29:00", 100.3, 105_000_000), now=at("10:29:00"))
        latest = quotes_at("10:30:00", 104.5, 128_000_000)
        scanner.record_full_market(latest, now=at("10:30:00"))

        events = scanner.evaluate_priority(latest, set(), now=at("10:30:00"))

        self.assertEqual(events[0]["event_type"], "rocket_launch")
        self.assertEqual(events[0]["target"], "浪潮信息(000977)")
        self.assertEqual(events[0]["evidence"]["window"], "1m")
        self.assertEqual(events[0]["evidence"]["amount_delta_yuan"], 23_000_000)


if __name__ == "__main__":
    unittest.main()
