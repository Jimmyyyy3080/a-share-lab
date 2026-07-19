from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from qq_bot.market_sync import MarketEODSync, classify_missing_symbols
from qq_bot.data_trust import evaluate_data_trust
from qq_bot.security_master import SecurityMaster, SecurityRecord


def _record(
    code: str,
    *,
    listing_status: str = "listed",
    trading_status: str = "active",
    former_codes: tuple[str, ...] = (),
    list_date: str = "",
    delist_date: str = "",
) -> SecurityRecord:
    exchange = "XSHG" if code.startswith("6") else "XSHE"
    return SecurityRecord(
        security_id=f"{exchange}:{former_codes[0] if former_codes else code}",
        code=code,
        name=f"示例{code}",
        exchange=exchange,
        listing_status=listing_status,
        trading_status=trading_status,
        list_date=list_date or ("2020-01-01" if listing_status != "pre_listing" else "2026-07-01"),
        delist_date=delist_date or ("2025-12-31" if listing_status == "delisted" else ""),
        aliases=(),
        former_codes=former_codes,
        source="fixture",
        source_updated_at="2026-06-26T18:00:00+08:00",
        quality_flags=("code_changed",) if former_codes else (),
    )


class MarketSyncSecurityStatusTest(unittest.TestCase):
    def test_classifies_known_and_unexplained_missing_symbols(self) -> None:
        master = SecurityMaster(
            [
                _record("600001", trading_status="suspended"),
                _record("000002", listing_status="pre_listing", trading_status="not_trading"),
                _record("600003", listing_status="delisted", trading_status="not_trading"),
                _record("001004", former_codes=("000004",)),
                _record("300005"),
                _record("301006", list_date="2026-07-01"),
                _record("600007", listing_status="delisted", delist_date="2026-07-10"),
            ]
        )

        result = classify_missing_symbols(
            ["600001", "000002", "600003", "000004", "300005", "301006", "600007"],
            master,
            target_date="2026-06-26",
            previous_close_dates={"600001": "2026-06-25"},
        )

        self.assertEqual(result["suspended"][0]["previous_close_date"], "2026-06-25")
        self.assertEqual(result["not_listed_or_delisted_count"], 3)
        self.assertEqual(result["pre_listing_count"], 2)
        self.assertEqual(result["delisted_count"], 1)
        self.assertEqual(result["code_transition"][0]["current_code"], "001004")
        self.assertEqual(result["unexplained_missing"], ["300005", "600007"])
        self.assertEqual(result["unknown_count"], 2)
        self.assertEqual(result["source_failure_count"], 0)
        self.assertEqual(result["explained_missing_count"], 5)

    def test_historical_gap_between_two_bars_is_classified_as_no_trade(self) -> None:
        class Mootdx:
            def daily_bars(self, codes, offset=5):
                return {
                    "300005": [
                        {"stock_code": "300005", "date": "2026-06-26", "open": 10, "high": 11, "low": 9, "close": 10.5, "volume": 100, "amount": 1000},
                    ],
                    "600001": [
                        {"stock_code": "600001", "date": "2026-06-25", "open": 8, "high": 8, "low": 8, "close": 8, "volume": 100, "amount": 800},
                        {"stock_code": "600001", "date": "2026-06-29", "open": 8, "high": 8, "low": 8, "close": 8, "volume": 100, "amount": 800},
                    ],
                    "600007": [],
                }

        class BaoStock:
            requested = []

            def daily_bars(self, codes, target_date):
                self.requested.extend(codes)
                return {
                    "600007": [
                        {"stock_code": "600007", "date": target_date, "open": 7, "high": 7.5, "low": 6.8, "close": 7.2, "volume": 100, "amount": 720},
                    ]
                }

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "prices.csv"
            pd.DataFrame(
                [{"stock_code": code, "date": "2026-06-25", "open": 8, "high": 8, "low": 8, "close": 8, "volume": 1, "amount": 1} for code in ("300005", "600001", "600007")]
            ).to_csv(cache, index=False)
            master_path = root / "security_master.csv"
            SecurityMaster([_record("300005"), _record("600001"), _record("600007")]).save(master_path, root / "master_status.json")
            baostock = BaoStock()
            service = MarketEODSync(
                cache_path=cache,
                status_path=root / "sync.json",
                lock_path=root / "sync.lock",
                security_master_path=master_path,
                tencent=object(),
                mootdx=Mootdx(),
                baostock=baostock,
                min_coverage_ratio=1.0,
                min_coverage_count=3,
                now_fn=lambda: datetime(2026, 6, 30, 16, 0),
            )

            result = service.run(
                target_date="2026-06-26",
                historical_mode=True,
                max_retry_symbols=3,
            )

        self.assertTrue(result["coverage_ok"])
        self.assertEqual(result["suspended_count"], 1)
        self.assertEqual(result["unexplained_missing_count"], 0)
        self.assertEqual(result["baostock_fill_count"], 1)
        self.assertEqual(baostock.requested, ["600007"])

    def test_market_sync_reports_explained_gaps_without_fabricating_rows(self) -> None:
        class Tencent:
            def quote(self, _codes):
                return [
                    {
                        "code": "300005",
                        "open": 10,
                        "high": 11,
                        "low": 9,
                        "price": 10.5,
                        "volume": 100,
                        "amount": 1000,
                        "latest_quote_time": "2026-06-26 15:00:00",
                    }
                ]

        class Mootdx:
            def daily_bars(self, _codes, offset=5):
                return {}

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "prices.csv"
            pd.DataFrame(
                [
                    {"stock_code": "600001", "date": "2026-06-25", "open": 8, "high": 8, "low": 8, "close": 8, "volume": 1, "amount": 1},
                    {"stock_code": "300005", "date": "2026-06-25", "open": 10, "high": 10, "low": 10, "close": 10, "volume": 1, "amount": 1},
                ]
            ).to_csv(cache, index=False)
            master_path = root / "security_master.csv"
            SecurityMaster([_record("600001", trading_status="suspended"), _record("300005")]).save(
                master_path, root / "master_status.json"
            )
            service = MarketEODSync(
                cache_path=cache,
                status_path=root / "sync.json",
                lock_path=root / "sync.lock",
                security_master_path=master_path,
                tencent=Tencent(),
                mootdx=Mootdx(),
                min_coverage_ratio=1.0,
                min_coverage_count=2,
                now_fn=lambda: datetime(2026, 6, 26, 16, 0),
            )

            result = service.run(target_date="2026-06-26")
            written = pd.read_csv(cache, dtype={"stock_code": str})

            self.assertEqual(result["result"], "success")
            self.assertEqual(result["explained_missing_count"], 1)
            self.assertEqual(result["unexplained_missing_count"], 0)
            self.assertEqual(result["eligible_universe_count"], 1)
            self.assertFalse(((written["stock_code"] == "600001") & (written["date"] == "2026-06-26")).any())

    def test_data_trust_surfaces_explained_and_unexplained_gap_counts(self) -> None:
        class Calendar:
            def latest_completed_session(self, _now):
                return date(2026, 6, 26)

            def session_state(self, _now):
                return "closed"

            def health(self):
                return {"status": "ok"}

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "prices.csv"
            cache.write_text(
                "stock_code,date,open,high,low,close,volume,amount\n"
                "300005,2026-06-26,10,11,9,10.5,100,1000\n",
                encoding="utf-8",
            )
            freshness = root / "freshness.json"
            freshness.write_text(
                json.dumps(
                    {
                        "full_market_cache": {
                            "path": str(cache),
                            "row_count": 1,
                            "stock_count": 1,
                            "latest_trade_date": "2026-06-26",
                        }
                    }
                ),
                encoding="utf-8",
            )
            sync = root / "sync.json"
            sync.write_text(
                json.dumps(
                    {
                        "target_date": "2026-06-26",
                        "result": "success",
                        "explained_missing_count": 3,
                        "unexplained_missing_count": 1,
                    }
                ),
                encoding="utf-8",
            )
            artifact = root / "signals.csv"
            artifact.write_text("stock_code,data_date\n300005,2026-06-26\n", encoding="utf-8")

            trust = evaluate_data_trust(
                cache_path=cache,
                freshness_path=freshness,
                sync_status_path=sync,
                critical_artifacts=[artifact],
                now=datetime(2026, 6, 26, 18, 0),
                min_coverage_count=1,
                calendar_service=Calendar(),
            )

            self.assertEqual(trust["daily_cache"]["explained_missing_count"], 3)
            self.assertEqual(trust["daily_cache"]["unexplained_missing_count"], 1)
            self.assertEqual(trust["daily_cache"]["suspended_count"], 0)
            self.assertEqual(trust["daily_cache"]["unknown_count"], 1)


if __name__ == "__main__":
    unittest.main()
