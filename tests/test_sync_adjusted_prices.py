from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from qq_bot.security_master import SecurityMaster, SecurityRecord
from scripts.sync_adjusted_prices import run_sync


def _record(code: str) -> SecurityRecord:
    exchange = "XSHG" if code.startswith("6") else "XSHE"
    return SecurityRecord(
        security_id=f"{exchange}:{code}",
        code=code,
        name=code,
        exchange=exchange,
        listing_status="listed",
        trading_status="active",
        list_date="2000-01-01",
        delist_date="",
        aliases=(),
        former_codes=(),
        source="fixture",
        source_updated_at="2026-06-26T18:00:00+08:00",
        quality_flags=(),
    )


class SyncAdjustedPricesTest(unittest.TestCase):
    def test_refresh_writes_separate_qfq_store_and_manifest(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            master_path = root / "master.csv"
            SecurityMaster([_record("300390"), _record("600519")]).save(master_path, root / "master.json")

            def fetcher(code: str, _start: str, end: str):
                return [
                    {
                        "stock_code": code,
                        "date": end,
                        "open": 10,
                        "high": 11,
                        "low": 9,
                        "close": 10.5,
                        "volume": 100,
                        "amount": 1000,
                    }
                ]

            result = run_sync(
                security_master_path=master_path,
                output_path=root / "qfq.csv",
                status_path=root / "status.json",
                start_date="2026-06-25",
                end_date="2026-06-26",
                fetcher=fetcher,
            )
            frame = pd.read_csv(root / "qfq.csv", dtype={"stock_code": str})

            self.assertEqual(result["result"], "success")
            self.assertEqual(result["coverage_ratio"], 1.0)
            self.assertEqual(set(frame["adjust_flag"]), {"qfq"})
            self.assertEqual(set(frame["stock_code"]), {"300390", "600519"})

    def test_failed_refresh_preserves_previous_store(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            master_path = root / "master.csv"
            SecurityMaster([_record("300390")]).save(master_path, root / "master.json")
            output = root / "qfq.csv"
            output.write_text("sentinel\n", encoding="utf-8")
            before = output.read_bytes()

            result = run_sync(
                security_master_path=master_path,
                output_path=output,
                status_path=root / "status.json",
                start_date="2026-06-25",
                end_date="2026-06-26",
                fetcher=lambda *_args: (_ for _ in ()).throw(RuntimeError("timeout")),
            )

            self.assertEqual(result["result"], "failed_preserved")
            self.assertEqual(output.read_bytes(), before)

    def test_sample_refresh_cannot_claim_full_market_success(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            master_path = root / "master.csv"
            SecurityMaster([_record("300390"), _record("600519")]).save(master_path, root / "master.json")
            result = run_sync(
                security_master_path=master_path,
                output_path=root / "qfq.csv",
                status_path=root / "status.json",
                start_date="2026-06-25",
                end_date="2026-06-26",
                max_symbols=1,
                fetcher=lambda code, _start, end: [
                    {
                        "stock_code": code,
                        "date": end,
                        "open": 10,
                        "high": 11,
                        "low": 9,
                        "close": 10.5,
                        "volume": 100,
                        "amount": 1000,
                    }
                ],
            )

            self.assertEqual(result["result"], "sample_success")
            self.assertEqual(result["sample_coverage_ratio"], 1.0)
            self.assertEqual(result["coverage_ratio"], 0.5)


if __name__ == "__main__":
    unittest.main()
