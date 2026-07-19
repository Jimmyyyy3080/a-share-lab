from __future__ import annotations

import json
import unittest
from unittest.mock import patch


class QQBotDataServiceTest(unittest.TestCase):
    def test_query_stock_uses_materialized_daily_change_without_rescanning_history(self) -> None:
        from qq_bot.adjusted_prices import PriceBasisSelection
        from qq_bot.data_service import query_stock

        pool_item = {
            "stock_code": "000977",
            "stock_name": "浪潮信息",
            "latest_trade_date": "2026-07-15",
            "close": 12,
            "pct_1d": -0.2943,
        }
        trust = {"daily_cache": {"effective_trade_date": "2026-07-15"}}
        with patch("qq_bot.data_service._find_pool_item", return_value=pool_item), patch(
            "qq_bot.data_service.query_data_trust_status", return_value=trust
        ), patch(
            "qq_bot.data_service._price_row_for_code", return_value={"close": 12}
        ), patch(
            "qq_bot.data_service._calculation_price_basis",
            return_value=PriceBasisSelection(None, "unadjusted", "ok", "fixture", ""),
        ), patch(
            "qq_bot.data_service.query_stock_daily_basis",
            side_effect=AssertionError("materialized pct_1d should avoid a full history scan"),
        ):
            stock = query_stock("000977")

        self.assertEqual(stock["change_pct"], -0.2943)

    def test_query_stock_prefers_trusted_cache_date_over_stale_pool_date(self) -> None:
        from qq_bot.adjusted_prices import PriceBasisSelection
        from qq_bot.data_service import query_stock

        pool_item = {
            "stock_code": "000977",
            "stock_name": "浪潮信息",
            "latest_trade_date": "2026-06-22",
            "close": 10,
        }
        trust = {
            "daily_cache": {"effective_trade_date": "2026-07-15"},
            "latest_trade_date": "2026-07-15",
        }
        with patch("qq_bot.data_service._find_pool_item", return_value=pool_item), patch(
            "qq_bot.data_service.query_data_trust_status", return_value=trust
        ), patch(
            "qq_bot.data_service._price_row_for_code",
            return_value={"close": 12, "amount": 100_000_000},
        ) as price_row, patch(
            "qq_bot.data_service._calculation_price_basis",
            return_value=PriceBasisSelection(None, "unadjusted", "ok", "fixture", ""),
        ), patch(
            "qq_bot.data_service.query_stock_daily_basis",
            return_value={"status": "ok", "return_1d_pct": 2.5},
        ):
            stock = query_stock("000977")

        self.assertEqual(stock["latest_trade_date"], "2026-07-15")
        self.assertEqual(stock["change_pct"], 2.5)
        price_row.assert_called_once_with("000977", "2026-07-15")

    def test_deep_analysis_replaces_missing_static_technical_with_daily_basis(self) -> None:
        from qq_bot.data_service import query_deep_analysis

        def artifact_row(path, _code):
            return {} if path.name == "technical_factor_scores.csv" else {"stock_code": "000977"}

        daily = {
            "status": "ok",
            "as_of": "2026-07-15",
            "source": "full_market_recent_price_cache",
            "ma5": 10.5,
            "ma20": 10.0,
        }
        with patch(
            "qq_bot.data_service.query_stock",
            return_value={"code": "000977", "name": "浪潮信息", "latest_trade_date": "2026-07-15"},
        ), patch("qq_bot.data_service._find_csv_row_by_code", side_effect=artifact_row), patch(
            "qq_bot.data_service.query_stock_daily_basis", return_value=daily
        ) as basis:
            result = query_deep_analysis("000977")

        self.assertEqual(result["technical"]["as_of"], "2026-07-15")
        self.assertEqual(result["technical"]["source"], "full_market_recent_price_cache")
        basis.assert_called_once_with("000977", trusted_trade_date="2026-07-15")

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
        from qq_bot.data_service import VISUAL_DASHBOARD_JSON, query_market_index, query_sector_ranking

        market = query_market_index()
        sectors = query_sector_ranking(5)
        dashboard = json.loads(VISUAL_DASHBOARD_JSON.read_text(encoding="utf-8"))

        self.assertEqual(market["latest_trade_date"], dashboard["market"]["latest_trade_date"])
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
