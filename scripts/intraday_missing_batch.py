#!/usr/bin/env python3
"""Fill missing/incomplete intraday K-line caches in manageable batches."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUTPUTS = ROOT / "outputs"
KLINE_DIR = ROOT / "web" / "assets" / "kline"
STATUS_JSON = OUTPUTS / "intraday_missing_batch_status.json"
PERIODS = ["60m", "30m", "15m", "5m"]


def clean_code(value: object) -> str:
    text = str(value or "").strip()
    if "." in text and text.replace(".", "", 1).isdigit():
        text = text.split(".")[0]
    return text.zfill(6) if text.isdigit() else text


def all_symbols() -> list[str]:
    for path in [DATA / "stock_basic_cache.csv", OUTPUTS / "full_market_recent_price_cache.csv"]:
        if not path.exists():
            continue
        df = pd.read_csv(path, dtype={"stock_code": str}, low_memory=False)
        if "stock_code" not in df.columns:
            continue
        symbols = []
        for code in df["stock_code"].map(clean_code).dropna().tolist():
            if code and code not in symbols:
                symbols.append(code)
        if symbols:
            return symbols
    return []


def min_rows(period: str, days: int) -> int:
    daily_bars = {"60m": 4, "30m": 8, "15m": 16, "5m": 48}.get(period, 1)
    expected_trade_days = max(1, int(days * 0.58))
    return int(expected_trade_days * daily_bars * 0.55)


def cache_rows(code: str, period: str) -> int:
    path = KLINE_DIR / f"{code}_{period}.json"
    if not path.exists() or path.stat().st_size < 64:
        return 0
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return len(payload.get("items") or [])
    except Exception:
        return 0


def missing_periods(code: str, periods: list[str], days: int) -> list[str]:
    return [period for period in periods if cache_rows(code, period) < min_rows(period, days)]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="分批补齐缺失的全市场分钟线缓存")
    parser.add_argument("--batch-size", type=int, default=30)
    parser.add_argument("--days", type=int, default=120)
    parser.add_argument("--periods", nargs="*", default=PERIODS, choices=PERIODS)
    parser.add_argument("--sleep", type=float, default=0.03)
    parser.add_argument("--import-timeout", type=int, default=1200)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    symbols = all_symbols()
    missing: dict[str, list[str]] = {}
    for code in symbols:
        periods = missing_periods(code, args.periods, args.days)
        if periods:
            missing[code] = periods

    batch = list(missing)[: max(args.batch_size, 1)]
    status = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_symbols": len(symbols),
        "complete_symbols": len(symbols) - len(missing),
        "missing_symbols": len(missing),
        "missing_file_estimate": sum(len(v) for v in missing.values()),
        "batch_size": len(batch),
        "batch_symbols": batch,
        "days": args.days,
        "periods": args.periods,
        "dry_run": args.dry_run,
    }

    OUTPUTS.mkdir(parents=True, exist_ok=True)
    if not batch or args.dry_run:
        STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0

    command = [
        sys.executable,
        str(ROOT / "scripts" / "import_intraday_baostock.py"),
        "--symbols",
        *batch,
        "--periods",
        *args.periods,
        "--days",
        str(args.days),
        "--sleep",
        str(args.sleep),
        "--flush-every",
        "1",
    ]
    try:
        result = subprocess.run(command, cwd=str(ROOT), text=True, check=False, timeout=max(args.import_timeout, 1))
        status["returncode"] = result.returncode
        status["timed_out"] = False
    except subprocess.TimeoutExpired as exc:
        status["returncode"] = 124
        status["timed_out"] = True
        status["timeout_seconds"] = args.import_timeout
        status["error"] = f"import_intraday_baostock.py timed out after {exc.timeout} seconds"
    status["completed_after_batch"] = status["returncode"] == 0 and len(missing) <= len(batch)
    STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    return int(status["returncode"])


if __name__ == "__main__":
    raise SystemExit(main())
