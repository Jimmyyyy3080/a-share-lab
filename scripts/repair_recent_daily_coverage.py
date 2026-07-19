#!/usr/bin/env python3
"""Repair recent partial full-market daily cache coverage safely."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any, Callable, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from qq_bot.daily_coverage import coverage_threshold
from qq_bot.market_sync import MarketEODSync, load_stock_universe
from qq_bot.partition_ledger import scan_recent_partition_gaps


DEFAULT_STATUS_OUTPUT = Path("outputs/recent_daily_coverage_repair_status.json")
DEFAULT_BACKUP_DIR = Path("outputs/archive")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Repair recent full-market daily cache coverage.")
    parser.add_argument("--target-date", default="", help="Single target trade date, YYYY-MM-DD.")
    parser.add_argument("--date-from", default="", help="Inclusive start date for a repair range.")
    parser.add_argument("--date-to", default="", help="Inclusive end date for a repair range.")
    parser.add_argument("--dry-run", action="store_true", help="Probe sources and write status without merging cache rows.")
    parser.add_argument("--no-retry-missing", action="store_true", help="Disable fallback retry for missing symbols.")
    parser.add_argument("--max-retry", type=int, default=300, help="Maximum missing symbols sent to the fallback source per date.")
    parser.add_argument("--scan-recent-sessions", type=int, default=0, help="Scan and repair the latest N completed XSHG sessions.")
    parser.add_argument("--history-offset", type=int, default=30, help="Historical bars requested from the fallback source.")
    parser.add_argument("--batch-size", type=int, default=300, help="Historical fallback request batch size.")
    parser.add_argument("--backup-dir", default=str(DEFAULT_BACKUP_DIR), help="Directory for the pre-repair cache backup.")
    parser.add_argument("--status-output", default=str(DEFAULT_STATUS_OUTPUT), help="JSON status output path.")
    return parser.parse_args(argv)


def _parse_date(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d")


def _targets(args: argparse.Namespace) -> list[str]:
    if args.target_date:
        _parse_date(args.target_date)
        return [args.target_date]
    if args.date_from or args.date_to:
        if not args.date_from or not args.date_to:
            raise ValueError("--date-from and --date-to must be provided together.")
        start = _parse_date(args.date_from)
        end = _parse_date(args.date_to)
        if start > end:
            raise ValueError("--date-from must be earlier than or equal to --date-to.")
        dates: list[str] = []
        current = start
        while current <= end:
            dates.append(current.date().isoformat())
            current += timedelta(days=1)
        return dates
    return [""]


def _recent_completed_sessions(sync: Any, count: int) -> list[str]:
    calendar = sync.calendar_service
    latest = calendar.latest_completed_session(sync.now_fn())
    if latest is None:
        return []
    sessions = [latest]
    current = latest
    while len(sessions) < max(1, int(count)):
        previous = calendar.previous_session(current, include_current=False)
        if previous is None or previous >= current:
            break
        sessions.append(previous)
        current = previous
    return sorted(value.isoformat() for value in sessions)


def _repair_targets(args: argparse.Namespace, sync: Any) -> list[str]:
    if int(args.scan_recent_sessions or 0) <= 0:
        return _targets(args)
    sessions = _recent_completed_sessions(sync, int(args.scan_recent_sessions))
    universe = load_stock_universe(
        sync.cache_path,
        list(getattr(sync, "basic_paths", []) or []),
    )
    threshold = coverage_threshold(
        len(universe),
        min_coverage_ratio=float(getattr(sync, "min_coverage_ratio", 0.85)),
        min_coverage_count=int(getattr(sync, "min_coverage_count", 4500)),
    )
    ledger_path = getattr(sync, "ledger_path", None)
    return scan_recent_partition_gaps(
        sync.cache_path,
        sessions,
        threshold,
        ledger_path=ledger_path if ledger_path and Path(ledger_path).is_file() else None,
    )


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def _backup_cache(sync: Any, backup_dir: Path) -> str:
    cache_path = Path(getattr(sync, "cache_path", ""))
    if not cache_path.is_file() or not cache_path.stat().st_size:
        return ""
    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = backup_dir / f"{cache_path.stem}_before_recent_coverage_repair_{timestamp}{cache_path.suffix}"
    shutil.copy2(cache_path, backup)
    return str(backup)


def run_repair(
    args: argparse.Namespace,
    *,
    sync_factory: Callable[[], Any] = MarketEODSync.from_config,
) -> dict[str, Any]:
    sync = sync_factory()
    if int(args.scan_recent_sessions or 0) > 0:
        calendar = getattr(sync, "calendar_service", None)
        health_fn = getattr(calendar, "health", None)
        health = health_fn() if callable(health_fn) else {}
        if health.get("available") is False:
            payload = {
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "result": "failed",
                "reason": f"交易日历不可用：{health.get('reason') or 'unknown'}",
                "dry_run": bool(args.dry_run),
                "retry_missing": not bool(args.no_retry_missing),
                "max_retry_symbols": max(0, int(args.max_retry)),
                "scan_recent_sessions": max(0, int(args.scan_recent_sessions or 0)),
                "history_offset": max(5, int(args.history_offset or 5)),
                "batch_size": max(1, int(args.batch_size or 1)),
                "backup_path": "",
                "targets": [],
                "results": [],
                "calendar": health,
            }
            _atomic_write_json(Path(args.status_output), payload)
            return payload
    targets = _repair_targets(args, sync)
    backup_path = "" if args.dry_run else _backup_cache(sync, Path(args.backup_dir))
    results = []
    for target in targets:
        kwargs = {
            "target_date": target,
            "dry_run": bool(args.dry_run),
            "retry_missing": not bool(args.no_retry_missing),
            "max_retry_symbols": max(0, int(args.max_retry)),
        }
        if int(args.scan_recent_sessions or 0) > 0:
            kwargs.update(
                {
                    "historical_mode": True,
                    "history_offset": max(5, int(args.history_offset or 5)),
                    "batch_size": max(1, int(args.batch_size or 1)),
                }
            )
        results.append(sync.run(**kwargs))
    statuses = {str(result.get("result") or "unknown") for result in results}
    if len(results) == 1:
        result = str(results[0].get("result") or "unknown")
    elif "failed" in statuses:
        result = "failed"
    elif statuses <= {"success", "dry_run"}:
        result = "success" if "success" in statuses else "dry_run"
    else:
        result = "degraded"
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "result": result,
        "dry_run": bool(args.dry_run),
        "retry_missing": not bool(args.no_retry_missing),
        "max_retry_symbols": max(0, int(args.max_retry)),
        "scan_recent_sessions": max(0, int(args.scan_recent_sessions or 0)),
        "history_offset": max(5, int(args.history_offset or 5)),
        "batch_size": max(1, int(args.batch_size or 1)),
        "backup_path": backup_path,
        "targets": targets,
        "results": results,
    }
    _atomic_write_json(Path(args.status_output), payload)
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = run_repair(args)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 1 if payload.get("result") == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
