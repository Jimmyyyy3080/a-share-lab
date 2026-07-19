from __future__ import annotations

import unittest

from qq_bot.quant_feature_engine import aggregate_flow_windows, compute_sector_breadth


class QuantFeatureEngineTest(unittest.TestCase):
    def test_flow_windows_use_latest_distinct_trade_dates_and_yuan_to_yi(self) -> None:
        rows = [
            {"date": f"2026-06-{day:02d}", "main_net_yuan": day * 100_000_000}
            for day in range(21, 31)
        ]

        result = aggregate_flow_windows(rows)

        self.assertEqual(result["as_of"], "2026-06-30")
        self.assertEqual(result["main_flow_1d_yi"], 30.0)
        self.assertEqual(result["main_flow_3d_yi"], 87.0)
        self.assertEqual(result["main_flow_5d_yi"], 140.0)
        self.assertEqual(result["main_flow_10d_yi"], 255.0)

    def test_sector_breadth_counts_members_and_selects_leaders(self) -> None:
        result = compute_sector_breadth(
            [
                {"code": "000001", "name": "甲", "change_pct": 3.2},
                {"code": "000002", "name": "乙", "change_pct": 1.0},
                {"code": "000003", "name": "丙", "change_pct": -0.5},
            ]
        )

        self.assertEqual(result["advancing_count"], 2)
        self.assertEqual(result["member_count"], 3)
        self.assertAlmostEqual(result["breadth_ratio"], 2 / 3)
        self.assertEqual(result["leaders"][0]["code"], "000001")

    def test_market_sentiment_separates_limit_pool_failed_boards_and_ladder(self) -> None:
        from qq_bot.quant_feature_engine import build_market_sentiment

        result = build_market_sentiment(
            [
                {
                    "code": "000001",
                    "name": "甲",
                    "is_limit_up": True,
                    "hit_limit_up": True,
                    "is_limit_down": False,
                    "prior_limit_up": True,
                    "consecutive_boards": 3,
                    "reason_theme": "算力",
                },
                {
                    "code": "000002",
                    "name": "乙",
                    "is_limit_up": False,
                    "hit_limit_up": True,
                    "is_limit_down": False,
                    "prior_limit_up": False,
                    "consecutive_boards": 0,
                    "reason_theme": "半导体",
                },
                {
                    "code": "000003",
                    "name": "丙",
                    "is_limit_up": False,
                    "hit_limit_up": False,
                    "is_limit_down": True,
                    "prior_limit_up": False,
                    "consecutive_boards": 0,
                    "reason_theme": "",
                },
            ]
        )

        self.assertEqual(result["limit_up_count"], 1)
        self.assertEqual(result["failed_limit_count"], 1)
        self.assertEqual(result["limit_down_count"], 1)
        self.assertEqual(result["previous_limit_up_count"], 1)
        self.assertEqual(result["sample_count"], 3)
        self.assertEqual(result["limit_up"][0]["code"], "000001")
        self.assertEqual(result["failed_limit"][0]["code"], "000002")
        self.assertEqual(result["limit_down"][0]["code"], "000003")
        self.assertEqual(result["previous_limit_up"][0]["code"], "000001")
        self.assertEqual(result["board_ladder"]["3"], ["甲(000001)"])
        self.assertEqual(result["reason_themes"][0], {"theme": "半导体", "count": 1})

    def test_empty_market_sentiment_marks_zero_counts_as_empty_sample(self) -> None:
        from qq_bot.quant_feature_engine import build_market_sentiment

        result = build_market_sentiment([])

        self.assertEqual(result["sample_count"], 0)
        self.assertEqual(result["limit_up_count"], 0)
        self.assertEqual(result["limit_down_count"], 0)


if __name__ == "__main__":
    unittest.main()
