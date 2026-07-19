from __future__ import annotations

from datetime import datetime, timedelta
import unittest

from qq_bot.rocket_state import QuoteSample, RollingQuoteStore, RollingQuoteWindow


BASE_TIME = datetime(2026, 7, 2, 10, 30, 0)


def at(seconds: int) -> datetime:
    return BASE_TIME + timedelta(seconds=seconds)


def sample(seconds: int, price: float, amount_yuan: float | None, *, stale: bool = False) -> QuoteSample:
    return QuoteSample("000977", at(seconds), price, amount_yuan, "fake", stale)


class RocketStateTest(unittest.TestCase):
    def test_window_computes_price_speed_amount_burst_and_breakout(self) -> None:
        window = RollingQuoteWindow(max_age_seconds=600, max_samples=60)
        for seconds, price, amount in (
            (0, 100.0, 100_000_000),
            (60, 100.2, 105_000_000),
            (120, 100.4, 110_000_000),
            (180, 102.5, 128_000_000),
        ):
            window.add(sample(seconds, price, amount))

        metrics = window.metrics(at(180))

        self.assertAlmostEqual(metrics.return_1m_pct, 2.0916, places=3)
        self.assertAlmostEqual(metrics.return_3m_pct, 2.5, places=3)
        self.assertEqual(metrics.amount_delta_1m_yuan, 18_000_000)
        self.assertAlmostEqual(metrics.amount_burst_ratio, 3.6, places=3)
        self.assertTrue(metrics.breakout_5m)
        self.assertTrue(metrics.amount_valid)

    def test_amount_reset_invalidates_amount_confirmation(self) -> None:
        window = RollingQuoteWindow(max_age_seconds=600, max_samples=60)
        window.add(sample(0, 100.0, 100_000_000))
        window.add(sample(60, 101.0, 90_000_000))

        self.assertFalse(window.metrics(at(60)).amount_valid)

    def test_stale_out_of_order_and_invalid_samples_are_ignored(self) -> None:
        window = RollingQuoteWindow(max_age_seconds=600, max_samples=60)
        window.add(sample(60, 101.0, 105_000_000))
        window.add(sample(30, 100.0, 100_000_000))
        window.add(sample(120, 102.0, 110_000_000, stale=True))
        window.add(sample(180, 0.0, 120_000_000))

        self.assertEqual(window.metrics(at(180)).sample_count, 1)

    def test_store_prunes_old_symbols_and_keeps_missing_amount_as_none(self) -> None:
        store = RollingQuoteStore(max_age_seconds=600, max_samples=60)
        store.add_quotes(
            {
                "000977": {
                    "price": 100.0,
                    "amount_yuan": None,
                    "latest_quote_time": "2026-07-02 10:30:00",
                    "source": "fake",
                    "stale": False,
                }
            },
            fetched_at=at(0),
        )

        self.assertIsNone(store.metrics("000977", now=at(60)).amount_delta_1m_yuan)
        store.prune(now=at(601))
        self.assertNotIn("000977", store.windows)


if __name__ == "__main__":
    unittest.main()
