from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from qq_bot.data_trust import evaluate_data_trust


class Calendar:
    def latest_completed_session(self, _now):
        return date(2026, 7, 8)

    def session_state(self, _now):
        return "closed"

    def health(self):
        return {"status": "ok"}


def _write_cache(path: Path) -> None:
    rows: list[dict[str, object]] = []
    for idx in range(1, 10):
        rows.append(
            {
                "stock_code": f"{idx:06d}",
                "date": "2026-07-02",
                "open": 10,
                "high": 11,
                "low": 9,
                "close": 10.5,
                "volume": 100,
                "amount": 1000,
                "adjust_flag": "unadjusted",
                "source": "fixture",
                "updated_at": "2026-07-02 16:00:00",
            }
        )
    for idx in range(1, 5):
        rows.append(
            {
                "stock_code": f"{idx:06d}",
                "date": "2026-07-08",
                "open": 11,
                "high": 12,
                "low": 10,
                "close": 11.5,
                "volume": 200,
                "amount": 2000,
                "adjust_flag": "unadjusted",
                "source": "fixture",
                "updated_at": "2026-07-08 16:00:00",
            }
        )
    # Ensure the universe is 10 symbols while the trusted day only covers 9.
    rows.append(
        {
            "stock_code": "000010",
            "date": "2026-07-01",
            "open": 8,
            "high": 9,
            "low": 7,
            "close": 8.5,
            "volume": 50,
            "amount": 500,
            "adjust_flag": "unadjusted",
            "source": "fixture",
            "updated_at": "2026-07-01 16:00:00",
        }
    )
    pd.DataFrame(rows).to_csv(path, index=False)


class RecentDailyCoverageRepairTest(unittest.TestCase):
    def test_scan_recent_sessions_fails_closed_when_calendar_is_unavailable(self) -> None:
        from scripts.repair_recent_daily_coverage import parse_args, run_repair

        class UnavailableCalendar:
            def health(self):
                return {"available": False, "reason": "exchange_calendars missing"}

            def latest_completed_session(self, _now):
                return None

        class FakeSync:
            calendar_service = UnavailableCalendar()
            now_fn = staticmethod(lambda: datetime(2026, 7, 15, 21, 0))

        with TemporaryDirectory() as tmp:
            status_path = Path(tmp) / "status.json"
            args = parse_args(
                [
                    "--scan-recent-sessions",
                    "10",
                    "--status-output",
                    str(status_path),
                ]
            )

            payload = run_repair(args, sync_factory=FakeSync)
            written = json.loads(status_path.read_text(encoding="utf-8"))

        self.assertEqual(payload["result"], "failed")
        self.assertIn("交易日历", payload["reason"])
        self.assertEqual(written["result"], "failed")
        self.assertEqual(payload["targets"], [])

    def test_scan_recent_sessions_selects_only_incomplete_exchange_dates(self) -> None:
        from scripts.repair_recent_daily_coverage import parse_args, run_repair

        class Calendar:
            sessions = [
                date(2026, 7, 6),
                date(2026, 7, 7),
                date(2026, 7, 8),
                date(2026, 7, 9),
                date(2026, 7, 10),
            ]

            def latest_completed_session(self, _now):
                return self.sessions[-1]

            def previous_session(self, value, include_current=False):
                current = value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
                prior = [item for item in self.sessions if item < current or (include_current and item <= current)]
                return prior[-1] if prior else None

        class FakeSync:
            def __init__(self, cache_path: Path) -> None:
                self.cache_path = cache_path
                self.ledger_path = Path("")
                self.calendar_service = Calendar()
                self.min_coverage_count = 8
                self.min_coverage_ratio = 0.8
                self.now_fn = lambda: datetime(2026, 7, 11, 12, 0)
                self.calls: list[dict[str, object]] = []

            def run(self, **kwargs):
                self.calls.append(dict(kwargs))
                return {
                    "target_date": kwargs["target_date"],
                    "result": "dry_run",
                    "coverage_ok": False,
                }

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "prices.csv"
            rows = []
            for trade_date, count in {
                "2026-07-06": 4,
                "2026-07-07": 9,
                "2026-07-08": 3,
                "2026-07-09": 9,
                "2026-07-10": 9,
            }.items():
                rows.extend(
                    {"stock_code": f"{value:06d}", "date": trade_date}
                    for value in range(1, count + 1)
                )
            pd.DataFrame(rows).to_csv(cache, index=False)
            fake = FakeSync(cache)
            args = parse_args(
                [
                    "--scan-recent-sessions",
                    "5",
                    "--dry-run",
                    "--status-output",
                    str(root / "status.json"),
                ]
            )

            payload = run_repair(args, sync_factory=lambda: fake)

        self.assertEqual(payload["targets"], ["2026-07-06", "2026-07-08"])
        self.assertEqual([call["target_date"] for call in fake.calls], payload["targets"])
        self.assertTrue(all(call["historical_mode"] for call in fake.calls))

    def test_coverage_summary_separates_partial_latest_and_trusted_effective_date(self) -> None:
        from qq_bot.daily_coverage import build_daily_coverage_summary

        summary = build_daily_coverage_summary(
            {
                "status": "ok",
                "stock_count": 10,
                "coverage": [
                    {"date": "2026-07-08", "stock_count": 4},
                    {"date": "2026-07-02", "stock_count": 9},
                ],
            },
            expected_trade_date="2026-07-08",
            min_coverage_ratio=0.8,
            min_coverage_count=8,
        )

        self.assertEqual(summary["latest_cache_date"], "2026-07-08")
        self.assertTrue(summary["latest_cache_is_partial"])
        self.assertEqual(summary["trusted_effective_date"], "2026-07-02")
        self.assertEqual(summary["coverage_threshold"], 8)
        self.assertEqual(summary["recommended_action"], "repair_recent_daily_coverage")
        self.assertIn("最新缓存日 2026-07-08 覆盖不完整", summary["user_summary"])

    def test_data_trust_exposes_report_safe_daily_coverage_contract(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "prices.csv"
            _write_cache(cache)
            freshness = root / "freshness.json"
            freshness.write_text(
                json.dumps(
                    {
                        "full_market_cache": {
                            "path": str(cache),
                            "row_count": 14,
                            "stock_count": 10,
                            "latest_trade_date": "2026-07-08",
                        }
                    }
                ),
                encoding="utf-8",
            )
            sync = root / "sync.json"
            sync.write_text(
                json.dumps(
                    {
                        "target_date": "2026-07-08",
                        "result": "degraded",
                        "explained_missing_count": 1,
                        "unexplained_missing_count": 0,
                    }
                ),
                encoding="utf-8",
            )
            artifact = root / "signals.csv"
            artifact.write_text("stock_code,data_date\n000001,2026-07-02\n", encoding="utf-8")

            trust = evaluate_data_trust(
                cache_path=cache,
                freshness_path=freshness,
                sync_status_path=sync,
                critical_artifacts=[artifact],
                now=datetime(2026, 7, 8, 18, 0),
                min_coverage_ratio=0.8,
                min_coverage_count=8,
                calendar_service=Calendar(),
            )

        daily = trust["daily_cache"]
        self.assertEqual(trust["latest_trade_date"], "2026-07-02")
        self.assertEqual(daily["effective_trade_date"], "2026-07-02")
        self.assertEqual(daily["latest_cache_date"], "2026-07-08")
        self.assertTrue(daily["latest_cache_is_partial"])
        self.assertEqual(daily["latest_cache_stock_count"], 4)
        self.assertEqual(daily["trusted_effective_count"], 9)
        self.assertEqual(daily["recommended_action"], "repair_recent_daily_coverage")
        self.assertIn("最新缓存日 2026-07-08 覆盖不完整", daily["reason"])

    def test_repair_script_dry_run_writes_status_without_merging_cache(self) -> None:
        from scripts.repair_recent_daily_coverage import parse_args, run_repair

        class FakeSync:
            def __init__(self) -> None:
                self.calls: list[dict[str, object]] = []

            def run(
                self,
                *,
                target_date: str = "",
                dry_run: bool = False,
                retry_missing: bool = True,
                max_retry_symbols: int = 300,
            ):
                self.calls.append(
                    {
                        "target_date": target_date,
                        "dry_run": dry_run,
                        "retry_missing": retry_missing,
                        "max_retry_symbols": max_retry_symbols,
                    }
                )
                return {
                    "target_date": target_date,
                    "result": "dry_run",
                    "final_count": 4,
                    "coverage_ok": False,
                }

        with TemporaryDirectory() as tmp:
            status_path = Path(tmp) / "repair_status.json"
            fake = FakeSync()
            args = parse_args(
                [
                    "--target-date",
                    "2026-07-08",
                    "--dry-run",
                    "--status-output",
                    str(status_path),
                ]
            )

            payload = run_repair(args, sync_factory=lambda: fake)
            written_status = json.loads(status_path.read_text(encoding="utf-8"))

        self.assertEqual(
            fake.calls,
            [
                {
                    "target_date": "2026-07-08",
                    "dry_run": True,
                    "retry_missing": True,
                    "max_retry_symbols": 300,
                }
            ],
        )
        self.assertEqual(payload["result"], "dry_run")
        self.assertEqual(payload["targets"], ["2026-07-08"])
        self.assertEqual(written_status["targets"], ["2026-07-08"])

    def test_repair_script_backs_up_cache_before_real_merge(self) -> None:
        from scripts.repair_recent_daily_coverage import parse_args, run_repair

        class FakeSync:
            def __init__(self, cache_path: Path) -> None:
                self.cache_path = cache_path
                self.calls: list[dict[str, object]] = []

            def run(self, **kwargs):
                self.calls.append(dict(kwargs))
                self.cache_path.write_text("changed\n", encoding="utf-8")
                return {"target_date": kwargs["target_date"], "result": "success", "coverage_ok": True}

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "prices.csv"
            cache.write_text("original\n", encoding="utf-8")
            backup_dir = root / "archive"
            fake = FakeSync(cache)
            args = parse_args(
                [
                    "--target-date",
                    "2026-07-08",
                    "--backup-dir",
                    str(backup_dir),
                    "--status-output",
                    str(root / "status.json"),
                ]
            )

            payload = run_repair(args, sync_factory=lambda: fake)
            backup_path = Path(payload["backup_path"])
            backup_content = backup_path.read_text(encoding="utf-8")

        self.assertTrue(str(backup_path).startswith(str(backup_dir)))
        self.assertEqual(backup_content, "original\n")

    def test_market_sync_limits_mootdx_retry_batch(self) -> None:
        from qq_bot.market_sync import MarketEODSync

        class Tencent:
            def quote(self, _codes):
                return []

        class Mootdx:
            def __init__(self) -> None:
                self.requested: list[str] = []

            def daily_bars(self, codes, offset=5):
                self.requested = list(codes)
                return {}

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "prices.csv"
            pd.DataFrame(
                [
                    {"stock_code": f"{idx:06d}", "date": "2026-07-07", "close": 10}
                    for idx in range(1, 7)
                ]
            ).to_csv(cache, index=False)
            mootdx = Mootdx()
            result = MarketEODSync(
                cache_path=cache,
                status_path=root / "sync.json",
                lock_path=root / "sync.lock",
                tencent=Tencent(),
                mootdx=mootdx,
            ).run(target_date="2026-07-08", dry_run=True, max_retry_symbols=2)

        self.assertEqual(mootdx.requested, ["000001", "000002"])
        self.assertEqual(result["mootdx_retry_requested_count"], 2)
        self.assertEqual(result["mootdx_retry_skipped_count"], 4)

    def test_baostock_rebuild_missing_only_keeps_existing_target_rows_until_merge(self) -> None:
        from unittest.mock import patch
        import scripts.rebuild_target_date_baostock as rebuild

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache_path = root / "prices.csv"
            frame = pd.DataFrame(
                [
                    {"stock_code": "000001", "date": "2026-07-08", "close": 10},
                    {"stock_code": "000001", "date": "2026-07-09", "close": 11},
                    {"stock_code": "000002", "date": "2026-07-08", "close": 20},
                ]
            )
            frame.to_csv(cache_path, index=False)
            original = cache_path.read_bytes()

            with (
                patch.object(rebuild, "PRICE_CACHE_CSV", cache_path),
                patch.object(rebuild, "ARCHIVE_DIR", root / "archive"),
                patch.object(rebuild, "PROGRESS_CSV", root / "progress.csv"),
                patch.object(rebuild, "STAGING_CSV", root / "staging.csv"),
            ):
                selected = rebuild.select_rebuild_codes(
                    frame,
                    ["000001", "000002"],
                    "2026-07-09",
                    missing_only=True,
                )
                clean, backup, before = rebuild.prepare_target_date_rebuild(
                    frame,
                    "2026-07-09",
                    resume=False,
                    preserve_existing_target=True,
                )

            self.assertEqual(selected, ["000002"])
            self.assertEqual(before, 1)
            self.assertTrue(backup)
            self.assertEqual(cache_path.read_bytes(), original)
            self.assertEqual(int((clean["date"].astype(str) == "2026-07-09").sum()), 1)

    def test_baostock_rebuild_parser_supports_missing_only(self) -> None:
        import scripts.rebuild_target_date_baostock as rebuild

        args = rebuild.parse_args(["--target-date", "2026-07-09", "--missing-only"])

        self.assertTrue(args.missing_only)

    def test_baostock_rebuild_state_files_are_isolated_by_target_date(self) -> None:
        import scripts.rebuild_target_date_baostock as rebuild

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = rebuild.configure_target_state("2026-07-10", output_dir=root, migrate_legacy=False)

        self.assertEqual(paths["progress"].name, "rebuild_target_date_20260710_progress.csv")
        self.assertEqual(paths["staging"].name, "rebuild_target_date_20260710_rows.csv")

    def test_frontend_data_status_hides_backend_source_names(self) -> None:
        from qq_bot.response_templates import format_data_trust_status

        text = format_data_trust_status(
            {
                "status": "stale",
                "latest_trade_date": "2026-07-02",
                "sources": ["full_market_recent_price_cache", "market_sync_status", "data_freshness"],
                "daily_cache": {
                    "status": "stale",
                    "effective_trade_date": "2026-07-02",
                    "latest_cache_date": "2026-07-08",
                    "latest_cache_stock_count": 4,
                    "stock_count": 10,
                    "latest_cache_is_partial": True,
                    "coverage_count": 9,
                    "coverage_ratio": 0.9,
                    "recommended_action": "repair_recent_daily_coverage",
                    "reason": "日线基础截至 2026-07-02；最新缓存日 2026-07-08 覆盖不完整 (4/10)，暂不作为正式日线。",
                },
                "report": {"status": "stale", "reason": "日线基础截至 2026-07-02。"},
            }
        )

        self.assertIn("可信日线：2026-07-02", text)
        self.assertIn("最新缓存：2026-07-08 覆盖不完整", text)
        self.assertIn("建议动作：修复最近日线覆盖", text)
        self.assertNotIn("full_market_recent_price_cache", text)
        self.assertNotIn("market_sync_status", text)
        self.assertNotIn("data_freshness", text)


if __name__ == "__main__":
    unittest.main()
