"""A股全市场 baostock 分批安全更新器。

本脚本用于绕开 Sequoia-X 原生全市场同步超时问题：
1. 默认只写独立缓存，不修改 Sequoia-X 原数据库；
2. 每只股票单独请求 baostock，单只失败不影响整体；
3. 每只股票更新后立即写入进度文件，支持 --resume 断点续传；
4. 当前 --write-db 已禁用为兼容参数，不写入 Sequoia-X SQLite；
5. 本脚本只做研究数据更新，不做自动交易，不做实盘下单。
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import signal
import sqlite3
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "Sequoia-X" / "data" / "sequoia_v2.db"
STOCK_BASIC_CACHE = PROJECT_ROOT / "data" / "stock_basic_cache.csv"
OUTPUT_DIR = PROJECT_ROOT / "outputs"
PROGRESS_CSV = OUTPUT_DIR / "full_market_update_progress.csv"
PRICE_CACHE_CSV = OUTPUT_DIR / "full_market_recent_price_cache.csv"
INDEX_CACHE_CSV = OUTPUT_DIR / "index_recent_price_cache.csv"
STATUS_JSON = OUTPUT_DIR / "full_market_update_status.json"
LOG_MD = OUTPUT_DIR / "full_market_update_log.md"
DEBUG_REPORT_MD = OUTPUT_DIR / "price_data_debug_report.md"
ARCHIVE_DIR = OUTPUT_DIR / "archive"

INDEX_CODES = {
    "上证指数": "sh.000001",
    "深证成指": "sz.399001",
    "创业板指": "sz.399006",
}

BAOSTOCK_FIELDS = "date,open,high,low,close,volume,amount"
BAOSTOCK_ADJUSTFLAG_UNADJUSTED = "3"
ADJUST_FLAG_TEXT = "unadjusted"
DEFAULT_CALENDAR_DAYS = 320
PRICE_COLUMNS = ["open", "high", "low", "close"]
MAX_SUSPICIOUS_CLOSE = 500.0
MAX_ALLOWED_DAILY_RETURN = 0.30

PROGRESS_FIELDS = ["stock_code", "status", "updated_rows", "latest_date", "error_message", "updated_at"]
PRICE_FIELDS = ["stock_code", "date", "open", "high", "low", "close", "volume", "amount", "adjust_flag", "source", "updated_at"]
INDEX_FIELDS = ["index_code", "index_name", "date", "open", "high", "low", "close", "volume", "amount", "adjust_flag", "source", "updated_at"]


@dataclass
class StockUpdateResult:
    """单只股票更新结果。"""

    stock_code: str
    status: str
    rows: list[dict[str, Any]]
    latest_date: str = ""
    error_message: str = ""


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="使用 baostock 分批更新 A股全市场近期日线缓存")
    parser.add_argument("--days", type=int, default=DEFAULT_CALENDAR_DAYS, help=f"回看自然日数量，默认 {DEFAULT_CALENDAR_DAYS} 天")
    parser.add_argument("--start-date", default="", help="开始日期；不传时按 --days 自动计算")
    parser.add_argument("--end-date", default=date.today().isoformat(), help="结束日期，默认今天")
    parser.add_argument("--limit", type=int, default=0, help="最多更新 N 只股票；0 表示不限制")
    parser.add_argument("--resume", action="store_true", help="断点续传，跳过进度中已 success 的股票")
    parser.add_argument("--dry-run", action="store_true", help="只生成计划和状态，不请求网络、不写行情缓存")
    parser.add_argument("--write-db", action="store_true", help="兼容旧参数；当前已禁用，不会写入 Sequoia-X SQLite")
    parser.add_argument("--refresh-cache", action="store_true", help="强制重建未复权价格缓存；旧缓存先备份到 outputs/archive")
    parser.add_argument("--request-timeout", type=int, default=45, help="单只股票 baostock 请求超秒数，默认 45 秒")
    args = parser.parse_args()
    if not args.start_date:
        end_dt = datetime.strptime(args.end_date, "%Y-%m-%d").date()
        args.start_date = (end_dt - timedelta(days=max(args.days, 1))).isoformat()
    if args.write_db:
        # 当前项目边界要求全市场更新器只写独立缓存，不写 Sequoia-X 数据库。
        print("提示：--write-db 当前已禁用，本次仍只写 outputs/full_market_recent_price_cache.csv。")
        args.write_db = False
    return args


def now_text() -> str:
    """返回当前时间字符串。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def safe_float(value: Any) -> float | None:
    """把行情数值字段转为 float，无法转换则返回 None。"""

    try:
        text = str(value).replace(",", "").replace("%", "").strip()
        if text in {"", "-", "--", "None", "nan"}:
            return None
        return float(text)
    except Exception:
        return None


def format_price(value: float) -> str:
    """把价格统一写成紧凑小数字符串。"""

    return f"{value:.4f}".rstrip("0").rstrip(".")


def ohlc_is_valid(values: dict[str, float]) -> bool:
    """检查 OHLC 自身结构是否合理。"""

    return (
        all(values.get(col, 0) > 0 for col in PRICE_COLUMNS)
        and values["high"] >= values["low"]
        and values["low"] <= values["open"] <= values["high"]
        and values["low"] <= values["close"] <= values["high"]
    )


def normalize_price_row(row: dict[str, Any], prev_close: float | None = None) -> tuple[dict[str, Any] | None, str]:
    """修复或拒绝异常 OHLC 单位。

    baostock 字段映射使用 rs.fields 对齐，正常情况下是未复权元单位。
    这里额外拦截 100 倍价格：只有除以 100 后与前收连续性恢复正常时才修复。
    """

    values: dict[str, float] = {}
    for col in PRICE_COLUMNS:
        value = safe_float(row.get(col))
        if value is None:
            return None, f"{col}缺失或不可转数值"
        values[col] = value
    if not ohlc_is_valid(values):
        return None, "OHLC结构异常"

    raw_return = None
    if prev_close and prev_close > 0:
        raw_return = values["close"] / prev_close - 1

    has_suspicious_price = any(values[col] > MAX_SUSPICIOUS_CLOSE for col in PRICE_COLUMNS)
    if raw_return is not None and abs(raw_return) > MAX_ALLOWED_DAILY_RETURN:
        scaled = {col: values[col] / 100 for col in PRICE_COLUMNS}
        scaled_return = scaled["close"] / prev_close - 1
        if has_suspicious_price and ohlc_is_valid(scaled) and abs(scaled_return) <= MAX_ALLOWED_DAILY_RETURN:
            fixed = row.copy()
            for col in PRICE_COLUMNS:
                fixed[col] = format_price(scaled[col])
            fixed["source"] = f"{fixed.get('source', '')};price_unit_repaired_div100".strip(";")
            return fixed, "repaired_div100"
        return None, f"单日收益异常 {raw_return:.2%}"

    if has_suspicious_price:
        if prev_close is None:
            fixed = row.copy()
            for col in PRICE_COLUMNS:
                fixed[col] = format_price(values[col])
            return fixed, "high_price_review_no_prev"
        return None, "close/open/high/low超过500且无法确认单位"

    fixed = row.copy()
    for col in PRICE_COLUMNS:
        fixed[col] = format_price(values[col])
    return fixed, "ok"


def to_baostock_code(stock_code: str) -> str:
    """将六位股票代码转换为 baostock 代码。"""
    prefix = "sh" if stock_code.startswith(("6", "9")) else "sz"
    return f"{prefix}.{stock_code}"


def read_symbols_from_db() -> tuple[list[str], str]:
    """优先从 Sequoia-X SQLite 读取股票代码列表。"""
    if not DB_PATH.exists():
        return [], f"数据库不存在：{DB_PATH}"
    try:
        uri = f"file:{DB_PATH.resolve()}?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=30) as conn:
            rows = conn.execute("SELECT DISTINCT symbol FROM stock_daily ORDER BY symbol").fetchall()
        symbols = [str(row[0]) for row in rows if row and str(row[0]).isdigit()]
        return symbols, f"已从 Sequoia-X 数据库读取 {len(symbols)} 个股票代码。"
    except Exception as exc:  # noqa: BLE001
        return [], f"读取 Sequoia-X 股票列表失败：{exc}"


def read_symbols_from_cache() -> tuple[list[str], str]:
    """数据库读取失败时，从股票基础信息缓存读取股票代码。"""
    if not STOCK_BASIC_CACHE.exists():
        return [], f"股票基础信息缓存不存在：{STOCK_BASIC_CACHE}"
    try:
        with STOCK_BASIC_CACHE.open("r", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            symbols = sorted({(row.get("stock_code") or "").strip() for row in reader if (row.get("stock_code") or "").strip().isdigit()})
        return symbols, f"已从 data/stock_basic_cache.csv 读取 {len(symbols)} 个股票代码。"
    except Exception as exc:  # noqa: BLE001
        return [], f"读取股票基础信息缓存失败：{exc}"


def load_symbols() -> tuple[list[str], list[str]]:
    """读取待更新股票列表，并返回日志。"""
    logs: list[str] = []
    symbols, note = read_symbols_from_db()
    logs.append(note)
    if symbols:
        return symbols, logs
    symbols, note = read_symbols_from_cache()
    logs.append(note)
    return symbols, logs


def read_progress() -> dict[str, dict[str, str]]:
    """读取断点续传进度。"""
    if not PROGRESS_CSV.exists():
        return {}
    with PROGRESS_CSV.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return {row.get("stock_code", ""): row for row in reader if row.get("stock_code")}


def write_progress(progress: dict[str, dict[str, str]]) -> None:
    """写入完整进度文件。"""
    PROGRESS_CSV.parent.mkdir(parents=True, exist_ok=True)
    with PROGRESS_CSV.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=PROGRESS_FIELDS)
        writer.writeheader()
        for code in sorted(progress):
            writer.writerow({field: progress[code].get(field, "") for field in PROGRESS_FIELDS})


def append_rows(path: Path, fieldnames: list[str], rows: list[dict[str, Any]], reset: bool = False) -> None:
    """追加写入 CSV；文件不存在或 reset 时写表头。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_header = reset or not path.exists()
    mode = "w" if reset else "a"
    with path.open(mode, encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def backup_file(path: Path) -> str:
    """备份已有缓存文件，返回备份路径；文件不存在则返回空字符串。"""
    if not path.exists():
        return ""
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = ARCHIVE_DIR / f"{path.stem}_{timestamp}{path.suffix}"
    shutil.copy2(path, backup_path)
    return str(backup_path)


def reset_output_files(resume: bool, refresh_cache: bool) -> dict[str, str]:
    """根据运行模式重置进度和缓存；refresh-cache 会强制重建价格缓存。"""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    backups: dict[str, str] = {}
    if refresh_cache:
        # 旧缓存可能是复权价格，强制刷新时必须先备份再重建，避免继续混用异常价格。
        backups["price_cache_backup"] = backup_file(PRICE_CACHE_CSV)
        backups["index_cache_backup"] = backup_file(INDEX_CACHE_CSV)
        write_progress({})
        append_rows(PRICE_CACHE_CSV, PRICE_FIELDS, [], reset=True)
        append_rows(INDEX_CACHE_CSV, INDEX_FIELDS, [], reset=True)
    elif not resume:
        write_progress({})
        append_rows(PRICE_CACHE_CSV, PRICE_FIELDS, [], reset=True)
        append_rows(INDEX_CACHE_CSV, INDEX_FIELDS, [], reset=True)
    return backups


def read_cache_trade_day_stats(path: Path = PRICE_CACHE_CSV) -> dict[str, Any]:
    """统计全市场缓存中每只股票的交易日数量，用于判断专业信号窗口是否足够。"""
    if not path.exists():
        return {
            "median_trade_days": 0,
            "min_trade_days": 0,
            "max_trade_days": 0,
            "stocks_with_120_days_count": 0,
            "stocks_with_200_days_count": 0,
        }
    try:
        import pandas as pd

        df = pd.read_csv(path, dtype={"stock_code": str}, usecols=["stock_code", "date"]).dropna()
        if df.empty:
            raise RuntimeError("缓存为空。")
        counts = df.groupby("stock_code")["date"].nunique()
        return {
            "median_trade_days": round(float(counts.median()), 3),
            "min_trade_days": int(counts.min()),
            "max_trade_days": int(counts.max()),
            "stocks_with_120_days_count": int((counts >= 120).sum()),
            "stocks_with_200_days_count": int((counts >= 200).sum()),
        }
    except Exception:
        return {
            "median_trade_days": 0,
            "min_trade_days": 0,
            "max_trade_days": 0,
            "stocks_with_120_days_count": 0,
            "stocks_with_200_days_count": 0,
        }


def detect_db_schema_safe() -> tuple[bool, str]:
    """确认 stock_daily 表结构是否完全匹配写入要求。"""
    if not DB_PATH.exists():
        return False, "数据库不存在。"
    try:
        with sqlite3.connect(DB_PATH) as conn:
            tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            if "stock_daily" not in tables:
                return False, "未找到 stock_daily 表。"
            columns = [row[1] for row in conn.execute("PRAGMA table_info(stock_daily)")]
        required = {"symbol", "date", "open", "high", "low", "close", "volume", "turnover"}
        missing = required - set(columns)
        if missing:
            return False, f"stock_daily 缺少字段：{sorted(missing)}"
        return True, "stock_daily 字段匹配；但当前项目边界已禁用 --write-db，脚本不会写入数据库。"
    except Exception as exc:  # noqa: BLE001
        return False, f"检查数据库结构失败：{exc}"


def fetch_one_stock(bs: Any, stock_code: str, start_date: str, end_date: str) -> StockUpdateResult:
    """通过 baostock 拉取单只股票日线。"""
    updated_at = now_text()
    try:
        rs = bs.query_history_k_data_plus(
            to_baostock_code(stock_code),
            BAOSTOCK_FIELDS,
            start_date=start_date,
            end_date=end_date,
            frequency="d",
            # 日报和人工复盘使用未复权收盘价，避免复权价格导致股价与行情软件不一致。
            adjustflag=BAOSTOCK_ADJUSTFLAG_UNADJUSTED,
        )
        if rs.error_code != "0":
            return StockUpdateResult(stock_code=stock_code, status="failed", rows=[], error_message=rs.error_msg)
        rows: list[dict[str, Any]] = []
        prev_close: float | None = None
        while rs.next():
            data = dict(zip(rs.fields, rs.get_row_data()))
            try:
                close = float(data.get("close") or 0)
                volume = float(data.get("volume") or 0)
            except Exception:
                continue
            if close <= 0 or volume <= 0:
                continue
            row = {
                "stock_code": stock_code,
                "date": data.get("date", ""),
                "open": data.get("open", ""),
                "high": data.get("high", ""),
                "low": data.get("low", ""),
                "close": data.get("close", ""),
                "volume": data.get("volume", ""),
                "amount": data.get("amount", ""),
                "adjust_flag": ADJUST_FLAG_TEXT,
                "source": "baostock.query_history_k_data_plus",
                "updated_at": updated_at,
            }
            fixed, _action = normalize_price_row(row, prev_close)
            if fixed is None:
                continue
            rows.append(fixed)
            fixed_close = safe_float(fixed.get("close"))
            if fixed_close is not None:
                prev_close = fixed_close
        if not rows:
            return StockUpdateResult(stock_code=stock_code, status="empty", rows=[], error_message="baostock 返回空数据。")
        return StockUpdateResult(stock_code=stock_code, status="success", rows=rows, latest_date=max(row["date"] for row in rows))
    except Exception as exc:  # noqa: BLE001
        return StockUpdateResult(stock_code=stock_code, status="failed", rows=[], error_message=repr(exc))


def fetch_indexes(bs: Any, start_date: str, end_date: str) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """拉取上证指数、深证成指、创业板指。"""
    rows: list[dict[str, Any]] = []
    failed: dict[str, str] = {}
    updated_at = now_text()
    for name, index_code in INDEX_CODES.items():
        try:
            rs = bs.query_history_k_data_plus(
                index_code,
                BAOSTOCK_FIELDS,
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                # 指数无复权概念，这里仍写明 no_adjust，且单独输出到 index_recent_price_cache.csv。
                adjustflag=BAOSTOCK_ADJUSTFLAG_UNADJUSTED,
            )
            if rs.error_code != "0":
                failed[index_code] = rs.error_msg
                continue
            got = 0
            while rs.next():
                data = dict(zip(rs.fields, rs.get_row_data()))
                if not data.get("close"):
                    continue
                rows.append(
                    {
                        "index_code": index_code,
                        "index_name": name,
                        "date": data.get("date", ""),
                        "open": data.get("open", ""),
                        "high": data.get("high", ""),
                        "low": data.get("low", ""),
                        "close": data.get("close", ""),
                        "volume": data.get("volume", ""),
                        "amount": data.get("amount", ""),
                        "adjust_flag": "no_adjust",
                        "source": "baostock.query_history_k_data_plus",
                        "updated_at": updated_at,
                    }
                )
                got += 1
            if got == 0:
                failed[index_code] = "baostock 返回空指数数据。"
        except Exception as exc:  # noqa: BLE001
            failed[index_code] = repr(exc)
    return rows, failed


def build_plan(symbols: list[str], progress: dict[str, dict[str, str]], resume: bool, limit: int) -> list[str]:
    """根据 resume 和 limit 构造本次更新计划。"""
    planned = []
    for code in symbols:
        if resume and progress.get(code, {}).get("status") == "success":
            continue
        planned.append(code)
        if limit and len(planned) >= limit:
            break
    return planned


class RequestTimeout(RuntimeError):
    """单只 baostock 请求超时。"""


def _timeout_handler(_signum: int, _frame: Any) -> None:
    """signal 超时处理函数。"""
    raise RequestTimeout("baostock 单只请求超时。")


def fetch_one_stock_with_timeout(bs: Any, stock_code: str, start_date: str, end_date: str, timeout: int) -> StockUpdateResult:
    """带超时保护的单只股票拉取，避免一个请求卡住全市场刷新。"""
    old_handler = signal.signal(signal.SIGALRM, _timeout_handler)
    signal.alarm(max(timeout, 1))
    try:
        return fetch_one_stock(bs, stock_code, start_date, end_date)
    except RequestTimeout as exc:
        return StockUpdateResult(stock_code=stock_code, status="failed", rows=[], error_message=str(exc))
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old_handler)


def write_status_and_log(
    args: argparse.Namespace,
    symbol_logs: list[str],
    planned: list[str],
    progress: dict[str, dict[str, str]],
    index_failed: dict[str, str],
    db_written_rows: int,
    db_write_message: str,
    dry_run: bool,
    backups: dict[str, str] | None = None,
) -> None:
    """生成状态 JSON 和中文日志。"""
    cache_trade_day_stats = read_cache_trade_day_stats()
    planned_set = set(planned)
    planned_rows = [progress.get(code, {"stock_code": code, "status": "planned"}) for code in planned]
    success_rows = [row for row in planned_rows if row.get("status") == "success"]
    failed_rows = [row for row in planned_rows if row.get("status") == "failed"]
    empty_rows = [row for row in planned_rows if row.get("status") == "empty"]
    latest_dates = [row.get("latest_date", "") for row in success_rows if row.get("latest_date")]
    latest_date = max(latest_dates) if latest_dates else ""
    cache_only = not args.write_db
    index_success = not index_failed
    status = {
        "update_time": now_text(),
        "method_used": "baostock full market batched update",
        "planned_stock_count": len(planned),
        "success_stock_count": len(success_rows),
        "failed_stock_count": len(failed_rows),
        "empty_stock_count": len(empty_rows),
        "latest_updated_date": latest_date,
        "start_date": args.start_date,
        "end_date": args.end_date,
        "limit": args.limit,
        "resume": bool(args.resume),
        "dry_run": bool(dry_run),
        "refresh_cache": bool(getattr(args, "refresh_cache", False)),
        "write_db": bool(args.write_db),
        "cache_only": cache_only,
        "db_written_rows": db_written_rows,
        "db_write_message": db_write_message,
        "price_cache_path": str(PRICE_CACHE_CSV),
        "progress_path": str(PROGRESS_CSV),
        "index_cache_path": str(INDEX_CACHE_CSV),
        "index_update_success": index_success,
        "index_failed": index_failed,
        "adjustflag": BAOSTOCK_ADJUSTFLAG_UNADJUSTED,
        "adjust_flag": ADJUST_FLAG_TEXT,
        "baostock_fields": BAOSTOCK_FIELDS,
        "backups": backups or {},
        "cache_trade_day_stats": cache_trade_day_stats,
        "failed_stocks": [
            {
                "stock_code": row.get("stock_code", ""),
                "error_message": row.get("error_message", ""),
            }
            for row in failed_rows
        ],
        "success": bool(success_rows or dry_run),
    }
    STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# 全市场 baostock 分批更新日志",
        "",
        f"- 更新时间：{status['update_time']}",
        f"- 更新区间：{args.start_date} 到 {args.end_date}",
        f"- 默认/指定回看自然日：{args.days}",
        f"- 本次计划更新股票数：{len(planned)}",
        f"- 成功股票数：{len(success_rows)}",
        f"- 失败股票数：{len(failed_rows)}",
        f"- 空数据股票数：{len(empty_rows)}",
        f"- 最新更新到：{latest_date or '未知'}",
        f"- 是否写入数据库：{'是' if args.write_db else '否'}",
        f"- 是否只是缓存：{'是' if cache_only else '否'}",
        f"- dry-run：{'是' if dry_run else '否'}",
        f"- refresh-cache：{'是' if getattr(args, 'refresh_cache', False) else '否'}",
        f"- baostock 字段顺序：`{BAOSTOCK_FIELDS}`",
        f"- baostock adjustflag：`{BAOSTOCK_ADJUSTFLAG_UNADJUSTED}`（未复权）",
        f"- 股票缓存价格口径：`{ADJUST_FLAG_TEXT}`，用于日报和人工复盘。",
        "",
        "## 当前缓存交易日窗口",
        "",
        f"- 每只股票交易日数量中位数：{cache_trade_day_stats['median_trade_days']}",
        f"- 每只股票交易日数量最小值：{cache_trade_day_stats['min_trade_days']}",
        f"- 每只股票交易日数量最大值：{cache_trade_day_stats['max_trade_days']}",
        f"- 满足 120 个交易日的股票数：{cache_trade_day_stats['stocks_with_120_days_count']}",
        f"- 满足 200 个交易日的股票数：{cache_trade_day_stats['stocks_with_200_days_count']}",
        "",
        "## 股票列表来源",
        "",
    ]
    lines.extend([f"- {item}" for item in symbol_logs])
    lines.extend(
        [
            "",
            "## 输出文件",
            "",
            f"- 进度文件：`{PROGRESS_CSV}`",
            f"- 全市场行情缓存：`{PRICE_CACHE_CSV}`",
            f"- 指数行情缓存：`{INDEX_CACHE_CSV}`",
            f"- 状态 JSON：`{STATUS_JSON}`",
            f"- 价格口径排查报告：`{DEBUG_REPORT_MD}`",
            "",
            "## 哪些股票失败",
            "",
        ]
    )
    if failed_rows:
        for row in failed_rows[:200]:
            lines.append(f"- {row.get('stock_code')}：{row.get('error_message')}")
        if len(failed_rows) > 200:
            lines.append(f"- 其余 {len(failed_rows) - 200} 只失败股票请查看进度 CSV。")
    else:
        lines.append("- 无失败股票。")

    lines.extend(["", "## 指数更新", ""])
    if index_failed:
        for code, reason in index_failed.items():
            lines.append(f"- {code}：失败，{reason}")
    else:
        lines.append("- 上证指数、深证成指、创业板指更新成功或 dry-run 未执行。")

    lines.extend(
        [
            "",
            "## 数据库写入说明",
            "",
            f"- {db_write_message}",
            "- 默认模式只写缓存，不修改 Sequoia-X 数据库。",
            "- `--write-db` 当前已禁用为兼容参数，即使传入也不会写入 `Sequoia-X/data/sequoia_v2.db`。",
            "",
            "## 价格口径说明",
            "",
            "- 本脚本当前强制使用未复权价格，避免前复权/后复权价格导致股价与行情软件不一致。",
            "- 股票行情只写入 `outputs/full_market_recent_price_cache.csv`。",
            "- 指数行情只写入 `outputs/index_recent_price_cache.csv`，不会混入股票缓存。",
            "- `adjust_flag` 字段会写入 `unadjusted` 或 `no_adjust`，不能留空。",
            "",
            "## 下一步怎么做",
            "",
            "1. 小样本确认无误后，使用 `--resume` 继续分批更新。",
            "2. 全市场缓存完成后运行 `scripts/check_data_freshness.py`。",
            "3. 若 `outputs/full_market_recent_price_cache.csv` 覆盖最新交易日的大部分股票，报告会标注为缓存行情增强报告。",
            "4. 本脚本不做自动交易，不做实盘下单。",
        ]
    )
    if backups:
        lines.extend(["", "## 缓存备份", ""])
        for key, value in backups.items():
            if value:
                lines.append(f"- {key}：`{value}`")
    LOG_MD.write_text("\n".join(lines), encoding="utf-8")


def write_price_debug_report(args: argparse.Namespace, backups: dict[str, str] | None = None) -> None:
    """生成价格口径排查报告。"""
    lines = [
        "# 价格数据口径排查报告",
        "",
        f"- 生成时间：{now_text()}",
        "- 检查对象：`scripts/update_full_market_baostock.py`",
        "- baostock 方法：`query_history_k_data_plus`",
        f"- 当前字段顺序：`{BAOSTOCK_FIELDS}`",
        f"- 当前股票 adjustflag：`{BAOSTOCK_ADJUSTFLAG_UNADJUSTED}`",
        f"- 当前价格口径：未复权，缓存字段 `adjust_flag={ADJUST_FLAG_TEXT}`。",
        "- 股票代码转换：六位代码按首位转换为 `sh.600000` / `sz.000001`。",
        "- 指数数据：单独写入 `outputs/index_recent_price_cache.csv`，不会混入股票缓存。",
        "",
        "## 当前使用的 baostock 参数",
        "",
        f"- fields：`{BAOSTOCK_FIELDS}`",
        "- frequency：`d`",
        f"- adjustflag：`{BAOSTOCK_ADJUSTFLAG_UNADJUSTED}`（未复权）",
        f"- start_date：`{args.start_date}`",
        f"- end_date：`{args.end_date}`",
        f"- days：`{args.days}`",
        "",
        "## 是否可能导致价格异常",
        "",
        "- 修复前脚本使用 `adjustflag=\"1\"`。该口径会产生复权价格，可能导致历史价格显著高于行情软件显示的未复权价格。",
        "- 你人工复核发现的风华高科、中钨高新、美的集团等异常高价，符合复权价格口径导致的表现。",
        "- 当前代码用 `dict(zip(rs.fields, rs.get_row_data()))` 按 baostock 返回字段名取值，字段顺序是 `date,open,high,low,close,volume,amount`，未发现 amount 被直接误当 close 的代码路径。",
        "- 旧缓存没有 `adjust_flag` 字段，无法在下游区分复权口径，必须重建缓存。",
        "",
        "## 具体修复方案",
        "",
        "- 股票日线强制使用未复权价格：`adjustflag=\"3\"`。",
        "- 输出字段新增 `adjust_flag`，股票写 `unadjusted`，指数写 `no_adjust`。",
        "- 使用 `--refresh-cache` 时先备份旧缓存，再重建 `outputs/full_market_recent_price_cache.csv`。",
        "- 主流程在计算技术因子、缠论和缓存扫描前运行 `scripts/validate_price_cache.py`；校验失败时停止正式报告。",
        "",
        "## 本次运行参数",
        "",
        f"- resume：{bool(args.resume)}",
        f"- refresh_cache：{bool(args.refresh_cache)}",
        f"- write_db：{bool(args.write_db)}",
        f"- dry_run：{bool(args.dry_run)}",
    ]
    if backups:
        lines.extend(["", "## 旧缓存备份", ""])
        for key, value in backups.items():
            if value:
                lines.append(f"- {key}：`{value}`")
    DEBUG_REPORT_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    """主入口。"""
    args = parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    symbols, symbol_logs = load_symbols()
    if not symbols:
        progress: dict[str, dict[str, str]] = {}
        write_price_debug_report(args)
        write_status_and_log(args, symbol_logs, [], progress, {"symbols": "无法读取股票列表。"}, 0, "未写入数据库。", args.dry_run)
        print("无法读取股票列表，已写入错误日志。")
        return 0

    progress = read_progress()
    planned = build_plan(symbols, progress, args.resume and not args.refresh_cache, args.limit)
    db_written_rows = 0
    db_write_messages: list[str] = []
    index_failed: dict[str, str] = {}

    if args.dry_run:
        # dry-run 只生成计划，不备份、不清空、不写行情缓存，避免误伤当前主行情源。
        backups: dict[str, str] = {}
        write_price_debug_report(args, backups)
        for code in planned:
            progress[code] = {
                "stock_code": code,
                "status": "planned",
                "updated_rows": "0",
                "latest_date": "",
                "error_message": "dry-run 未请求网络。",
                "updated_at": now_text(),
            }
        write_progress(progress)
        write_status_and_log(args, symbol_logs, planned, progress, {}, 0, "dry-run 未写入数据库。", True, backups)
        print(f"dry-run 完成，计划更新 {len(planned)} 只股票。")
        return 0

    backups = reset_output_files(args.resume, args.refresh_cache)
    write_price_debug_report(args, backups)
    progress = read_progress()
    planned = build_plan(symbols, progress, args.resume and not args.refresh_cache, args.limit)

    try:
        import baostock as bs
    except Exception as exc:  # noqa: BLE001
        write_status_and_log(args, symbol_logs, planned, progress, {"baostock": f"无法导入 baostock：{exc}"}, 0, "未写入数据库。", False, backups)
        print(f"无法导入 baostock：{exc}")
        return 0

    login = bs.login()
    if getattr(login, "error_code", "1") != "0":
        reason = f"baostock 登录失败：{getattr(login, 'error_msg', '')}"
        write_status_and_log(args, symbol_logs, planned, progress, {"baostock_login": reason}, 0, "未写入数据库。", False, backups)
        print(reason)
        return 0

    try:
        for idx, code in enumerate(planned, start=1):
            result = fetch_one_stock_with_timeout(bs, code, args.start_date, args.end_date, args.request_timeout)
            if result.rows:
                append_rows(PRICE_CACHE_CSV, PRICE_FIELDS, result.rows, reset=False)
            progress[code] = {
                "stock_code": code,
                "status": result.status,
                "updated_rows": str(len(result.rows)),
                "latest_date": result.latest_date,
                "error_message": result.error_message,
                "updated_at": now_text(),
            }
            write_progress(progress)
            print(f"[{idx}/{len(planned)}] {code} {result.status} rows={len(result.rows)} latest={result.latest_date}")
            time.sleep(0.05)

        index_rows, index_failed = fetch_indexes(bs, args.start_date, args.end_date)
        if index_rows:
            append_rows(INDEX_CACHE_CSV, INDEX_FIELDS, index_rows, reset=not args.resume or args.refresh_cache)
    finally:
        bs.logout()

    db_message = "当前 --write-db 已禁用，本次只写独立缓存，未修改 Sequoia-X 数据库。"
    write_status_and_log(args, symbol_logs, planned, progress, index_failed, db_written_rows, db_message, False, backups)
    print(f"全市场分批更新状态已生成：{STATUS_JSON}")
    print(f"全市场分批更新日志已生成：{LOG_MD}")
    print(f"进度文件：{PROGRESS_CSV}")
    print(f"行情缓存：{PRICE_CACHE_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
