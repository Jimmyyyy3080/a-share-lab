from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest

import pandas as pd


class MarketSyncHelpersTest(unittest.TestCase):
    def test_universe_combines_cache_and_basic_metadata(self) -> None:
        from qq_bot.market_sync import load_stock_universe

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache.csv"
            basic = root / "basic.csv"
            cache.write_text("stock_code,date,close\n000001,2026-06-25,10\n600519,2026-06-25,1500\n", encoding="utf-8")
            basic.write_text("stock_code,stock_name\n300390,天华新能\nbad,无效\n", encoding="utf-8")

            universe = load_stock_universe(cache, [basic])

        self.assertEqual(universe, ["000001", "300390", "600519"])

    def test_target_date_skips_weekend_without_explicit_override(self) -> None:
        from qq_bot.market_sync import resolve_target_date

        self.assertEqual(resolve_target_date(datetime(2026, 6, 26, 16, 0)), "2026-06-26")
        self.assertEqual(resolve_target_date(datetime(2026, 6, 27, 16, 0)), "")
        self.assertEqual(resolve_target_date(datetime(2026, 6, 27, 16, 0), explicit="2026-06-26"), "2026-06-26")

    def test_snapshot_validation_rejects_wrong_date_and_invalid_ohlc(self) -> None:
        from qq_bot.market_sync import quote_to_daily_row

        valid, reason = quote_to_daily_row(
            {
                "code": "300390",
                "open": 10.0,
                "high": 11.0,
                "low": 9.5,
                "price": 10.5,
                "volume": 100,
                "amount": 1000,
                "latest_quote_time": "2026-06-26 15:00:00",
                "source": "a-stock-data/tencent",
            },
            "2026-06-26",
        )
        invalid, invalid_reason = quote_to_daily_row(
            {
                "code": "300390",
                "open": 12.0,
                "high": 11.0,
                "low": 9.5,
                "price": 10.5,
                "latest_quote_time": "2026-06-25 15:00:00",
            },
            "2026-06-26",
        )

        self.assertEqual(reason, "")
        self.assertEqual(valid["date"], "2026-06-26")
        self.assertEqual(valid["adjust_flag"], "unadjusted")
        self.assertIsNone(invalid)
        self.assertIn("date", invalid_reason)


class MarketEODSyncTest(unittest.TestCase):
    def test_historical_mode_skips_current_quotes_and_batches_all_missing_symbols(self) -> None:
        from qq_bot.market_sync import MarketEODSync

        class Tencent:
            def __init__(self) -> None:
                self.calls = 0

            def quote(self, _codes):
                self.calls += 1
                return []

        class Mootdx:
            def __init__(self) -> None:
                self.requested: list[str] = []
                self.offsets: list[int] = []

            def daily_bars(self, codes, offset=5):
                self.requested.extend(codes)
                self.offsets.append(offset)
                return {}

        class Calendar:
            def health(self):
                return {"status": "ok"}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "prices.csv"
            pd.DataFrame(
                [
                    {
                        "stock_code": f"{value:06d}",
                        "date": "2026-07-03",
                        "open": 10,
                        "high": 11,
                        "low": 9,
                        "close": 10.5,
                        "volume": 100,
                        "amount": 1000,
                        "adjust_flag": "unadjusted",
                        "source": "fixture",
                        "updated_at": "2026-07-03 16:00:00",
                    }
                    for value in range(1, 701)
                ]
            ).to_csv(cache, index=False)
            tencent = Tencent()
            mootdx = Mootdx()
            sync = MarketEODSync(
                cache_path=cache,
                status_path=root / "sync.json",
                lock_path=root / "sync.lock",
                tencent=tencent,
                mootdx=mootdx,
                min_coverage_ratio=1.0,
                min_coverage_count=700,
                now_fn=lambda: datetime(2026, 7, 12, 12, 0),
                calendar_service=Calendar(),
            )

            result = sync.run(
                target_date="2026-07-06",
                dry_run=True,
                historical_mode=True,
                history_offset=30,
                batch_size=300,
                max_retry_symbols=700,
            )

        self.assertEqual(tencent.calls, 0)
        self.assertEqual(len(mootdx.requested), 700)
        self.assertEqual(len(set(mootdx.requested)), 700)
        self.assertEqual(mootdx.offsets, [30, 30, 30])
        self.assertEqual(result["mootdx_retry_batch_count"], 3)
    def test_incomplete_target_partition_does_not_enter_production_cache(self) -> None:
        from qq_bot.market_sync import MarketEODSync

        class Tencent:
            def quote(self, _codes):
                return [
                    {
                        "code": "000001",
                        "open": 11,
                        "high": 12,
                        "low": 10,
                        "price": 11.5,
                        "volume": 200,
                        "amount": 2300,
                        "latest_quote_time": "2026-07-08 15:00:00",
                        "source": "fixture",
                    }
                ]

        class Mootdx:
            def daily_bars(self, _codes, offset=5):
                return {}

        class Calendar:
            def health(self):
                return {"status": "ok"}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "prices.csv"
            pd.DataFrame(
                [
                    {
                        "stock_code": code,
                        "date": "2026-07-07",
                        "open": 10,
                        "high": 11,
                        "low": 9,
                        "close": 10.5,
                        "volume": 100,
                        "amount": 1000,
                        "adjust_flag": "unadjusted",
                        "source": "fixture",
                        "updated_at": "2026-07-07 16:00:00",
                    }
                    for code in ("000001", "000002")
                ]
            ).to_csv(cache, index=False)
            sync = MarketEODSync(
                cache_path=cache,
                status_path=root / "sync.json",
                lock_path=root / "sync.lock",
                ledger_path=root / "ledger.json",
                tencent=Tencent(),
                mootdx=Mootdx(),
                min_coverage_ratio=1.0,
                min_coverage_count=2,
                now_fn=lambda: datetime(2026, 7, 8, 16, 0),
                calendar_service=Calendar(),
            )

            result = sync.run(target_date="2026-07-08", retry_missing=False)
            written = pd.read_csv(cache, dtype={"stock_code": str})

        self.assertEqual(result["result"], "degraded")
        self.assertEqual(result["unexplained_missing_count"], 1)
        self.assertNotIn("2026-07-08", set(written["date"].astype(str)))

    def _paths(self, root: Path) -> tuple[Path, Path, Path]:
        cache = root / "full_market_recent_price_cache.csv"
        status = root / "market_sync_status.json"
        lock = root / "market_sync.lock"
        cache.write_text(
            "stock_code,date,open,high,low,close,volume,amount,adjust_flag,source,updated_at\n"
            "300390,2026-06-25,9,10,8,9.5,90,900,unadjusted,old,2026-06-25 16:00:00\n"
            "600519,2026-06-25,1400,1510,1390,1500,80,8000,unadjusted,old,2026-06-25 16:00:00\n",
            encoding="utf-8",
        )
        return cache, status, lock

    def test_sync_fills_gaps_and_is_idempotent(self) -> None:
        from qq_bot.market_sync import MarketEODSync

        class Tencent:
            def quote(self, codes: list[str]) -> list[dict]:
                return [
                    {
                        "code": "300390",
                        "open": 10.0,
                        "high": 11.0,
                        "low": 9.5,
                        "price": 10.5,
                        "volume": 100,
                        "amount": 1000,
                        "latest_quote_time": "2026-06-26 15:00:00",
                        "source": "a-stock-data/tencent",
                    }
                ]

        class Mootdx:
            def daily_bars(self, codes: list[str], offset: int = 5) -> dict:
                self.requested = codes
                return {
                    "600519": [
                        {
                            "stock_code": "600519",
                            "date": "2026-06-26",
                            "open": 1500,
                            "high": 1520,
                            "low": 1490,
                            "close": 1510,
                            "volume": 88,
                            "amount": 9000,
                            "source": "a-stock-data/mootdx",
                        }
                    ]
                }

        with tempfile.TemporaryDirectory() as tmp:
            cache, status, lock = self._paths(Path(tmp))
            mootdx = Mootdx()
            sync = MarketEODSync(
                cache_path=cache,
                status_path=status,
                lock_path=lock,
                tencent=Tencent(),
                mootdx=mootdx,
                min_coverage_count=2,
                min_coverage_ratio=1.0,
            )

            first = sync.run(target_date="2026-06-26")
            second = sync.run(target_date="2026-06-26")
            frame = pd.read_csv(cache, dtype={"stock_code": str})

        self.assertEqual(mootdx.requested, ["600519"])
        self.assertEqual(first["result"], "success")
        self.assertEqual(second["result"], "success")
        self.assertEqual(len(frame), 4)
        self.assertEqual(int((frame["date"] == "2026-06-26").sum()), 2)
        self.assertEqual(first["tencent_count"], 1)
        self.assertEqual(first["mootdx_fill_count"], 1)
        self.assertEqual(first["missing_count"], 0)

    def test_existing_valid_target_row_is_used_after_live_sources_miss(self) -> None:
        from qq_bot.market_sync import MarketEODSync

        class EmptyTencent:
            def quote(self, codes: list[str]) -> list[dict]:
                return []

        class EmptyMootdx:
            def daily_bars(self, codes: list[str], offset: int = 5) -> dict:
                return {}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache, status, lock = self._paths(root)
            with cache.open("a", encoding="utf-8") as handle:
                handle.write(
                    "300390,2026-06-26,10,11,9.5,10.5,100,1000,unadjusted,baostock,2026-06-27 10:00:00\n"
                )
            sync = MarketEODSync(
                cache_path=cache,
                status_path=status,
                lock_path=lock,
                tencent=EmptyTencent(),
                mootdx=EmptyMootdx(),
                min_coverage_count=1,
                min_coverage_ratio=0.5,
            )

            result = sync.run(target_date="2026-06-26")

        self.assertEqual(result["result"], "degraded")
        self.assertEqual(result["existing_cache_fill_count"], 1)
        self.assertNotIn("300390", result["unexplained_missing"])

    def test_invalid_target_cache_row_cannot_close_source_gap(self) -> None:
        from qq_bot.market_sync import MarketEODSync

        class EmptyTencent:
            def quote(self, codes: list[str]) -> list[dict]:
                return []

        class EmptyMootdx:
            def daily_bars(self, codes: list[str], offset: int = 5) -> dict:
                return {}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache, status, lock = self._paths(root)
            with cache.open("a", encoding="utf-8") as handle:
                handle.write(
                    "300390,2026-06-26,12,11,9.5,10.5,100,1000,unadjusted,broken,2026-06-27 10:00:00\n"
                )
            sync = MarketEODSync(
                cache_path=cache,
                status_path=status,
                lock_path=lock,
                tencent=EmptyTencent(),
                mootdx=EmptyMootdx(),
                min_coverage_count=1,
                min_coverage_ratio=0.5,
            )

            result = sync.run(target_date="2026-06-26")

        self.assertEqual(result["existing_cache_fill_count"], 0)
        self.assertIn("300390", result["unexplained_missing"])

    def test_zero_volume_missing_ohlc_quote_is_classified_as_no_trade(self) -> None:
        from qq_bot.market_sync import MarketEODSync

        class Tencent:
            def quote(self, codes: list[str]) -> list[dict]:
                return [
                    {
                        "code": "300390",
                        "open": 10,
                        "high": 11,
                        "low": 9,
                        "price": 10.5,
                        "volume": 100,
                        "amount": 1000,
                        "latest_quote_time": "2026-06-26 15:00:00",
                    },
                    {
                        "code": "600519",
                        "open": None,
                        "high": None,
                        "low": None,
                        "price": 1500,
                        "volume": 0,
                        "amount": 0,
                        "latest_quote_time": "2026-06-26 15:00:00",
                    },
                ]

        class EmptyMootdx:
            def daily_bars(self, codes: list[str], offset: int = 5) -> dict:
                return {}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache, status, lock = self._paths(root)
            sync = MarketEODSync(
                cache_path=cache,
                status_path=status,
                lock_path=lock,
                tencent=Tencent(),
                mootdx=EmptyMootdx(),
                min_coverage_count=2,
                min_coverage_ratio=1.0,
            )

            result = sync.run(target_date="2026-06-26")

        self.assertEqual(result["result"], "success")
        self.assertEqual(result["suspended_count"], 1)
        self.assertEqual(result["suspended"][0]["code"], "600519")
        self.assertEqual(result["unexplained_missing_count"], 0)

    def test_dry_run_and_write_failure_preserve_original_cache(self) -> None:
        from qq_bot.market_sync import MarketEODSync

        class Tencent:
            def quote(self, codes: list[str]) -> list[dict]:
                return []

        class Mootdx:
            def daily_bars(self, codes: list[str], offset: int = 5) -> dict:
                return {}

        with tempfile.TemporaryDirectory() as tmp:
            cache, status, lock = self._paths(Path(tmp))
            original = cache.read_bytes()
            sync = MarketEODSync(cache_path=cache, status_path=status, lock_path=lock, tencent=Tencent(), mootdx=Mootdx())

            dry = sync.run(target_date="2026-06-26", dry_run=True)
            failed = sync.run(target_date="2026-06-26")

            self.assertEqual(cache.read_bytes(), original)
            self.assertEqual(dry["result"], "dry_run")
            self.assertEqual(failed["result"], "failed")
            self.assertEqual(json.loads(status.read_text())["result"], "failed")

    def test_non_trading_day_is_skipped(self) -> None:
        from qq_bot.market_sync import MarketEODSync

        with tempfile.TemporaryDirectory() as tmp:
            cache, status, lock = self._paths(Path(tmp))
            sync = MarketEODSync(
                cache_path=cache,
                status_path=status,
                lock_path=lock,
                now_fn=lambda: datetime(2026, 6, 27, 16, 0),
            )

            result = sync.run()

        self.assertEqual(result["result"], "skipped_non_trading_day")

    def test_cli_parser_supports_operational_flags(self) -> None:
        from scripts.sync_market_eod import build_parser

        args = build_parser().parse_args(["--dry-run", "--target-date", "2026-06-26", "--no-retry-missing"])

        self.assertTrue(args.dry_run)
        self.assertEqual(args.target_date, "2026-06-26")
        self.assertFalse(args.retry_missing)


if __name__ == "__main__":
    unittest.main()
