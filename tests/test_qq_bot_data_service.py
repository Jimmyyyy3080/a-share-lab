from __future__ import annotations

import unittest


class QQBotDataServiceTest(unittest.TestCase):
    def test_query_stock_reads_agent_pool_and_latest_price_cache(self) -> None:
        from qq_bot.data_service import query_stock

        stock = query_stock("300390")

        self.assertIsNotNone(stock)
        assert stock is not None
        self.assertEqual(stock["code"], "300390")
        self.assertEqual(stock["name"], "天华新能")
        self.assertGreater(stock["price"], 0)
        self.assertIn("agent_stock_pool", stock["sources"])
        self.assertIn("full_market_recent_price_cache", stock["sources"])
        self.assertIn(stock["allowed_action"], {"observe_only", "review_only", "research_watch", "blocked_data_review", "blocked_risk_review"})

    def test_query_stock_can_match_by_name_and_returns_none_for_missing(self) -> None:
        from qq_bot.data_service import query_stock

        stock = query_stock("天华新能")

        self.assertIsNotNone(stock)
        assert stock is not None
        self.assertEqual(stock["code"], "300390")
        self.assertIsNone(query_stock("不存在股票"))

    def test_market_and_sector_queries_return_compact_data(self) -> None:
        from qq_bot.data_service import query_market_index, query_sector_ranking

        market = query_market_index()
        sectors = query_sector_ranking(5)

        self.assertEqual(market["latest_trade_date"], "2026-06-22")
        self.assertIn(market["regime"], {"risk_on", "risk_off", "neutral", "unknown"})
        self.assertEqual(len(sectors), 5)
        self.assertTrue(all("name" in item and "change_pct" in item for item in sectors))

    def test_limit_rocket_and_deep_analysis_queries_are_safe(self) -> None:
        from qq_bot.data_service import query_deep_analysis, query_limit_up_down, query_rocket_candidates

        limits = query_limit_up_down()
        rockets = query_rocket_candidates()
        analysis = query_deep_analysis("300390")

        self.assertIn("limit_up", limits)
        self.assertIn("limit_down", limits)
        self.assertIsInstance(rockets, list)
        self.assertIsNotNone(analysis)
        assert analysis is not None
        self.assertEqual(analysis["code"], "300390")
        self.assertIn("professional", analysis)
        self.assertIn("akquant", analysis)


if __name__ == "__main__":
    unittest.main()
