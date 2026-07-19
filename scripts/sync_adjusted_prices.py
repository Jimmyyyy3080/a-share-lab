#!/usr/bin/env python3
"""Build a separate Baostock QFQ store for factors and research."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any, Callable

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from qq_bot.adjusted_prices import PRICE_COLUMNS, validate_adjusted_prices  # noqa: E402
from qq_bot.security_master import SecurityMaster  # noqa: E402


class BaostockQFQFetcher:
    def __init__(self, retries: int = 2) -> None:
        import baostock as bs

        self.bs = bs
        self.retries = max(1, min(int(retries), 5))
        login = bs.login()
        if getattr(login, "error_code", "1") != "0":
            raise RuntimeError(f"baostock login failed: {getattr(login, 'error_msg', '')}")

    def __call__(self, code: str, start_date: str, end_date: str) -> list[dict[str, Any]]:
        market_code = f"sh.{code}" if code.startswith(("5", "6", "9")) else f"sz.{code}"
        last_error = ""
        for attempt in range(self.retries):
            result = self.bs.query_history_k_data_plus(
                market_code,
                "date,code,open,high,low,close,volume,amount",
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                adjustflag="2",
            )
            if getattr(result, "error_code", "1") == "0":
                fields = list(getattr(result, "fields", ()) or ())
                rows: list[dict[str, Any]] = []
                while result.next():
                    row = dict(zip(fields, result.get_row_data()))
                    row["stock_code"] = code
                    rows.append(row)
                return rows
            last_error = str(getattr(result, "error_msg", "request failed"))
            if attempt + 1 < self.retries:
                time.sleep(min(2**attempt, 4))
        raise RuntimeError(f"baostock QFQ request failed for {code}: {last_error}")

    def close(self) -> None:
        try:
            self.bs.logout()
        except Exception:
            pass


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _normalized_frame(rows: list[dict[str, Any]], updated_at: str) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    if frame.empty:
        return pd.DataFrame(columns=PRICE_COLUMNS)
    for column in ("open", "high", "low", "close", "volume", "amount"):
        frame[column] = pd.to_numeric(frame.get(column), errors="coerce")
    frame["stock_code"] = frame["stock_code"].astype(str).str.replace(r"\D", "", regex=True).str.zfill(6)
    frame["date"] = frame["date"].astype(str).str[:10]
    frame["adjust_flag"] = "qfq"
    frame["source"] = "baostock.query_history_k_data_plus;adjustflag=2"
    frame["updated_at"] = updated_at
    return frame.loc[:, PRICE_COLUMNS]


def run_sync(
    *,
    security_master_path: str | Path,
    output_path: str | Path,
    status_path: str | Path,
    start_date: str,
    end_date: str,
    fetcher: Callable[[str, str, str], list[dict[str, Any]]] | None = None,
    retries: int = 2,
    minimum_coverage_ratio: float = 0.95,
    max_symbols: int = 0,
    dry_run: bool = False,
) -> dict[str, Any]:
    started = time.monotonic()
    destination = Path(output_path)
    status_destination = Path(status_path)
    master = SecurityMaster.load(security_master_path)
    all_listed = [item.code for item in master.records if item.listing_status == "listed"]
    universe = list(all_listed)
    if max_symbols > 0:
        universe = universe[:max_symbols]
    sample_mode = 0 < max_symbols < len(all_listed)
    base = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "start_date": start_date,
        "end_date": end_date,
        "universe_count": len(universe),
        "total_listed_count": len(all_listed),
        "sample_mode": sample_mode,
        "output_path": str(destination),
        "price_basis": "qfq",
        "adjustment_source": "baostock.adjustflag=2",
    }
    if not universe:
        result = {**base, "result": "failed", "reason": "No listed securities in security master."}
        _write_json_atomic(status_destination, result)
        return result
    owned_fetcher = None
    if fetcher is None:
        try:
            owned_fetcher = BaostockQFQFetcher(retries=retries)
            fetcher = owned_fetcher
        except Exception as exc:
            result = {**base, "result": "failed_preserved" if destination.exists() else "failed", "reason": str(exc)}
            _write_json_atomic(status_destination, result)
            return result
    rows: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    try:
        assert fetcher is not None
        for code in universe:
            try:
                rows.extend(fetcher(code, start_date, end_date) or [])
            except Exception as exc:
                failures.append({"code": code, "reason": str(exc)})
    finally:
        if owned_fetcher is not None:
            owned_fetcher.close()
    fresh = _normalized_frame(rows, base["generated_at"])
    covered_codes = set(fresh.loc[fresh["date"] == end_date, "stock_code"].astype(str)) if not fresh.empty else set()
    sample_coverage_ratio = len(covered_codes) / len(universe)
    coverage_ratio = len(covered_codes) / len(all_listed)
    if fresh.empty or sample_coverage_ratio < minimum_coverage_ratio:
        result = {
            **base,
            "result": "failed_preserved" if destination.exists() else "failed",
            "reason": "QFQ refresh coverage is below the required threshold.",
            "coverage_ratio": round(coverage_ratio, 6),
            "sample_coverage_ratio": round(sample_coverage_ratio, 6),
            "covered_count": len(covered_codes),
            "failure_count": len(failures),
            "failures": failures[:100],
        }
        _write_json_atomic(status_destination, result)
        return result

    existing = pd.DataFrame(columns=PRICE_COLUMNS)
    if destination.exists() and destination.stat().st_size:
        try:
            existing = pd.read_csv(destination, dtype={"stock_code": str, "date": str})
            if not set(PRICE_COLUMNS).issubset(existing.columns):
                existing = pd.DataFrame(columns=PRICE_COLUMNS)
            else:
                existing = existing.loc[:, PRICE_COLUMNS]
        except Exception:
            existing = pd.DataFrame(columns=PRICE_COLUMNS)
    combined = pd.concat([existing, fresh], ignore_index=True)
    combined = combined.drop_duplicates(["stock_code", "date"], keep="last").sort_values(["stock_code", "date"])
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        combined.to_csv(temporary, index=False)
        validation = validate_adjusted_prices(temporary, expected_latest_date=end_date)
        if validation.get("status") != "ok":
            result = {
                **base,
                "result": "failed_preserved" if destination.exists() else "failed",
                "reason": str(validation.get("reason") or "QFQ validation failed."),
                "coverage_ratio": round(coverage_ratio, 6),
                "validation": validation,
            }
            _write_json_atomic(status_destination, result)
            return result
        result = {
            **base,
            "result": "dry_run" if dry_run else "sample_success" if sample_mode else "success",
            "reason": "Validated without replacement." if dry_run else "QFQ store refreshed.",
            "latest_date": end_date,
            "coverage_ratio": round(coverage_ratio, 6),
            "sample_coverage_ratio": round(sample_coverage_ratio, 6),
            "covered_count": len(covered_codes),
            "row_count": len(combined),
            "failure_count": len(failures),
            "duration_seconds": round(time.monotonic() - started, 3),
            "validation": validation,
        }
        if not dry_run:
            os.replace(temporary, destination)
        _write_json_atomic(status_destination, result)
        return result
    finally:
        if temporary.exists():
            temporary.unlink()


def build_parser() -> argparse.ArgumentParser:
    yesterday = date.today() - timedelta(days=1)
    parser = argparse.ArgumentParser(description="Refresh the separate forward-adjusted A-share price store.")
    parser.add_argument("--security-master", default=str(PROJECT_ROOT / "data" / "security_master.csv"))
    parser.add_argument("--output", default=str(PROJECT_ROOT / "outputs" / "full_market_qfq_price_cache.csv"))
    parser.add_argument("--status", default=str(PROJECT_ROOT / "outputs" / "adjusted_price_status.json"))
    parser.add_argument("--start-date", default=(yesterday - timedelta(days=400)).isoformat())
    parser.add_argument("--end-date", default=yesterday.isoformat())
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--minimum-coverage-ratio", type=float, default=0.95)
    parser.add_argument("--max-symbols", type=int, default=0)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_sync(
        security_master_path=args.security_master,
        output_path=args.output,
        status_path=args.status,
        start_date=args.start_date,
        end_date=args.end_date,
        retries=args.retries,
        minimum_coverage_ratio=args.minimum_coverage_ratio,
        max_symbols=args.max_symbols,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["result"] in {"failed", "failed_preserved"} else 0


if __name__ == "__main__":
    raise SystemExit(main())
