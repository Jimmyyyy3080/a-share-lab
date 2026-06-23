"""导入 A 股 5/15/30/60 分钟线到本地缓存。

输出：
- outputs/intraday/{stock_code}_{period}.csv
- web/assets/kline/{stock_code}_{period}.json

本脚本只写本地研究缓存，不修改交易状态，不做实盘操作。
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
DATA = ROOT / "data"
INTRADAY_DIR = OUTPUTS / "intraday"
KLINE_DIR = ROOT / "web" / "assets" / "kline"
STATUS_JSON = OUTPUTS / "intraday_import_status.json"


def clean_code(value: object) -> str:
    text = str(value or "").strip()
    if "." in text and text.replace(".", "", 1).isdigit():
        text = text.split(".")[0]
    return text.zfill(6) if text.isdigit() else text


def to_baostock_code(stock_code: str) -> str:
    return f"sh.{stock_code}" if stock_code.startswith(("6", "9")) else f"sz.{stock_code}"


def default_dates(days: int) -> tuple[str, str]:
    price_path = OUTPUTS / "full_market_recent_price_cache.csv"
    if price_path.exists():
        price = pd.read_csv(price_path, usecols=["date"])
        latest = pd.to_datetime(price["date"], errors="coerce").max()
        if pd.notna(latest):
            end = latest.date()
            start = end - timedelta(days=days)
            return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")
    end = datetime.now().date()
    start = end - timedelta(days=days)
    return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")


def read_default_symbols(limit: int) -> list[str]:
    symbols: list[str] = []
    for path in [OUTPUTS / "chan_structure_scores.csv", OUTPUTS / "unified_watchlist.csv"]:
        if not path.exists():
            continue
        df = pd.read_csv(path, dtype={"stock_code": str})
        if "stock_code" not in df.columns:
            continue
        for code in df["stock_code"].map(clean_code).tolist():
            if code and code not in symbols:
                symbols.append(code)
    return symbols[:limit]


def read_all_symbols(limit: int = 0) -> list[str]:
    symbols: list[str] = []
    for path in [DATA / "stock_basic_cache.csv", OUTPUTS / "full_market_recent_price_cache.csv"]:
        if not path.exists():
            continue
        df = pd.read_csv(path, dtype={"stock_code": str}, low_memory=False)
        if "stock_code" not in df.columns:
            continue
        for code in df["stock_code"].map(clean_code).dropna().tolist():
            if code and code not in symbols:
                symbols.append(code)
        if symbols:
            break
    return symbols[:limit] if limit else symbols


def parse_baostock_time(value: str) -> str:
    text = str(value or "")
    if len(text) >= 12:
        return f"{text[:4]}-{text[4:6]}-{text[6:8]} {text[8:10]}:{text[10:12]}"
    return text


def fetch_symbol(bs, stock_code: str, period: str, start_date: str, end_date: str) -> pd.DataFrame:
    fields = "date,time,code,open,high,low,close,volume,amount"
    rs = bs.query_history_k_data_plus(
        to_baostock_code(stock_code),
        fields,
        start_date=start_date,
        end_date=end_date,
        frequency=period.replace("m", ""),
        adjustflag="3",
    )
    rows: list[dict[str, object]] = []
    field_names = list(getattr(rs, "fields", []) or fields.split(","))
    while rs.next():
        data = dict(zip(field_names, rs.get_row_data()))
        rows.append(
            {
                "stock_code": stock_code,
                "date": parse_baostock_time(str(data.get("time") or data.get("date") or "")),
                "trade_date": data.get("date", ""),
                "open": data.get("open", ""),
                "high": data.get("high", ""),
                "low": data.get("low", ""),
                "close": data.get("close", ""),
                "volume": data.get("volume", ""),
                "turnover": data.get("amount", ""),
                "source": "baostock.query_history_k_data_plus",
            }
        )
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    for col in ["open", "high", "low", "close", "volume", "turnover"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).sort_values("date").reset_index(drop=True)
    return df


def write_symbol(stock_code: str, period: str, df: pd.DataFrame) -> None:
    INTRADAY_DIR.mkdir(parents=True, exist_ok=True)
    KLINE_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = INTRADAY_DIR / f"{stock_code}_{period}.csv"
    json_path = KLINE_DIR / f"{stock_code}_{period}.json"
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    items = []
    for _, row in df.iterrows():
        items.append(
            {
                "date": row["date"],
                "open": float(row["open"]),
                "close": float(row["close"]),
                "low": float(row["low"]),
                "high": float(row["high"]),
                "volume": float(row.get("volume", 0) or 0),
                "amount": float(row.get("turnover", 0) or 0),
            }
        )
    payload = {"meta": {"stock_code": stock_code, "period": period, "source": str(csv_path)}, "items": items}
    json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def has_kline_cache(stock_code: str, period: str) -> bool:
    path = KLINE_DIR / f"{stock_code}_{period}.json"
    if not path.exists() or path.stat().st_size < 64:
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return bool(payload.get("items"))
    except Exception:
        return False


def write_status(payload: dict[str, object]) -> None:
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    STATUS_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="导入 baostock 5/15/30/60 分钟线")
    parser.add_argument("--symbols", nargs="*", default=[], help="六位股票代码；默认读取缠论候选和观察池")
    parser.add_argument("--all", action="store_true", help="导入全市场股票分钟线")
    parser.add_argument("--periods", nargs="*", default=["60m", "30m", "15m", "5m"], choices=["60m", "30m", "15m", "5m"])
    parser.add_argument("--days", type=int, default=365, help="回看自然日天数")
    parser.add_argument("--limit", type=int, default=30, help="默认股票列表最大数量")
    parser.add_argument("--skip-existing", action="store_true", help="已存在非空分钟线 JSON 时跳过")
    parser.add_argument("--sleep", type=float, default=0.0, help="每个 baostock 请求后的休眠秒数")
    parser.add_argument("--flush-every", type=int, default=20, help="每处理 N 只股票写一次状态文件")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    start_date, end_date = default_dates(args.days)
    if args.all:
        symbols = read_all_symbols(args.limit if args.limit > 0 else 0)
    else:
        symbols = [clean_code(code) for code in args.symbols if clean_code(code)] or read_default_symbols(args.limit)
    if not symbols:
        raise RuntimeError("没有可导入的股票代码。")

    import baostock as bs

    login = bs.login()
    if getattr(login, "error_code", "0") != "0":
        raise RuntimeError(f"baostock 登录失败：{getattr(login, 'error_msg', '')}")
    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    errors: list[dict[str, str]] = []
    try:
        written = 0
        skipped = 0
        empty = 0
        for index, code in enumerate(symbols, 1):
            for period in args.periods:
                if args.skip_existing and has_kline_cache(code, period):
                    skipped += 1
                    continue
                try:
                    df = fetch_symbol(bs, code, period, start_date, end_date)
                except Exception as exc:  # noqa: BLE001
                    errors.append({"stock_code": code, "period": period, "error": f"{type(exc).__name__}: {exc}"})
                    print(f"[error] {code} {period}: {type(exc).__name__}: {exc}")
                    continue
                if df.empty:
                    empty += 1
                    print(f"[warn] {code} {period} 返回空数据")
                    continue
                write_symbol(code, period, df)
                written += 1
                print(f"[ok] {code} {period}: {len(df)} rows")
                if args.sleep > 0:
                    time.sleep(args.sleep)
            if index % max(args.flush_every, 1) == 0 or index == len(symbols):
                status = {
                    "started_at": started_at,
                    "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "complete": index == len(symbols),
                    "selected_symbols": len(symbols),
                    "processed_symbols": index,
                    "periods": args.periods,
                    "start_date": start_date,
                    "end_date": end_date,
                    "written_files": written,
                    "skipped_files": skipped,
                    "empty_results": empty,
                    "errors": errors[-50:],
                }
                write_status(status)
                print(f"[progress] {index}/{len(symbols)} written={written} skipped={skipped} empty={empty}")
    finally:
        bs.logout()
    print(f"分钟线导入完成：{written} 个文件组，跳过 {skipped} 个已有文件，空结果 {empty} 个，区间 {start_date} 至 {end_date}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
