from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest


def write_cache(path: Path, rows: list[tuple[str, str]]) -> None:
    lines = ["stock_code,date,open,high,low,close,volume,amount,adjust_flag,source,updated_at"]
    lines.extend(f"{code},{day},10,11,9,10.5,100,1000,unadjusted,test,{day} 16:00:00" for code, day in rows)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class StrictDataTrustTest(unittest.TestCase):
    def test_old_metadata_cannot_claim_fresh_when_cache_is_missing(self) -> None:
        from qq_bot.data_trust import evaluate_data_trust

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            freshness = root / "data_freshness.json"
            freshness.write_text(
                json.dumps({"is_fresh": True, "full_market_cache": {"exists": True, "latest_trade_date": "2026-06-26"}}),
                encoding="utf-8",
            )
            result = evaluate_data_trust(
                cache_path=root / "missing.csv",
                freshness_path=freshness,
                sync_status_path=root / "sync.json",
                critical_artifacts=[],
                now=datetime(2026, 6, 27, 10, 0),
                min_coverage_count=2,
            )

        self.assertEqual(result["status"], "failed")
        self.assertFalse(result["official_push_allowed"])
        self.assertIn("不存在", result["reason"])

    def test_partial_latest_date_is_not_effective_trade_date(self) -> None:
        from qq_bot.data_trust import evaluate_data_trust

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache.csv"
            rows = [(f"00000{i}", "2026-06-25") for i in range(1, 5)]
            rows += [("000001", "2026-06-26"), ("000002", "2026-06-26")]
            write_cache(cache, rows)

            result = evaluate_data_trust(
                cache_path=cache,
                freshness_path=root / "freshness.json",
                sync_status_path=root / "sync.json",
                critical_artifacts=[],
                now=datetime(2026, 6, 27, 10, 0),
                min_coverage_count=4,
                min_coverage_ratio=0.8,
            )

        daily = result["daily_cache"]
        self.assertEqual(daily["latest_calendar_date"], "2026-06-26")
        self.assertEqual(daily["effective_trade_date"], "2026-06-25")
        self.assertEqual(daily["latest_calendar_date_stock_count"], 2)
        self.assertEqual(daily["status"], "stale")

    def test_latest_above_threshold_without_matching_ledger_is_not_trusted(self) -> None:
        from qq_bot.data_trust import evaluate_data_trust

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache.csv"
            freshness = root / "freshness.json"
            sync = root / "sync.json"
            rows = [(f"00000{i}", "2026-06-25") for i in range(1, 6)]
            rows += [(f"00000{i}", "2026-06-26") for i in range(1, 5)]
            write_cache(cache, rows)
            freshness.write_text(
                json.dumps(
                    {
                        "full_market_cache": {
                            "exists": True,
                            "path": str(cache),
                            "row_count": 9,
                            "stock_count": 5,
                            "latest_trade_date": "2026-06-26",
                        }
                    }
                ),
                encoding="utf-8",
            )
            sync.write_text(
                json.dumps(
                    {
                        "result": "success",
                        "target_date": "2026-06-25",
                        "explained_missing_count": 0,
                        "unexplained_missing_count": 0,
                    }
                ),
                encoding="utf-8",
            )

            result = evaluate_data_trust(
                cache_path=cache,
                freshness_path=freshness,
                sync_status_path=sync,
                critical_artifacts=[],
                now=datetime(2026, 6, 27, 10, 0),
                min_coverage_count=4,
                min_coverage_ratio=0.8,
            )

        daily = result["daily_cache"]
        self.assertEqual(daily["latest_cache_date"], "2026-06-26")
        self.assertTrue(daily["latest_cache_is_partial"])
        self.assertEqual(daily["trusted_effective_date"], "2026-06-25")
        self.assertEqual(daily["unexplained_missing_count"], 1)
        self.assertNotEqual(daily["status"], "fresh")

    def test_fresh_requires_physical_metadata_and_current_artifacts(self) -> None:
        from qq_bot.data_trust import evaluate_data_trust

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache.csv"
            freshness = root / "data_freshness.json"
            sync = root / "market_sync_status.json"
            artifact = root / "professional_signals.csv"
            rows = [(f"00000{i}", "2026-06-26") for i in range(1, 5)]
            write_cache(cache, rows)
            freshness.write_text(
                json.dumps(
                    {
                        "full_market_cache": {
                            "exists": True,
                            "path": str(cache),
                            "row_count": 4,
                            "stock_count": 4,
                            "latest_trade_date": "2026-06-26",
                        }
                    }
                ),
                encoding="utf-8",
            )
            sync.write_text(json.dumps({"result": "success", "target_date": "2026-06-26", "coverage_ok": True}), encoding="utf-8")
            artifact.write_text("stock_code,data_date,score\n000001,2026-06-26,88\n", encoding="utf-8")

            result = evaluate_data_trust(
                cache_path=cache,
                freshness_path=freshness,
                sync_status_path=sync,
                critical_artifacts=[artifact],
                now=datetime(2026, 6, 27, 10, 0),
                min_coverage_count=4,
                min_coverage_ratio=0.8,
            )

        self.assertEqual(result["daily_cache"]["status"], "fresh")
        self.assertEqual(result["report"]["status"], "fresh")
        self.assertEqual(result["status"], "fresh")
        self.assertTrue(result["official_push_allowed"])

    def test_old_downstream_artifact_blocks_formal_report(self) -> None:
        from qq_bot.data_trust import evaluate_data_trust

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache.csv"
            artifact = root / "professional_signals.csv"
            write_cache(cache, [("000001", "2026-06-26"), ("000002", "2026-06-26")])
            artifact.write_text("stock_code,data_date,score\n000001,2026-06-25,88\n", encoding="utf-8")

            result = evaluate_data_trust(
                cache_path=cache,
                freshness_path=root / "freshness.json",
                sync_status_path=root / "sync.json",
                critical_artifacts=[artifact],
                now=datetime(2026, 6, 27, 10, 0),
                min_coverage_count=2,
                min_coverage_ratio=1.0,
            )

        self.assertEqual(result["daily_cache"]["status"], "degraded")
        self.assertEqual(result["report"]["status"], "degraded")
        self.assertFalse(result["official_push_allowed"])
        self.assertIn("2026-06-25", result["report"]["reason"])

    def test_data_service_uses_physical_cache_instead_of_stale_json(self) -> None:
        from qq_bot import data_service

        originals = {
            "DATA_FRESHNESS_JSON": data_service.DATA_FRESHNESS_JSON,
            "FULL_MARKET_CACHE_CSV": data_service.FULL_MARKET_CACHE_CSV,
            "PROFESSIONAL_SIGNALS_CSV": data_service.PROFESSIONAL_SIGNALS_CSV,
            "MARKET_SYNC_STATUS_JSON": data_service.MARKET_SYNC_STATUS_JSON,
        }
        self.addCleanup(lambda: [setattr(data_service, key, value) for key, value in originals.items()])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_service.DATA_FRESHNESS_JSON = root / "data_freshness.json"
            data_service.FULL_MARKET_CACHE_CSV = root / "missing.csv"
            data_service.PROFESSIONAL_SIGNALS_CSV = root / "professional.csv"
            data_service.MARKET_SYNC_STATUS_JSON = root / "sync.json"
            data_service.DATA_FRESHNESS_JSON.write_text(json.dumps({"is_fresh": True, "latest_trade_date": "2026-06-26"}), encoding="utf-8")

            status = data_service.query_data_trust_status(now=datetime(2026, 6, 27, 10, 0))

        self.assertEqual(status["status"], "failed")
        self.assertFalse(status["official_push_allowed"])

    def test_three_layer_status_and_recent_sync_are_human_readable(self) -> None:
        from qq_bot.response_templates import format_data_trust_status, format_market_sync_status

        text = format_data_trust_status(
            {
                "status": "degraded",
                "latest_trade_date": "2026-06-26",
                "reason": "报告因子待更新",
                "realtime": {"status": "market_closed", "latest_quote_time": "2026-06-26 15:00:00"},
                "daily_cache": {"status": "fresh", "effective_trade_date": "2026-06-26", "coverage_count": 5000, "coverage_ratio": 0.97},
                "report": {"status": "degraded", "reason": "报告因子待更新"},
            }
        )
        sync = format_market_sync_status(
            {"available": True, "result": "success", "target_date": "2026-06-26", "final_count": 5000, "missing_count": 100, "coverage_ratio": 0.97}
        )

        self.assertIn("盘中行情：已收盘", text)
        self.assertIn("日线基础：可信日线 2026-06-26", text)
        self.assertIn("报告状态：部分可用，需复核", text)
        self.assertIn("目标交易日：2026-06-26", sync)
        self.assertIn("覆盖率：97.00%", sync)


if __name__ == "__main__":
    unittest.main()
