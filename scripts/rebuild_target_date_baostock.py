#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 baostock 重建或增量修复某个目标日期的全市场行情缓存。

本脚本用于修复日常增量更新卡住或 partial-date 覆盖不足的问题：
- 支持只补目标日期缺失股票，抓取完成前不改动主缓存；
- 不删除其他历史日期，不清空整个缓存；
- 使用 baostock 未复权价格逐只股票重拉目标日期；
- 实时写入独立 progress，支持 --resume；
- 完成后自动运行 validate_price_cache.py 和 check_data_freshness.py。

边界声明：不修改 Sequoia-X 核心代码，不写 Sequoia-X SQLite 数据库，
不接自动交易，不做实盘下单。
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import csv
import fcntl
import json
import signal
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
ARCHIVE_DIR = OUTPUT_DIR / "archive"
PRICE_CACHE_CSV = OUTPUT_DIR / "full_market_recent_price_cache.csv"
REPORT_MD = OUTPUT_DIR / "rebuild_target_date_report.md"
STATUS_JSON = OUTPUT_DIR / "rebuild_target_date_status.json"
LEGACY_PROGRESS_CSV = OUTPUT_DIR / "rebuild_target_date_progress.csv"
LEGACY_STAGING_CSV = OUTPUT_DIR / "rebuild_target_date_rows.csv"
PROGRESS_CSV = LEGACY_PROGRESS_CSV
STAGING_CSV = LEGACY_STAGING_CSV
MARKET_CACHE_LOCK = PROJECT_ROOT / "qq_bot" / "data" / "runtime" / "market_sync.lock"

BAOSTOCK_FIELDS = "date,code,open,high,low,close,volume,amount"
BAOSTOCK_ADJUSTFLAG_UNADJUSTED = "3"
ADJUST_FLAG = "unadjusted"
PRICE_COLUMNS = ["open", "high", "low", "close"]
PRICE_FIELDS = [
    "stock_code",
    "date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
    "adjust_flag",
    "source",
    "updated_at",
]
PROGRESS_FIELDS = ["target_date", "stock_code", "status", "updated_rows", "latest_date", "error_message", "updated_at"]
MAX_SUSPICIOUS_CLOSE = 500.0
MAX_ALLOWED_DAILY_RETURN = 0.30
EFFECTIVE_TARGET_COVERAGE = 4406


@dataclass
class FetchResult:
    """单只股票目标日拉取结果。"""

    stock_code: str
    status: str
    rows: list[dict[str, Any]]
    latest_date: str = ""
    error_message: str = ""


def now_text() -> str:
    """返回当前时间字符串。"""

    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """解析命令行参数。"""

    parser = argparse.ArgumentParser(description="专门用 baostock 重建某个目标日期的全市场行情缓存")
    parser.add_argument("--target-date", required=True, help="目标日期，格式 YYYY-MM-DD")
    parser.add_argument("--resume", action="store_true", help="从本脚本独立 progress/staging 继续")
    parser.add_argument("--missing-only", action="store_true", help="仅抓取目标日期尚未覆盖的股票，完成后原子合并")
    parser.add_argument("--limit", type=int, default=0, help="调试用：最多处理 N 只股票，0 表示不限制")
    parser.add_argument("--sleep", type=float, default=0.03, help="单只股票之间暂停秒数，默认 0.03")
    parser.add_argument("--relogin-every", type=int, default=800, help="每处理 N 只后主动重新登录 baostock，默认 800；0 表示不主动重登")
    parser.add_argument("--login-retries", type=int, default=3, help="遇到用户未登录时重登重试次数，默认 3")
    parser.add_argument("--request-timeout", type=int, default=45, help="单只股票 baostock 请求超时秒数，默认 45")
    return parser.parse_args(argv)


def _migrate_legacy_state(source: Path, destination: Path, *, target_date: str, date_column: str) -> None:
    if destination.exists() or not source.exists() or not source.stat().st_size:
        return
    try:
        frame = pd.read_csv(source, dtype=str).fillna("")
    except (OSError, ValueError, pd.errors.ParserError):
        return
    if date_column not in frame.columns:
        return
    selected = frame.loc[frame[date_column].astype(str) == target_date].copy()
    if selected.empty:
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    selected.to_csv(destination, index=False, encoding="utf-8-sig")


def configure_target_state(
    target_date: str,
    *,
    output_dir: Path = OUTPUT_DIR,
    migrate_legacy: bool = True,
) -> dict[str, Path]:
    """Use target-specific progress and staging files to prevent cross-date corruption."""

    global PROGRESS_CSV, STAGING_CSV
    tag = target_date.replace("-", "")
    PROGRESS_CSV = output_dir / f"rebuild_target_date_{tag}_progress.csv"
    STAGING_CSV = output_dir / f"rebuild_target_date_{tag}_rows.csv"
    if migrate_legacy:
        _migrate_legacy_state(LEGACY_PROGRESS_CSV, PROGRESS_CSV, target_date=target_date, date_column="target_date")
        _migrate_legacy_state(LEGACY_STAGING_CSV, STAGING_CSV, target_date=target_date, date_column="date")
    return {"progress": PROGRESS_CSV, "staging": STAGING_CSV}


@contextmanager
def cache_merge_lock():
    """Serialize final cache read/merge/write with the realtime EOD synchronizer."""

    MARKET_CACHE_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with MARKET_CACHE_LOCK.open("a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def normalize_code(value: Any) -> str:
    """归一化股票代码为 6 位数字。"""

    text = str(value).strip()
    if "." in text:
        text = text.split(".")[-1]
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits.zfill(6) if digits else ""


def to_baostock_code(stock_code: str) -> str:
    """转换为 baostock 代码。"""

    if stock_code.startswith(("600", "601", "603", "605", "688", "689")):
        prefix = "sh"
    elif stock_code.startswith(("8", "4", "9")):
        prefix = "bj"
    else:
        prefix = "sz"
    return f"{prefix}.{stock_code}"


def safe_float(value: Any) -> float | None:
    """安全转 float。"""

    try:
        text = str(value).replace(",", "").replace("%", "").strip()
        if text in {"", "-", "--", "None", "nan"}:
            return None
        return float(text)
    except Exception:
        return None


def format_price(value: float) -> str:
    """格式化价格，避免无意义尾零。"""

    return f"{value:.4f}".rstrip("0").rstrip(".")


def ohlc_is_valid(values: dict[str, float]) -> bool:
    """检查 OHLC 是否自洽。"""

    return (
        all(values.get(col, 0) > 0 for col in PRICE_COLUMNS)
        and values["high"] >= values["low"]
        and values["low"] <= values["open"] <= values["high"]
        and values["low"] <= values["close"] <= values["high"]
    )


def normalize_price_row(row: dict[str, Any], prev_close: float | None) -> tuple[dict[str, Any] | None, str]:
    """修复或拒绝目标日异常价格单位。

    只有当原始价格相对前收跳变超过 ±30%，且 OHLC 除以 100 后恢复到 ±30% 内，
    才自动修复，防止 688/689 等快照/源数据出现 100 倍价格污染。
    """

    values: dict[str, float] = {}
    for col in PRICE_COLUMNS:
        value = safe_float(row.get(col))
        if value is None:
            return None, f"{col}缺失或不可转数值"
        values[col] = value
    if not ohlc_is_valid(values):
        return None, "OHLC结构异常"

    has_suspicious_price = any(values[col] > MAX_SUSPICIOUS_CLOSE for col in PRICE_COLUMNS)
    if prev_close and prev_close > 0:
        raw_return = values["close"] / prev_close - 1
        if abs(raw_return) > MAX_ALLOWED_DAILY_RETURN:
            scaled = {col: values[col] / 100 for col in PRICE_COLUMNS}
            scaled_return = scaled["close"] / prev_close - 1
            if has_suspicious_price and ohlc_is_valid(scaled) and abs(scaled_return) <= MAX_ALLOWED_DAILY_RETURN:
                fixed = row.copy()
                for col in PRICE_COLUMNS:
                    fixed[col] = format_price(scaled[col])
                fixed["source"] = f"{fixed.get('source', '')};price_unit_repaired_div100".strip(";")
                return fixed, "repaired_div100"
            return None, f"单日收益异常 {raw_return:.2%}"

    fixed = row.copy()
    for col in PRICE_COLUMNS:
        fixed[col] = format_price(values[col])
    return fixed, "ok"


def read_price_cache() -> pd.DataFrame:
    """读取主缓存并补齐必要字段。"""

    if not PRICE_CACHE_CSV.exists():
        raise FileNotFoundError(f"未找到主缓存：{PRICE_CACHE_CSV}")
    df = pd.read_csv(PRICE_CACHE_CSV, dtype={"stock_code": str}).fillna("")
    for col in PRICE_FIELDS:
        if col not in df.columns:
            df[col] = ""
    df["stock_code"] = df["stock_code"].map(normalize_code)
    df["date"] = df["date"].astype(str)
    return df


def backup_cache(tag: str) -> str:
    """备份主缓存。"""

    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    backup = ARCHIVE_DIR / f"full_market_recent_price_cache_{tag}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    shutil.copy2(PRICE_CACHE_CSV, backup)
    return str(backup)


def atomic_write_cache(df: pd.DataFrame) -> None:
    """原子写回主缓存。"""

    tmp = PRICE_CACHE_CSV.with_suffix(".csv.tmp")
    df.to_csv(tmp, index=False, encoding="utf-8-sig")
    tmp.replace(PRICE_CACHE_CSV)


def prepare_target_date_rebuild(
    cache: pd.DataFrame,
    target_date: str,
    resume: bool,
    *,
    preserve_existing_target: bool = False,
) -> tuple[pd.DataFrame, str, int]:
    """Prepare isolated staging and keep the main cache readable until final merge."""

    has_state = PROGRESS_CSV.exists() and STAGING_CSV.exists()
    target_count_before = int((cache["date"].astype(str) == target_date).sum())
    backup_path = ""
    if (not resume) or (resume and not has_state):
        backup_path = backup_cache(f"before_rebuild_{target_date}")
        clean_cache = (
            cache.copy()
            if preserve_existing_target
            else cache[cache["date"].astype(str) != target_date].copy()
        )
        write_progress({})
        if STAGING_CSV.exists():
            STAGING_CSV.unlink()
        return clean_cache, backup_path, target_count_before

    clean_cache = (
        cache.copy()
        if preserve_existing_target
        else cache[cache["date"].astype(str) != target_date].copy()
    )
    return clean_cache, backup_path, target_count_before


def load_stock_pool(cache: pd.DataFrame) -> list[str]:
    """从主缓存读取全股票池。"""

    codes = sorted({normalize_code(code) for code in cache["stock_code"].dropna() if normalize_code(code)})
    if not codes:
        raise RuntimeError("无法从 full_market_recent_price_cache.csv 读取股票池。")
    return codes


def select_rebuild_codes(
    cache: pd.DataFrame,
    stock_codes: list[str],
    target_date: str,
    *,
    missing_only: bool,
) -> list[str]:
    """Select the full universe or only symbols missing a target-date row."""

    if not missing_only:
        return list(stock_codes)
    target_codes = {
        normalize_code(code)
        for code in cache.loc[cache["date"].astype(str) == target_date, "stock_code"]
        if normalize_code(code)
    }
    return [code for code in stock_codes if code not in target_codes]


def prev_close_map(clean_cache: pd.DataFrame, target_date: str) -> dict[str, float]:
    """读取目标日前一条可用收盘价。"""

    work = clean_cache[clean_cache["date"].astype(str) < target_date].copy()
    work["close"] = pd.to_numeric(work["close"], errors="coerce")
    work = work.dropna(subset=["stock_code", "date", "close"]).sort_values(["stock_code", "date"])
    prev: dict[str, float] = {}
    if work.empty:
        return prev
    latest = work.groupby("stock_code").tail(1)
    for _, row in latest.iterrows():
        close = safe_float(row.get("close"))
        if close and close > 0:
            prev[str(row["stock_code"])] = close
    return prev


def read_progress() -> dict[str, dict[str, str]]:
    """读取独立 progress。"""

    if not PROGRESS_CSV.exists():
        return {}
    with PROGRESS_CSV.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return {normalize_code(row.get("stock_code", "")): row for row in reader if normalize_code(row.get("stock_code", ""))}


def write_progress(progress: dict[str, dict[str, str]]) -> None:
    """写入独立 progress。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with PROGRESS_CSV.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=PROGRESS_FIELDS)
        writer.writeheader()
        for code in sorted(progress):
            writer.writerow({field: progress[code].get(field, "") for field in PROGRESS_FIELDS})


def append_staging_rows(rows: list[dict[str, Any]]) -> None:
    """实时追加成功拉取的目标日数据。"""

    if not rows:
        return
    write_header = not STAGING_CSV.exists()
    with STAGING_CSV.open("a", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=PRICE_FIELDS)
        if write_header:
            writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in PRICE_FIELDS})


def fetch_one_stock(bs: Any, stock_code: str, target_date: str, prev_close: float | None) -> FetchResult:
    """用 baostock 拉取单只股票目标日行情。"""

    updated_at = now_text()
    try:
        rs = bs.query_history_k_data_plus(
            to_baostock_code(stock_code),
            BAOSTOCK_FIELDS,
            start_date=target_date,
            end_date=target_date,
            frequency="d",
            adjustflag=BAOSTOCK_ADJUSTFLAG_UNADJUSTED,
        )
        if rs.error_code != "0":
            return FetchResult(stock_code, "failed", [], error_message=rs.error_msg)

        rows: list[dict[str, Any]] = []
        while rs.next():
            data = dict(zip(rs.fields, rs.get_row_data()))
            if str(data.get("date", "")) != target_date:
                continue
            close = safe_float(data.get("close"))
            volume = safe_float(data.get("volume"))
            if close is None or close <= 0:
                continue
            # 停牌或无成交可能没有有效 volume，但目标日重建仍保留有 OHLC 的日线。
            row = {
                "stock_code": stock_code,
                "date": target_date,
                "open": data.get("open", ""),
                "high": data.get("high", ""),
                "low": data.get("low", ""),
                "close": data.get("close", ""),
                "volume": data.get("volume", "") if volume is not None else "",
                "amount": data.get("amount", ""),
                "adjust_flag": ADJUST_FLAG,
                "source": "baostock.query_history_k_data_plus;target_date_rebuild",
                "updated_at": updated_at,
            }
            fixed, action = normalize_price_row(row, prev_close)
            if fixed is None:
                return FetchResult(stock_code, "failed", [], error_message=f"价格安全检查失败：{action}")
            rows.append(fixed)

        if not rows:
            return FetchResult(stock_code, "empty", [], error_message="baostock 返回空数据。")
        return FetchResult(stock_code, "success", rows, latest_date=target_date)
    except Exception as exc:  # noqa: BLE001
        return FetchResult(stock_code, "failed", [], error_message=f"{type(exc).__name__}: {exc}")


class RequestTimeout(RuntimeError):
    """单只 baostock 请求超时。"""


def _timeout_handler(_signum: int, _frame: Any) -> None:
    """signal 超时处理函数。"""

    raise RequestTimeout("baostock 单只请求超时。")


def fetch_one_stock_with_timeout(
    *,
    fetch_func: Any,
    bs: Any,
    stock_code: str,
    target_date: str,
    prev_close: float | None,
    timeout: int,
) -> FetchResult:
    """带超时保护拉取单只股票，避免一个 baostock 请求卡死整条 cron。"""

    old_handler = signal.signal(signal.SIGALRM, _timeout_handler)
    signal.alarm(max(timeout, 1))
    try:
        return fetch_func(bs, stock_code, target_date, prev_close)
    except RequestTimeout as exc:
        return FetchResult(stock_code, "failed", [], error_message=str(exc))
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old_handler)


def login_baostock(bs: Any) -> tuple[bool, str]:
    """登录 baostock，返回是否成功和错误消息。"""

    login_result = bs.login()
    if getattr(login_result, "error_code", "1") != "0":
        return False, str(getattr(login_result, "error_msg", ""))
    return True, ""


def relogin_baostock(bs: Any) -> tuple[bool, str]:
    """先退出再登录；退出失败不视为致命错误。"""

    try:
        bs.logout()
    except Exception:
        pass
    return login_baostock(bs)


def load_staging_rows(target_date: str) -> pd.DataFrame:
    """读取 staging 中当前目标日的成功行。"""

    if not STAGING_CSV.exists():
        return pd.DataFrame(columns=PRICE_FIELDS)
    df = pd.read_csv(STAGING_CSV, dtype={"stock_code": str}).fillna("")
    for col in PRICE_FIELDS:
        if col not in df.columns:
            df[col] = ""
    df["stock_code"] = df["stock_code"].map(normalize_code)
    df["date"] = df["date"].astype(str)
    return df[df["date"] == target_date][PRICE_FIELDS].copy()


def merge_target_rows(
    clean_cache: pd.DataFrame,
    target_rows: pd.DataFrame,
    target_date: str,
    *,
    preserve_existing_target: bool = False,
) -> tuple[int, str]:
    """把目标日 staging 行合并回主缓存。"""

    backup_path = backup_cache(f"before_merge_rebuild_{target_date}")
    base = (
        clean_cache.copy()
        if preserve_existing_target
        else clean_cache[clean_cache["date"].astype(str) != target_date].copy()
    )
    if target_rows.empty:
        merged = base.copy()
    else:
        merged = pd.concat([base, target_rows], ignore_index=True, sort=False)
    merged["stock_code"] = merged["stock_code"].map(normalize_code)
    merged["date"] = merged["date"].astype(str)
    merged["_order"] = range(len(merged))
    merged = merged.sort_values(["stock_code", "date", "_order"]).drop_duplicates(["stock_code", "date"], keep="last")
    merged = merged.drop(columns=["_order"]).sort_values(["stock_code", "date"])
    for col in PRICE_FIELDS:
        if col not in merged.columns:
            merged[col] = ""
    atomic_write_cache(merged)
    coverage = int((merged["date"].astype(str) == target_date).sum())
    return coverage, backup_path


def run_command(command: list[str]) -> dict[str, Any]:
    """运行后置检查命令，并捕捉输出。"""

    started = time.perf_counter()
    try:
        proc = subprocess.run(command, cwd=PROJECT_ROOT, text=True, capture_output=True, timeout=600, check=False)
        return {
            "command": command,
            "returncode": proc.returncode,
            "stdout_tail": proc.stdout[-4000:],
            "stderr_tail": proc.stderr[-4000:],
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "command": command,
            "returncode": -1,
            "stdout_tail": "",
            "stderr_tail": f"{type(exc).__name__}: {exc}",
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        }


def write_reports(status: dict[str, Any]) -> None:
    """写出 JSON 和 Markdown 报告。"""

    STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# 目标日期 baostock 重建报告",
        "",
        f"- 生成时间：{status.get('generated_at')}",
        f"- 目标日期：{status.get('target_date')}",
        f"- 股票池数量：{status.get('stock_pool_count')}",
        f"- 重建前目标日行数：{status.get('target_rows_before')}",
        f"- success：{status.get('success_count')}",
        f"- empty：{status.get('empty_count')}",
        f"- failed：{status.get('failed_count')}",
        f"- 写回后目标日覆盖：{status.get('target_date_coverage')}",
        f"- 有效覆盖阈值：{status.get('effective_target_coverage')}",
        f"- 是否达到有效覆盖：{'是' if status.get('target_date_effective') else '否'}",
        f"- 删除/写回备份：`{status.get('initial_backup_path') or ''}` / `{status.get('merge_backup_path') or ''}`",
        "",
        "## 后置检查",
        "",
        f"- validate_price_cache.py 返回码：{(status.get('validate_price_cache') or {}).get('returncode')}",
        f"- check_data_freshness.py 返回码：{(status.get('check_data_freshness') or {}).get('returncode')}",
        "",
        "## 失败样例",
        "",
    ]
    failed = status.get("failed_samples") or []
    if failed:
        for item in failed[:50]:
            lines.append(f"- {item.get('stock_code')}: {item.get('error_message')}")
    else:
        lines.append("- 无。")
    lines.extend(
        [
            "",
            "## 输出文件",
            "",
            f"- progress：`{PROGRESS_CSV}`",
            f"- staging rows：`{STAGING_CSV}`",
            f"- status：`{STATUS_JSON}`",
            f"- report：`{REPORT_MD}`",
            "",
            "## 边界声明",
            "",
            "- 本脚本只维护独立行情缓存，不修改 Sequoia-X 核心代码。",
            "- 本脚本不写 Sequoia-X SQLite 数据库。",
            "- 本脚本不接自动交易，不做实盘下单。",
            "- 本脚本只删除目标日期行，不清空历史缓存。",
            "- 本报告不构成投资建议。",
        ]
    )
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    """主入口。"""

    args = parse_args()
    target_date = datetime.strptime(args.target_date, "%Y-%m-%d").date().isoformat()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    configure_target_state(target_date)
    started = time.perf_counter()

    cache = read_price_cache()
    stock_codes = load_stock_pool(cache)
    stock_codes = select_rebuild_codes(
        cache,
        stock_codes,
        target_date,
        missing_only=bool(args.missing_only),
    )
    if args.limit:
        stock_codes = stock_codes[: args.limit]

    clean_cache, initial_backup, target_rows_before = prepare_target_date_rebuild(
        cache,
        target_date,
        args.resume,
        preserve_existing_target=bool(args.missing_only),
    )
    prev_map = prev_close_map(clean_cache, target_date)
    progress = read_progress() if args.resume else {}

    try:
        import baostock as bs
    except Exception as exc:  # noqa: BLE001
        status = {
            "generated_at": now_text(),
            "target_date": target_date,
            "success": False,
            "error": f"baostock import failed: {exc}",
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "delete_full_cache": False,
            },
        }
        write_reports(status)
        return 1

    login_ok, login_error = login_baostock(bs)
    if not login_ok:
        status = {
            "generated_at": now_text(),
            "target_date": target_date,
            "success": False,
            "error": f"baostock login failed: {login_error}",
        }
        write_reports(status)
        return 1

    results: list[FetchResult] = []
    try:
        total = len(stock_codes)
        for idx, code in enumerate(stock_codes, start=1):
            old = progress.get(code, {})
            if args.resume and old.get("target_date") == target_date and old.get("status") in {"success", "empty"}:
                continue
            result = fetch_one_stock_with_timeout(
                fetch_func=fetch_one_stock,
                bs=bs,
                stock_code=code,
                target_date=target_date,
                prev_close=prev_map.get(code),
                timeout=args.request_timeout,
            )
            if result.status == "failed" and "用户未登录" in str(result.error_message):
                for retry_idx in range(1, max(args.login_retries, 0) + 1):
                    print(f"[{now_text()}] baostock 用户未登录，重登后重试 {code} ({retry_idx}/{args.login_retries})")
                    login_ok, login_error = relogin_baostock(bs)
                    if not login_ok:
                        result = FetchResult(code, "failed", [], error_message=f"baostock relogin failed: {login_error}")
                        time.sleep(max(args.sleep, 0.2))
                        continue
                    result = fetch_one_stock_with_timeout(
                        fetch_func=fetch_one_stock,
                        bs=bs,
                        stock_code=code,
                        target_date=target_date,
                        prev_close=prev_map.get(code),
                        timeout=args.request_timeout,
                    )
                    if not (result.status == "failed" and "用户未登录" in str(result.error_message)):
                        break
            results.append(result)
            progress[code] = {
                "target_date": target_date,
                "stock_code": code,
                "status": result.status,
                "updated_rows": str(len(result.rows)),
                "latest_date": result.latest_date,
                "error_message": result.error_message,
                "updated_at": now_text(),
            }
            if result.status == "success":
                append_staging_rows(result.rows)
            write_progress(progress)
            if idx % 100 == 0 or idx == total:
                print(f"[{now_text()}] progress {idx}/{total} success={sum(1 for x in progress.values() if x.get('status') == 'success')}")
            if args.relogin_every and idx % args.relogin_every == 0 and idx != total:
                print(f"[{now_text()}] 主动重登 baostock，已处理 {idx}/{total}")
                login_ok, login_error = relogin_baostock(bs)
                if not login_ok:
                    print(f"[{now_text()}] 主动重登失败：{login_error}")
            if args.sleep > 0:
                time.sleep(args.sleep)
    finally:
        bs.logout()

    target_rows = load_staging_rows(target_date)
    with cache_merge_lock():
        latest_cache = read_price_cache()
        merge_coverage, merge_backup = merge_target_rows(
            latest_cache,
            target_rows,
            target_date,
            preserve_existing_target=bool(args.missing_only),
        )

    validate_result = run_command([sys.executable, "scripts/validate_price_cache.py"])
    freshness_result = run_command([sys.executable, "scripts/check_data_freshness.py"])

    final_progress = read_progress()
    success_rows = [row for row in final_progress.values() if row.get("target_date") == target_date and row.get("status") == "success"]
    empty_rows = [row for row in final_progress.values() if row.get("target_date") == target_date and row.get("status") == "empty"]
    failed_rows = [row for row in final_progress.values() if row.get("target_date") == target_date and row.get("status") == "failed"]
    status = {
        "generated_at": now_text(),
        "target_date": target_date,
        "success": True,
        "resume": bool(args.resume),
        "missing_only": bool(args.missing_only),
        "stock_pool_count": len(stock_codes),
        "target_rows_before": target_rows_before,
        "success_count": len(success_rows),
        "empty_count": len(empty_rows),
        "failed_count": len(failed_rows),
        "target_date_coverage": merge_coverage,
        "effective_target_coverage": EFFECTIVE_TARGET_COVERAGE,
        "target_date_effective": merge_coverage > EFFECTIVE_TARGET_COVERAGE,
        "initial_backup_path": initial_backup,
        "merge_backup_path": merge_backup,
        "progress_csv": str(PROGRESS_CSV),
        "staging_csv": str(STAGING_CSV),
        "validate_price_cache": validate_result,
        "check_data_freshness": freshness_result,
        "failed_samples": failed_rows[:50],
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "project_boundary": {
            "modify_sequoia_core": False,
            "write_sequoia_db": False,
            "auto_trading": False,
            "live_order": False,
            "delete_full_cache": False,
        },
    }
    write_reports(status)
    print(f"目标日期重建报告已生成：{REPORT_MD}")
    print(f"目标日期重建状态已生成：{STATUS_JSON}")
    return 0 if validate_result.get("returncode") == 0 and freshness_result.get("returncode") == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
