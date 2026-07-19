from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class QQBotDataTrustTest(unittest.TestCase):
    def test_trusted_price_source_never_falls_back_to_legacy_database(self) -> None:
        from qq_bot.data_trust import select_trusted_price_source

        trusted = select_trusted_price_source(
            {
                "daily_cache": {
                    "status": "fresh",
                    "effective_trade_date": "2026-07-10",
                    "trusted_effective_date": "2026-07-10",
                    "unexplained_missing_count": 0,
                    "duplicate_count": 0,
                }
            }
        )
        stale = select_trusted_price_source(
            {
                "daily_cache": {
                    "status": "stale",
                    "effective_trade_date": "2026-01-23",
                    "trusted_effective_date": "2026-01-23",
                    "unexplained_missing_count": 0,
                    "duplicate_count": 0,
                }
            }
        )

        self.assertEqual(trusted["source"], "full_market_recent_price_cache")
        self.assertTrue(trusted["available"])
        self.assertEqual(stale["source"], "none")
        self.assertFalse(stale["available"])
        self.assertNotIn("sequoia", str(stale).lower())

    def setUp(self) -> None:
        from qq_bot import data_service

        self._original_paths = {
            "DATA_FRESHNESS_JSON": data_service.DATA_FRESHNESS_JSON,
            "FULL_MARKET_CACHE_CSV": data_service.FULL_MARKET_CACHE_CSV,
            "PROFESSIONAL_SIGNALS_CSV": data_service.PROFESSIONAL_SIGNALS_CSV,
            "VISUAL_DASHBOARD_JSON": data_service.VISUAL_DASHBOARD_JSON,
            "AGENT_STOCK_POOL_JSON": data_service.AGENT_STOCK_POOL_JSON,
        }
        data_service._JSON_CACHE.clear()
        data_service._CSV_FIND_CACHE.clear()
        data_service._PRICE_ROW_CACHE.clear()
        self.addCleanup(self._restore_paths)

    def _restore_paths(self) -> None:
        from qq_bot import data_service

        for name, value in self._original_paths.items():
            setattr(data_service, name, value)
        data_service._JSON_CACHE.clear()
        data_service._CSV_FIND_CACHE.clear()
        data_service._PRICE_ROW_CACHE.clear()

    def _patch_outputs(
        self,
        tmp_path: Path,
        freshness: dict | None,
        *,
        critical_artifacts: bool = True,
        cache_date: str = "2026-06-25",
    ) -> None:
        from qq_bot import data_service

        data_service.DATA_FRESHNESS_JSON = tmp_path / "data_freshness.json"
        data_service.FULL_MARKET_CACHE_CSV = tmp_path / "full_market_recent_price_cache.csv"
        data_service.PROFESSIONAL_SIGNALS_CSV = tmp_path / "professional_signals.csv"
        data_service.VISUAL_DASHBOARD_JSON = tmp_path / "visual_dashboard_data.json"
        data_service.AGENT_STOCK_POOL_JSON = tmp_path / "agent_stock_pool.json"
        if critical_artifacts:
            data_service.FULL_MARKET_CACHE_CSV.write_text(
                "stock_code,date,open,high,low,close,volume,amount,adjust_flag,source,updated_at\n"
                f"300390,{cache_date},10,11,9,10.5,100,1000,unadjusted,test,{cache_date} 16:00:00\n",
                encoding="utf-8",
            )
            data_service.PROFESSIONAL_SIGNALS_CSV.write_text(
                f"stock_code,stock_name,professional_score,data_date\n300390,天华新能,80,{cache_date}\n",
                encoding="utf-8",
            )
        if freshness is not None:
            payload = dict(freshness)
            payload.setdefault(
                "full_market_cache",
                {
                    "exists": critical_artifacts,
                    "path": str(data_service.FULL_MARKET_CACHE_CSV),
                    "row_count": 1 if critical_artifacts else 0,
                    "stock_count": 1 if critical_artifacts else 0,
                    "latest_trade_date": cache_date if critical_artifacts else "",
                },
            )
            data_service.DATA_FRESHNESS_JSON.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def test_data_trust_status_is_fresh_when_freshness_file_says_fresh(self) -> None:
        from qq_bot import data_service

        with tempfile.TemporaryDirectory() as tmp_dir:
            self._patch_outputs(
                Path(tmp_dir),
                {
                    "is_fresh": True,
                    "latest_trade_date": "2026-06-25",
                    "price_data_mode": "cache_full_market_fresh",
                    "warning_message": "缓存行情可用于报告计算。",
                },
            )

            status = data_service.query_data_trust_status(now=datetime(2026, 6, 26, 10, 0))

        self.assertEqual(status["status"], "fresh")
        self.assertEqual(status["latest_trade_date"], "2026-06-25")
        self.assertTrue(status["official_push_allowed"])
        self.assertIn("data_freshness", status["sources"])
        self.assertIn("full_market_recent_price_cache", status["sources"])

    def test_data_trust_status_marks_degraded_partial_cache(self) -> None:
        from qq_bot import data_service

        with tempfile.TemporaryDirectory() as tmp_dir:
            self._patch_outputs(
                Path(tmp_dir),
                {
                    "is_fresh": True,
                    "latest_trade_date": "2026-06-25",
                    "price_data_mode": "degraded_window",
                    "warning_message": "部分数据缺失，使用降级窗口。",
                    "full_market_cache": {
                        "exists": True,
                        "path": "/another/environment/cache.csv",
                        "row_count": 1,
                        "stock_count": 1,
                        "latest_trade_date": "2026-06-25",
                    },
                },
            )

            status = data_service.query_data_trust_status(now=datetime(2026, 6, 26, 10, 0))

        self.assertEqual(status["status"], "degraded")
        self.assertFalse(status["official_push_allowed"])
        self.assertIn("另一运行环境", status["reason"])

    def test_data_trust_status_marks_stale_data(self) -> None:
        from qq_bot import data_service

        with tempfile.TemporaryDirectory() as tmp_dir:
            self._patch_outputs(
                Path(tmp_dir),
                {
                    "is_fresh": False,
                    "latest_trade_date": "2026-01-23",
                    "stale_days": 153,
                    "warning_message": "数据过期。",
                },
                cache_date="2026-01-23",
            )

            status = data_service.query_data_trust_status(now=datetime(2026, 6, 26, 10, 0))

        self.assertEqual(status["status"], "stale")
        self.assertFalse(status["official_push_allowed"])
        self.assertIn("2026-01-23", status["reason"])

    def test_data_trust_status_failed_when_freshness_and_artifacts_missing(self) -> None:
        from qq_bot import data_service

        with tempfile.TemporaryDirectory() as tmp_dir:
            self._patch_outputs(Path(tmp_dir), None, critical_artifacts=False)

            status = data_service.query_data_trust_status()

        self.assertEqual(status["status"], "failed")
        self.assertFalse(status["official_push_allowed"])
        self.assertEqual(status["latest_trade_date"], "")

    def test_format_data_trust_status_renders_warning_for_stale(self) -> None:
        from qq_bot.response_templates import format_data_trust_status

        text = format_data_trust_status(
            {
                "status": "stale",
                "latest_trade_date": "2026-01-23",
                "reason": "数据过期。",
            }
        )

        self.assertIn("数据状态：stale", text)
        self.assertIn("可信日线：2026-01-23", text)
        self.assertIn("数据过期警告：本报告基于旧行情数据，不适合用于今日复盘", text)

    def test_market_watcher_alerts_include_data_status_and_stop_when_stale(self) -> None:
        from qq_bot.market_watcher import MarketWatcher

        sent: list[str] = []
        watcher = MarketWatcher(debug=True)
        watcher.push_to_groups = lambda groups, message: sent.append(message)  # type: ignore[method-assign]
        fresh = {
            "status": "fresh",
            "latest_trade_date": "2026-06-25",
            "reason": "测试数据新鲜",
            "official_push_allowed": True,
            "sources": ["data_freshness"],
        }
        stale = {
            "status": "stale",
            "latest_trade_date": "2026-01-23",
            "reason": "测试数据过期",
            "official_push_allowed": False,
            "sources": ["data_freshness"],
        }

        with patch("qq_bot.market_watcher.query_data_trust_status", return_value=fresh), patch(
            "qq_bot.market_watcher.query_rocket_candidates",
            return_value=[{"code": "300390", "name": "天华新能", "pct_20d": 8.1}],
        ):
            pushed = watcher.check_rockets([123456], require_trading_time=False)

        self.assertEqual(len(pushed), 1)
        self.assertIn("数据：日线截至 2026-06-25；盘中实时行情尚未核验。", sent[0])

        sent.clear()
        with patch("qq_bot.market_watcher.query_data_trust_status", return_value=stale), patch(
            "qq_bot.market_watcher.query_rocket_candidates",
            return_value=[{"code": "300390", "name": "天华新能", "pct_20d": 8.1}],
        ):
            pushed = watcher.check_rockets([123456], require_trading_time=False)

        self.assertEqual(pushed, [])
        self.assertEqual(sent, [])


if __name__ == "__main__":
    unittest.main()
