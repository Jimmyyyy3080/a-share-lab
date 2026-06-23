#!/usr/bin/env python3
"""Backfill historical A-share daily bars and safely merge into the main cache.

This script writes an independent staging CSV first, then optionally merges it
into outputs/full_market_recent_price_cache.csv with a backup and de-duplication.
It does not touch Sequoia-X databases and does not perform any trading action.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUTPUTS = ROOT / "outputs"
ARCHIVE = OUTPUTS / "archive"
MAIN_CACHE = OUTPUTS / "full_market_recent_price_cache.csv"
PRICE_FIELDS = ["stock_code", "date", "open", "high", "low", "close", "volume", "amount", "adjust_flag", "source", "updated_at"]
ADJUST_FLAG = "unadjusted"
FIELDS = "date,code,open,high,low,close,volume,amount"
TERMINAL_STATUSES = {"success", "empty"}


def clean_code(value: object) -> str:
    text = str(value or "").strip()
    if "." in text and text.replace(".", "", 1).isdigit():
        text = text.split(".")[0]
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits.zfill(6) if digits else ""


def to_baostock_code(stock_code: str) -> str:
    if stock_code.startswith(("600", "601", "603", "605", "688", "689")):
        return f"sh.{stock_code}"
    if stock_code.startswith(("8", "4", "9")):
        return f"bj.{stock_code}"
    return f"sz.{stock_code}"


def tag(start_date: str, end_date: str) -> str:
    return f"{start_date.replace('-', '')}_{end_date.replace('-', '')}"


def all_symbols(limit: int = 0) -> list[str]:
    for path in [DATA / "stock_basic_cache.csv", MAIN_CACHE]:
        if not path.exists():
            continue
        df = pd.read_csv(path, dtype={"stock_code": str}, low_memory=False)
        if "stock_code" not in df.columns:
            continue
        symbols: list[str] = []
        for code in df["stock_code"].map(clean_code).dropna().tolist():
            if code and code not in symbols:
                symbols.append(code)
        if symbols:
            return symbols[:limit] if limit else symbols
    return []


def append_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not path.exists()
    with path.open("a", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=PRICE_FIELDS)
        if write_header:
            writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in PRICE_FIELDS})


def read_progress(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return {str(item.get("stock_code")): item for item in payload.get("items", []) if item.get("stock_code")}
    except Exception:
        return {}


def write_progress(path: Path, progress: dict[str, dict[str, Any]], meta: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {**meta, "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "items": list(progress.values())}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def safe_float(value: object) -> float | None:
    try:
        text = str(value).replace(",", "").strip()
        if text in {"", "-", "--", "None", "nan"}:
            return None
        return float(text)
    except Exception:
        return None


def fetch_one(bs: Any, stock_code: str, start_date: str, end_date: str) -> list[dict[str, Any]]:
    rs = bs.query_history_k_data_plus(
        to_baostock_code(stock_code),
        FIELDS,
        start_date=start_date,
        end_date=end_date,
        frequency="d",
        adjustflag="3",
    )
    field_names = list(getattr(rs, "fields", []) or FIELDS.split(","))
    rows: list[dict[str, Any]] = []
    updated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    while rs.next():
        raw = dict(zip(field_names, rs.get_row_data()))
        values = {col: safe_float(raw.get(col)) for col in ["open", "high", "low", "close"]}
        if any(value is None or value <= 0 for value in values.values()):
            continue
        rows.append(
            {
                "stock_code": stock_code,
                "date": raw.get("date", ""),
                "open": values["open"],
                "high": values["high"],
                "low": values["low"],
                "close": values["close"],
                "volume": safe_float(raw.get("volume")) or 0,
                "amount": safe_float(raw.get("amount")) or 0,
                "adjust_flag": ADJUST_FLAG,
                "source": "baostock.query_history_k_data_plus;history_backfill",
                "updated_at": updated_at,
            }
        )
    return rows


def merge_to_main(staging: Path) -> str:
    if not staging.exists():
        raise FileNotFoundError(staging)
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    backup = ""
    if MAIN_CACHE.exists():
        backup_path = ARCHIVE / f"full_market_recent_price_cache_before_history_backfill_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        shutil.copy2(MAIN_CACHE, backup_path)
        backup = str(backup_path)
        current = pd.read_csv(MAIN_CACHE, dtype={"stock_code": str}, low_memory=False)
    else:
        current = pd.DataFrame(columns=PRICE_FIELDS)
    incoming = pd.read_csv(staging, dtype={"stock_code": str}, low_memory=False)
    merged = pd.concat([current, incoming], ignore_index=True)
    merged["stock_code"] = merged["stock_code"].map(clean_code)
    merged["date"] = merged["date"].astype(str)
    merged = merged.drop_duplicates(["stock_code", "date"], keep="last").sort_values(["stock_code", "date"])
    merged.to_csv(MAIN_CACHE, index=False, encoding="utf-8-sig")
    return backup


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="安全回补全市场历史日线")
    parser.add_argument("--start-date", required=True, help="开始日期 YYYY-MM-DD")
    parser.add_argument("--end-date", default=date.today().isoformat(), help="结束日期 YYYY-MM-DD")
    parser.add_argument("--limit", type=int, default=0, help="最多处理 N 只股票，0 为全市场")
    parser.add_argument("--batch-size", type=int, default=0, help="本次只处理尚未成功的前 N 只股票，0 为处理全部剩余")
    parser.add_argument("--resume", action="store_true", help="跳过本区间 progress 中已 success 的股票")
    parser.add_argument("--merge", action="store_true", help="完成后合并到 full_market_recent_price_cache.csv")
    parser.add_argument("--sleep", type=float, default=0.05, help="每只股票后暂停秒数")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    run_tag = tag(args.start_date, args.end_date)
    staging = OUTPUTS / f"history_backfill_price_cache_{run_tag}.csv"
    progress_path = OUTPUTS / f"history_backfill_progress_{run_tag}.json"
    status_path = OUTPUTS / f"history_backfill_status_{run_tag}.json"
    symbols = all_symbols(args.limit)
    if not symbols:
        raise RuntimeError("没有可用股票池。")

    progress = read_progress(progress_path) if args.resume else {}
    pending_symbols = [code for code in symbols if not (args.resume and progress.get(code, {}).get("status") in TERMINAL_STATUSES)]
    planned_symbols = pending_symbols[: args.batch_size] if args.batch_size and args.batch_size > 0 else pending_symbols
    meta = {
        "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "start_date": args.start_date,
        "end_date": args.end_date,
        "selected_symbols": len(symbols),
        "pending_symbols_before": len(pending_symbols),
        "planned_symbols": len(planned_symbols),
        "staging": str(staging.relative_to(ROOT)),
        "merge": bool(args.merge),
    }

    import baostock as bs

    login = bs.login()
    if getattr(login, "error_code", "1") != "0":
        raise RuntimeError(f"baostock 登录失败：{getattr(login, 'error_msg', '')}")

    written_rows = 0
    try:
        for index, code in enumerate(planned_symbols, 1):
            try:
                rows = fetch_one(bs, code, args.start_date, args.end_date)
                if rows:
                    append_rows(staging, rows)
                progress[code] = {"stock_code": code, "status": "success" if rows else "empty", "rows": len(rows), "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
                written_rows += len(rows)
                print(f"[{index}/{len(planned_symbols)}] {code} {progress[code]['status']} rows={len(rows)}")
            except Exception as exc:  # noqa: BLE001
                progress[code] = {"stock_code": code, "status": "failed", "rows": 0, "error": f"{type(exc).__name__}: {exc}", "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
                print(f"[error] {code}: {type(exc).__name__}: {exc}")
            write_progress(progress_path, progress, meta)
            time.sleep(args.sleep)
    finally:
        bs.logout()

    remaining_after = [code for code in symbols if progress.get(code, {}).get("status") not in TERMINAL_STATUSES]
    backup = merge_to_main(staging) if args.merge and not remaining_after else ""
    status = {
        **meta,
        "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "written_rows_this_run": written_rows,
        "success_symbols": sum(1 for item in progress.values() if item.get("status") == "success"),
        "empty_symbols": sum(1 for item in progress.values() if item.get("status") == "empty"),
        "failed_symbols": sum(1 for item in progress.values() if item.get("status") == "failed"),
        "remaining_symbols": len(remaining_after),
        "merged": bool(backup),
        "merged_backup": backup,
    }
    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
