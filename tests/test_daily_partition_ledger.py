from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd


class DailyPartitionLedgerTest(unittest.TestCase):
    def test_recent_gap_scanner_returns_only_sessions_below_threshold(self) -> None:
        from qq_bot.partition_ledger import scan_recent_partition_gaps

        with TemporaryDirectory() as tmp:
            cache = Path(tmp) / "prices.csv"
            rows = []
            for trade_date, count in {
                "2026-07-06": 4,
                "2026-07-07": 9,
                "2026-07-08": 3,
                "2026-07-09": 9,
            }.items():
                rows.extend(
                    {"stock_code": f"{value:06d}", "date": trade_date}
                    for value in range(1, count + 1)
                )
            pd.DataFrame(rows).to_csv(cache, index=False)

            gaps = scan_recent_partition_gaps(
                cache_path=cache,
                sessions=["2026-07-06", "2026-07-07", "2026-07-08", "2026-07-09"],
                minimum_count=8,
            )

        self.assertEqual(gaps, ["2026-07-06", "2026-07-08"])

    def test_unexplained_missing_symbol_keeps_partition_untrusted(self) -> None:
        from qq_bot.partition_ledger import PartitionTrustRecord

        record = PartitionTrustRecord.from_sync_result(
            {
                "target_date": "2026-07-08",
                "result": "degraded",
                "universe_count": 10,
                "eligible_universe_count": 9,
                "final_count": 8,
                "coverage_ratio": 8 / 9,
                "coverage_ok": False,
                "explained_missing_count": 1,
                "unexplained_missing_count": 1,
                "sources": ["a-stock-data/mootdx"],
                "generated_at": "2026-07-12T12:00:00",
            }
        )

        self.assertFalse(record.trusted)
        self.assertEqual(record.trust_state, "untrusted")
        self.assertEqual(record.trade_date, "2026-07-08")

    def test_scanner_audits_physically_large_partition_missing_from_ledger(self) -> None:
        from qq_bot.partition_ledger import scan_recent_partition_gaps

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "prices.csv"
            ledger = root / "ledger.json"
            pd.DataFrame(
                [
                    {"stock_code": f"{value:06d}", "date": trade_date}
                    for trade_date in ("2026-07-09", "2026-07-10")
                    for value in range(1, 10)
                ]
            ).to_csv(cache, index=False)
            ledger.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "partitions": {
                            "2026-07-10": {"trusted": True},
                        },
                    }
                ),
                encoding="utf-8",
            )

            gaps = scan_recent_partition_gaps(
                cache,
                ["2026-07-09", "2026-07-10"],
                8,
                ledger_path=ledger,
            )

        self.assertEqual(gaps, ["2026-07-09"])

    def test_ledger_upsert_preserves_other_trade_dates(self) -> None:
        from qq_bot.partition_ledger import PartitionLedger, PartitionTrustRecord

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.json"
            ledger = PartitionLedger(path)
            first = PartitionTrustRecord.from_sync_result(
                {
                    "target_date": "2026-07-09",
                    "result": "success",
                    "universe_count": 10,
                    "eligible_universe_count": 9,
                    "final_count": 9,
                    "coverage_ratio": 1.0,
                    "coverage_ok": True,
                    "explained_missing_count": 1,
                    "unexplained_missing_count": 0,
                    "generated_at": "2026-07-09T16:00:00",
                }
            )
            second = PartitionTrustRecord.from_sync_result(
                {
                    "target_date": "2026-07-10",
                    "result": "success",
                    "universe_count": 10,
                    "eligible_universe_count": 10,
                    "final_count": 10,
                    "coverage_ratio": 1.0,
                    "coverage_ok": True,
                    "explained_missing_count": 0,
                    "unexplained_missing_count": 0,
                    "generated_at": "2026-07-10T16:00:00",
                }
            )

            ledger.upsert(first)
            ledger.upsert(second)
            written = json.loads(path.read_text(encoding="utf-8"))
            second_value = ledger.get("2026-07-10")

        self.assertEqual(written["schema_version"], "1.0")
        self.assertEqual(set(written["partitions"]), {"2026-07-09", "2026-07-10"})
        self.assertTrue(written["partitions"]["2026-07-09"]["trusted"])
        self.assertEqual(second_value["valid_count"], 10)


if __name__ == "__main__":
    unittest.main()
