from __future__ import annotations

import json
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class CacheOnlyFreshnessTest(unittest.TestCase):
    def test_latest_cache_partition_requires_reconciled_missing_symbols(self) -> None:
        import scripts.check_data_freshness as freshness

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "prices.csv"
            rows = ["stock_code,date,open,high,low,close,volume,amount"]
            rows.extend(
                f"{code:06d},2026-07-14,10,11,9,10.5,100,1000"
                for code in range(1, 6)
            )
            rows.extend(
                f"{code:06d},2026-07-15,10,11,9,10.5,100,1000"
                for code in range(1, 5)
            )
            cache.write_text("\n".join(rows) + "\n", encoding="utf-8")

            result = freshness.read_full_market_cache_coverage(cache, sync_status={})

        self.assertEqual(result["latest_calendar_date"], "2026-07-15")
        self.assertEqual(result["latest_trade_date"], "2026-07-14")
        self.assertTrue(result["latest_cache_is_partial"])
        self.assertEqual(result["unexplained_missing_count"], 1)

    def test_stale_legacy_database_is_never_recommended(self) -> None:
        import scripts.check_data_freshness as freshness

        selection = freshness.choose_price_mode(
            database_is_fresh=False,
            cache_is_fresh=False,
        )

        self.assertEqual(selection["price_data_mode"], "stale")
        self.assertEqual(selection["recommended_price_source"], "none")
        self.assertFalse(selection["legacy_database_allowed"])

    def test_missing_sequoia_database_still_publishes_physical_cache_metadata(self) -> None:
        import scripts.check_data_freshness as freshness

        original = {
            "DB_PATH": freshness.DB_PATH,
            "OUTPUT_DIR": freshness.OUTPUT_DIR,
            "DATABASE_INSPECTION_MD": freshness.DATABASE_INSPECTION_MD,
            "DATA_FRESHNESS_JSON": freshness.DATA_FRESHNESS_JSON,
            "DATA_FRESHNESS_MD": freshness.DATA_FRESHNESS_MD,
            "FULL_MARKET_CACHE": freshness.FULL_MARKET_CACHE,
        }
        self.addCleanup(lambda: [setattr(freshness, key, value) for key, value in original.items()])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            freshness.DB_PATH = root / "missing.db"
            freshness.OUTPUT_DIR = root
            freshness.DATABASE_INSPECTION_MD = root / "database_inspection.md"
            freshness.DATA_FRESHNESS_JSON = root / "data_freshness.json"
            freshness.DATA_FRESHNESS_MD = root / "data_freshness.md"
            freshness.FULL_MARKET_CACHE = root / "full_market_recent_price_cache.csv"
            freshness.FULL_MARKET_CACHE.write_text(
                "stock_code,date,open,high,low,close,volume,amount\n"
                "000001,2026-06-26,10,11,9,10.5,100,1000\n"
                "000002,2026-06-26,10,11,9,10.5,100,1000\n"
                "000003,2026-06-26,10,11,9,10.5,100,1000\n"
                "000004,2026-06-26,10,11,9,10.5,100,1000\n",
                encoding="utf-8",
            )

            class FixedDate(date):
                @classmethod
                def today(cls) -> date:
                    return cls(2026, 7, 1)

            with patch.object(freshness, "date", FixedDate):
                result = freshness.build_reports()
            written = json.loads(freshness.DATA_FRESHNESS_JSON.read_text(encoding="utf-8"))

        self.assertTrue(result["full_market_cache"]["exists"])
        self.assertEqual(result["full_market_cache"]["latest_trade_date"], "2026-06-26")
        self.assertTrue(result["cache_is_fresh"])
        self.assertTrue(result["is_fresh"])
        self.assertEqual(written["full_market_cache"]["row_count"], 4)


if __name__ == "__main__":
    unittest.main()
