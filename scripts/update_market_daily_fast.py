#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A股全市场行情极速日常增量更新器。

本脚本只维护 `outputs/full_market_recent_price_cache.csv` 独立缓存：
- 默认只补最近 3 个自然日；
- 使用 baostock 未复权价格口径；
- 增量数据与旧缓存合并，绝不把主缓存覆盖成只有最近几天；
- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库；
- 不接入自动交易，不做实盘下单，不调用真实账户。
"""

from __future__ import annotations

import argparse
import csv
import json
import multiprocessing as mp
import shutil
import time
import traceback
from dataclasses import dataclass
from datetime import date, datetime, timedelta, time as dt_time
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
DATA_DIR = PROJECT_ROOT / "data"
PRICE_CACHE_CSV = OUTPUT_DIR / "full_market_recent_price_cache.csv"
STATUS_JSON = OUTPUT_DIR / "daily_fast_update_status.json"
REPORT_MD = OUTPUT_DIR / "daily_fast_update_report.md"
FAILED_CSV = OUTPUT_DIR / "daily_fast_update_failed.csv"
PROBE_JSON = OUTPUT_DIR / "baostock_latest_probe.json"
PROBE_MD = OUTPUT_DIR / "baostock_latest_probe.md"
PROGRESS_CSV = OUTPUT_DIR / "daily_fast_update_progress.csv"
AKSHARE_STATUS_JSON = OUTPUT_DIR / "akshare_latest_snapshot_status.json"
AKSHARE_REPORT_MD = OUTPUT_DIR / "akshare_latest_snapshot_report.md"
EASTMONEY_STATUS_JSON = OUTPUT_DIR / "eastmoney_direct_snapshot_status.json"
EASTMONEY_REPORT_MD = OUTPUT_DIR / "eastmoney_direct_snapshot_report.md"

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
BAOSTOCK_FIELDS = "date,code,open,high,low,close,volume,amount"
ADJUST_FLAG = "unadjusted"
BAOSTOCK_ADJUSTFLAG_UNADJUSTED = "3"
PRICE_COLUMNS = ["open", "high", "low", "close"]
MAX_SUSPICIOUS_CLOSE = 500.0
MAX_ALLOWED_DAILY_RETURN = 0.30

MIN_EFFECTIVE_STOCK_COUNT = 4500
MIN_EFFECTIVE_RATIO = 0.85
KEEP_NATURAL_DAYS = 320
KEEP_TRADE_DAYS = 220
DEFAULT_PROBE_CODES = ["sh.600000", "sz.000001", "sh.000001"]
PROXY_ENV_VARS = ["HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"]
EASTMONEY_HOSTS = [
    "https://82.push2.eastmoney.com/api/qt/clist/get",
    "https://push2.eastmoney.com/api/qt/clist/get",
    "http://82.push2.eastmoney.com/api/qt/clist/get",
    "http://push2.eastmoney.com/api/qt/clist/get",
]
EASTMONEY_FIELDS = "f12,f14,f2,f17,f15,f16,f5,f6,f3,f18"


@dataclass
class FetchResult:
    """单只股票增量拉取结果。"""

    stock_code: str
    status: str
    rows: list[dict[str, Any]]
    latest_date: str = ""
    error_message: str = ""


def now_text() -> str:
    """返回统一格式的当前时间。"""

    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def current_proxy_env() -> dict[str, str]:
    """读取当前进程可见的代理环境变量，用于诊断 AkShare 是否继承代理。"""

    import os

    return {name: os.environ.get(name, "") for name in PROXY_ENV_VARS if os.environ.get(name)}


def clear_proxy_env() -> None:
    """清除常见代理环境变量，供 --no-proxy 模式使用。"""

    import os

    for name in PROXY_ENV_VARS:
        os.environ.pop(name, None)


def disable_requests_trust_env() -> None:
    """尽量禁用 requests 从环境变量读取代理。"""

    try:
        import requests

        old_init = requests.sessions.Session.__init__

        def patched_init(self: Any, *args: Any, **kwargs: Any) -> None:
            old_init(self, *args, **kwargs)
            self.trust_env = False

        requests.sessions.Session.__init__ = patched_init
    except Exception:
        # requests 不是本脚本直接依赖；这里失败不影响后续报告。
        return


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""

    parser = argparse.ArgumentParser(description="使用 Eastmoney/AkShare 快照或 baostock 增量补全全市场行情缓存")
    parser.add_argument("--source", choices=["auto", "eastmoney", "akshare", "baostock"], default="auto", help="数据源，默认 auto：Eastmoney -> AkShare -> baostock")
    parser.add_argument("--days", type=int, default=3, help="默认只更新最近 N 个自然日，默认 3")
    parser.add_argument("--target-date", default="", help="指定目标日期 YYYY-MM-DD；指定后即使探测未更新也会尝试拉取")
    parser.add_argument("--resume", action="store_true", help="断点续传，跳过本轮进度中已 success 的股票")
    parser.add_argument("--retry-failed", action="store_true", help="只重试上次失败股票")
    parser.add_argument("--limit", type=int, default=0, help="最多更新 N 只股票；0 表示不限制")
    parser.add_argument("--sleep", type=float, default=0.05, help="单只股票之间暂停秒数，默认 0.05")
    parser.add_argument("--akshare-timeout", type=int, default=45, help="AkShare 快照请求超时秒数，默认 45")
    parser.add_argument("--no-proxy", action="store_true", help="AkShare 请求子进程清除代理环境变量，并尽量禁用 requests trust_env")
    parser.add_argument("--no-fallback", action="store_true", help="AkShare 失败时不 fallback 到 baostock")
    parser.add_argument("--only-missing-target-date", action="store_true", help="仅补目标日期缺失的股票，必须配合 --target-date")
    return parser.parse_args()


def normalize_code(value: Any) -> str:
    """归一化股票代码为 6 位数字字符串。"""

    text = str(value).strip()
    if "." in text:
        text = text.split(".")[-1]
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits.zfill(6) if digits else ""


def to_baostock_code(stock_code: str) -> str:
    """将 6 位股票代码转换为 baostock 代码。"""

    # 沪市主板/科创板使用 sh；北交所股票尝试 bj；其他常见深市代码使用 sz。
    if stock_code.startswith(("600", "601", "603", "605", "688", "689")):
        prefix = "sh"
    elif stock_code.startswith(("8", "4", "9")):
        prefix = "bj"
    else:
        prefix = "sz"
    return f"{prefix}.{stock_code}"


def calc_effective_threshold(stock_pool_count: int) -> int:
    """计算最新有效全市场日期覆盖阈值。"""

    if stock_pool_count <= 0:
        return MIN_EFFECTIVE_STOCK_COUNT
    return int(min(MIN_EFFECTIVE_STOCK_COUNT, max(1, stock_pool_count * MIN_EFFECTIVE_RATIO)))


def read_price_cache() -> pd.DataFrame:
    """读取旧主缓存；旧缓存不存在时返回空表。"""

    if not PRICE_CACHE_CSV.exists():
        return pd.DataFrame(columns=PRICE_FIELDS)
    df = pd.read_csv(PRICE_CACHE_CSV, dtype={"stock_code": str})
    for col in PRICE_FIELDS:
        if col not in df.columns:
            df[col] = ""
    df = df[PRICE_FIELDS].copy()
    df["stock_code"] = df["stock_code"].apply(normalize_code)
    df["date"] = df["date"].astype(str)
    return df.dropna(subset=["stock_code", "date"])


def read_codes_from_stock_basic(path: Path) -> set[str]:
    """从股票基础信息缓存读取股票代码；文件缺失时不报错。"""

    if not path.exists():
        return set()
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            return {normalize_code(row.get("stock_code", "")) for row in reader if normalize_code(row.get("stock_code", ""))}
    except Exception:
        return set()


def load_stock_pool(old_cache: pd.DataFrame) -> tuple[list[str], list[str]]:
    """优先从旧缓存识别股票池，股票基础缓存只作为补充。"""

    notes: list[str] = []
    codes = set()
    if not old_cache.empty:
        codes.update(code for code in old_cache["stock_code"].dropna().map(normalize_code) if code)
        notes.append(f"已从 full_market_recent_price_cache.csv 读取 {len(codes)} 个股票代码。")
    else:
        notes.append("旧全市场缓存为空或不存在。")

    for path in [DATA_DIR / "stock_basic_cache.csv", OUTPUT_DIR / "stock_basic_cache.csv"]:
        extra = read_codes_from_stock_basic(path)
        if extra:
            before = len(codes)
            codes.update(extra)
            notes.append(f"已从 {path} 补充 {len(codes) - before} 个股票代码。")
        else:
            notes.append(f"未从 {path} 读取到可用股票代码；继续使用旧缓存股票池。")
    return sorted(codes), notes


def filter_missing_target_date_codes(codes: list[str], old_cache: pd.DataFrame, target_date: str) -> tuple[list[str], str]:
    """只保留目标日期尚未写入缓存的股票代码。"""

    if not target_date or old_cache.empty:
        return codes, f"目标日期 {target_date or '未指定'} 在旧缓存中没有可判定记录，本次保留全部股票池。"
    existing_codes = set(
        old_cache.loc[old_cache["date"].astype(str) == target_date, "stock_code"]
        .dropna()
        .map(normalize_code)
    )
    filtered = [code for code in codes if normalize_code(code) not in existing_codes]
    note = (
        f"启用 only_missing_target_date：目标日期 {target_date} 已有 {len(existing_codes)} 只股票，"
        f"本次仅补 {len(filtered)} 只缺失股票。"
    )
    return filtered, note


def coverage_stats(df: pd.DataFrame, stock_pool_count: int | None = None) -> dict[str, Any]:
    """统计缓存最大日期、最新有效日期和最近 10 个日期覆盖数量。"""

    if df.empty:
        return {
            "max_date": "",
            "max_date_stock_count": 0,
            "effective_latest_date": "",
            "effective_latest_date_stock_count": 0,
            "effective_threshold": calc_effective_threshold(stock_pool_count or 0),
            "is_effective": False,
            "recent_10_date_coverage": [],
        }
    work = df.dropna(subset=["stock_code", "date"]).copy()
    work["stock_code"] = work["stock_code"].apply(normalize_code)
    coverage_df = (
        work.groupby("date")["stock_code"]
        .nunique()
        .reset_index(name="stock_count")
        .sort_values("date", ascending=False)
    )
    coverage = [{"date": str(row["date"]), "stock_count": int(row["stock_count"])} for _, row in coverage_df.iterrows()]
    pool_count = int(stock_pool_count or work["stock_code"].nunique())
    threshold = calc_effective_threshold(pool_count)
    effective = next((item for item in coverage if item["stock_count"] >= threshold), None)
    latest = coverage[0] if coverage else {"date": "", "stock_count": 0}
    return {
        "max_date": latest["date"],
        "max_date_stock_count": latest["stock_count"],
        "effective_latest_date": effective["date"] if effective else "",
        "effective_latest_date_stock_count": effective["stock_count"] if effective else 0,
        "effective_threshold": threshold,
        "is_effective": bool(effective),
        "recent_10_date_coverage": coverage[:10],
    }


def probe_baostock_latest(bs: Any) -> dict[str, Any]:
    """用少量代表性代码探测 baostock 当前能返回到哪一天。"""

    start = (date.today() - timedelta(days=7)).isoformat()
    end = date.today().isoformat()
    results: list[dict[str, Any]] = []
    max_date = ""
    for code in DEFAULT_PROBE_CODES:
        try:
            rs = bs.query_history_k_data_plus(
                code,
                BAOSTOCK_FIELDS,
                start_date=start,
                end_date=end,
                frequency="d",
                adjustflag=BAOSTOCK_ADJUSTFLAG_UNADJUSTED,
            )
            rows: list[str] = []
            if rs.error_code == "0":
                while rs.next():
                    row = dict(zip(rs.fields, rs.get_row_data()))
                    if row.get("date"):
                        rows.append(row["date"])
            latest = max(rows) if rows else ""
            if latest:
                max_date = max(max_date, latest)
            results.append({"code": code, "status": "success" if latest else "empty", "latest_date": latest, "rows": len(rows), "error": ""})
        except Exception as exc:  # noqa: BLE001 - 探测失败必须写入报告。
            results.append({"code": code, "status": "failed", "latest_date": "", "rows": 0, "error": repr(exc)})
    payload = {
        "generated_at": now_text(),
        "start_date": start,
        "end_date": end,
        "probe_codes": DEFAULT_PROBE_CODES,
        "baostock_max_date": max_date,
        "results": results,
        "adjustflag": BAOSTOCK_ADJUSTFLAG_UNADJUSTED,
        "adjust_flag": ADJUST_FLAG,
    }
    PROBE_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_probe_report(payload)
    return payload


def write_probe_report(payload: dict[str, Any]) -> None:
    """写出 baostock 最新日期探测报告。"""

    lines = [
        "# baostock 最新可用日期探测",
        "",
        f"- 生成时间：{payload['generated_at']}",
        f"- 探测区间：{payload['start_date']} ~ {payload['end_date']}",
        f"- baostock 当前可返回最大日期：{payload.get('baostock_max_date') or '未知'}",
        f"- adjustflag：`{payload.get('adjustflag')}`（未复权）",
        "",
        "## 探测明细",
        "",
        "| code | status | latest_date | rows | error |",
        "|---|---|---|---:|---|",
    ]
    for item in payload.get("results", []):
        lines.append(
            f"| {item.get('code')} | {item.get('status')} | {item.get('latest_date') or ''} | {item.get('rows', 0)} | {item.get('error') or ''} |"
        )
    lines.extend(
        [
            "",
            "## 边界声明",
            "",
            "- 本探测只用于判断是否需要进行全市场缓存增量更新。",
            "- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。",
            "- 不构成投资建议，不做自动交易，不做实盘下单。",
        ]
    )
    PROBE_MD.write_text("\n".join(lines), encoding="utf-8")


def run_baostock_probe_safely() -> tuple[dict[str, Any], float]:
    """单独运行 baostock 探测；失败时返回可写入报告的结构。"""

    start_ts = time.perf_counter()
    try:
        import baostock as bs

        login = bs.login()
        if getattr(login, "error_code", "1") != "0":
            reason = f"baostock 登录失败：{getattr(login, 'error_msg', '')}"
            return {"baostock_max_date": "", "results": [], "error": reason}, time.perf_counter() - start_ts
        try:
            return probe_baostock_latest(bs), time.perf_counter() - start_ts
        finally:
            bs.logout()
    except Exception as exc:  # noqa: BLE001 - 探测失败不能阻断 AkShare 报告。
        return {"baostock_max_date": "", "results": [], "error": repr(exc)}, time.perf_counter() - start_ts


def find_column(columns: list[str], candidates: list[str]) -> str:
    """在 AkShare 返回字段中按候选名自动匹配列。"""

    normalized = {str(col).strip().lower(): str(col) for col in columns}
    for candidate in candidates:
        if candidate.lower() in normalized:
            return normalized[candidate.lower()]
    for col in columns:
        text = str(col).strip().lower()
        if any(candidate.lower() in text for candidate in candidates):
            return str(col)
    return ""


def parse_snapshot_date(df: pd.DataFrame, date_col: str) -> tuple[str, str, str]:
    """从 AkShare 快照字段中解析真实日期；解析不到则返回空。"""

    if not date_col or date_col not in df.columns:
        return "", "", "AkShare 快照未提供交易日期"
    values = df[date_col].dropna().astype(str)
    parsed: list[str] = []
    for value in values.head(200):
        text = value.strip()
        match = pd.Series([text]).str.extract(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2})").iloc[0, 0]
        if pd.notna(match):
            parsed.append(str(match).replace("/", "-"))
            continue
        match = pd.Series([text]).str.extract(r"(\d{8})").iloc[0, 0]
        if pd.notna(match):
            raw = str(match)
            parsed.append(f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}")
    if not parsed:
        return "", date_col, "AkShare 日期字段存在，但未能解析为 YYYY-MM-DD"
    return max(set(parsed), key=parsed.count), date_col, "AkShare 快照提供了可解析交易日期"


def numeric_series(series: pd.Series) -> pd.Series:
    """把 AkShare 数值字段转为 float，兼容逗号、横线和空值。"""

    return pd.to_numeric(
        series.astype(str).str.replace(",", "", regex=False).str.replace("%", "", regex=False).replace({"-": "", "--": "", "nan": ""}),
        errors="coerce",
    )


def classify_snapshot_type(snapshot_date: str, row_count: int, threshold: int) -> str:
    """判断 AkShare 快照是盘中快照还是收盘候选快照。"""

    now = datetime.now()
    if snapshot_date == now.date().isoformat() and now.time() < dt_time(15, 30):
        return "intraday_snapshot"
    if row_count >= threshold and now.time() >= dt_time(15, 30):
        return "close_snapshot_candidate"
    if snapshot_date and snapshot_date < now.date().isoformat() and row_count >= threshold:
        return "close_snapshot_candidate"
    return "intraday_snapshot"


def is_weekday(value: date) -> bool:
    """简单判断是否工作日；节假日仍需由数据源和报告人工确认。"""

    return value.weekday() < 5


def safe_float(value: Any) -> float | None:
    """把东方财富数值字段转为 float，无法转换则返回 None。"""

    try:
        text = str(value).replace(",", "").replace("%", "").strip()
        if text in {"", "-", "--", "None", "nan"}:
            return None
        return float(text)
    except Exception:
        return None


def format_price(value: float) -> str:
    """把修复后的价格统一写成紧凑小数字符串，避免 4841 这类分单位污染缓存。"""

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

    东方财富快照偶尔会把价格按“分”返回，例如 4841 代表 48.41。
    本函数只在“除以 100 后与前收连续性恢复正常”时自动修复；否则拒绝写入该行。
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


def build_prev_close_map(cache: pd.DataFrame) -> dict[tuple[str, str], float]:
    """为新数据构造每只股票每个日期之前的最近收盘价映射。"""

    if cache.empty:
        return {}
    work = cache[["stock_code", "date", "close"]].copy()
    work["stock_code"] = work["stock_code"].apply(normalize_code)
    work["date"] = work["date"].astype(str)
    work["close"] = pd.to_numeric(work["close"], errors="coerce")
    work = work.dropna(subset=["stock_code", "date", "close"]).sort_values(["stock_code", "date"])
    prev_map: dict[tuple[str, str], float] = {}
    last_close: dict[str, float] = {}
    for _, item in work.iterrows():
        code = str(item["stock_code"])
        date_text = str(item["date"])
        if code in last_close:
            prev_map[(code, date_text)] = float(last_close[code])
        last_close[code] = float(item["close"])
    return prev_map


def clean_new_rows_against_cache(old_cache: pd.DataFrame, new_rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """合并写入前清洗新行情行，只修复/剔除异常新行，不动旧缓存其他历史。"""

    prev_map = build_prev_close_map(old_cache)
    last_close: dict[str, float] = {}
    cleaned: list[dict[str, Any]] = []
    audit_rows: list[dict[str, Any]] = []
    sorted_rows = sorted(new_rows, key=lambda row: (normalize_code(row.get("stock_code", "")), str(row.get("date", ""))))
    for row in sorted_rows:
        code = normalize_code(row.get("stock_code", ""))
        date_text = str(row.get("date", ""))
        prev_close = last_close.get(code)
        if prev_close is None:
            prev_close = prev_map.get((code, date_text))
            if prev_close is None and not old_cache.empty:
                history = old_cache[(old_cache["stock_code"].map(normalize_code) == code) & (old_cache["date"].astype(str) < date_text)].copy()
                if not history.empty:
                    history["close"] = pd.to_numeric(history["close"], errors="coerce")
                    history = history.dropna(subset=["close"]).sort_values("date")
                    if not history.empty:
                        prev_close = float(history.iloc[-1]["close"])
        fixed, action = normalize_price_row(row, prev_close)
        audit_rows.append(
            {
                "stock_code": code,
                "date": date_text,
                "source": row.get("source", ""),
                "prev_close": prev_close if prev_close is not None else "",
                "raw_close": row.get("close", ""),
                "action": action,
            }
        )
        if fixed is None:
            continue
        fixed["stock_code"] = code
        cleaned.append(fixed)
        close = safe_float(fixed.get("close"))
        if close is not None:
            last_close[code] = close
    rejected = [row for row in audit_rows if not str(row["action"]).startswith(("ok", "repaired"))]
    repaired = [row for row in audit_rows if str(row["action"]).startswith("repaired")]
    return cleaned, {
        "input_rows": len(new_rows),
        "clean_rows": len(cleaned),
        "repaired_rows": len(repaired),
        "rejected_rows": len(rejected),
        "audit_sample": audit_rows[:50],
    }


def decide_direct_snapshot_date(args: argparse.Namespace, before_stats: dict[str, Any]) -> dict[str, Any]:
    """决定东方财富快照写入日期，避免使用系统日期硬填。"""

    now = datetime.now()
    if args.target_date:
        return {
            "snapshot_date": args.target_date,
            "date_source": "target-date",
            "date_judgement": "东方财富快照源未必提供明确交易日期；本次按用户 target-date 标记，适合收盘后人工确认使用。",
            "snapshot_type": "close_snapshot_candidate",
            "possible_intraday": False,
            "can_write_cache": True,
        }
    if is_weekday(now.date()) and now.time() >= dt_time(15, 30):
        return {
            "snapshot_date": now.date().isoformat(),
            "date_source": "current_after_close",
            "date_judgement": "当前为工作日 15:30 之后，使用当天日期作为收盘快照候选；仍需注意东方财富快照源不等同官方日线。",
            "snapshot_type": "close_snapshot_candidate",
            "possible_intraday": False,
            "can_write_cache": True,
        }
    if is_weekday(now.date()) and now.time() < dt_time(15, 30):
        return {
            "snapshot_date": "",
            "date_source": "uncertain",
            "date_judgement": "当前处于可能盘中时段，东方财富快照不得伪装成正式收盘日线；未指定 target-date，因此不写入主缓存。",
            "snapshot_type": "intraday_snapshot",
            "possible_intraday": True,
            "can_write_cache": False,
        }
    probe, elapsed = run_baostock_probe_safely()
    probe_date = probe.get("baostock_max_date") or ""
    if probe_date:
        return {
            "snapshot_date": probe_date,
            "date_source": "baostock_probe_inferred",
            "date_judgement": f"当前非交易时段或周末，使用 baostock 探测最大日期 {probe_date} 谨慎推断；快照源本身未提供明确日期。",
            "snapshot_type": "close_snapshot_candidate",
            "possible_intraday": False,
            "can_write_cache": True,
            "baostock_probe_for_date": probe,
            "baostock_probe_elapsed_seconds": round(elapsed, 3),
        }
    latest_effective = before_stats.get("effective_latest_date") or ""
    return {
        "snapshot_date": "",
        "date_source": "uncertain",
        "date_judgement": f"快照没有明确日期，baostock 探测也未能确认；本地最新有效日期为 {latest_effective or '未知'}，本次不写入主缓存。",
        "snapshot_type": "unknown",
        "possible_intraday": False,
        "can_write_cache": False,
    }


def fetch_eastmoney_direct_snapshot(args: argparse.Namespace, before_stats: dict[str, Any], stock_pool_count: int) -> tuple[dict[str, Any], list[dict[str, Any]], float]:
    """使用 requests 直连东方财富 push2 API 获取全市场快照。"""

    start_ts = time.perf_counter()
    status: dict[str, Any] = {
        "generated_at": now_text(),
        "source_mode": args.source,
        "no_proxy": bool(args.no_proxy),
        "no_fallback": bool(args.no_fallback),
        "success": False,
        "request_hosts": EASTMONEY_HOSTS,
        "used_host": "",
        "elapsed_seconds": 0.0,
        "raw_row_count": 0,
        "valid_row_count": 0,
        "invalid_row_count": 0,
        "abnormal_price_count": 0,
        "field_mapping": {
            "stock_code": "f12",
            "stock_name": "f14",
            "close": "f2",
            "open": "f17",
            "high": "f15",
            "low": "f16",
            "volume": "f5",
            "amount": "f6",
            "pct_chg": "f3",
            "prev_close": "f18",
        },
        "snapshot_date": "",
        "date_source": "",
        "date_judgement": "",
        "snapshot_type": "",
        "possible_intraday": False,
        "can_write_cache": False,
        "written_to_cache": False,
        "fallback": False,
        "fallback_to": "",
        "failure_reason": "",
        "traceback_summary": "",
        "host_attempts": [],
        "proxy_env_before": current_proxy_env(),
        "proxy_env_after": {},
    }
    rows: list[dict[str, Any]] = []
    try:
        import requests

        clear_proxy_env()
        status["proxy_env_after"] = current_proxy_env()
        session = requests.Session()
        session.trust_env = False
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36",
            "Referer": "https://quote.eastmoney.com/center/gridlist.html",
            "Accept": "application/json,text/plain,*/*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Connection": "close",
        }
        params_base = {
            "po": "1",
            "np": "1",
            "ut": "bd1d9ddb04089700cf9c27f6f7426281",
            "fltt": "2",
            "invt": "2",
            "fid": "f12",
            "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
            "fields": EASTMONEY_FIELDS,
        }
        all_items: list[dict[str, Any]] = []
        for host in EASTMONEY_HOSTS:
            host_items: list[dict[str, Any]] = []
            host_error = ""
            try:
                page = 1
                # 东方财富接口常见单页上限是 100，即使传更大 pz 也可能只返回 100。
                page_size = 100
                total = 0
                while True:
                    params = {**params_base, "pn": str(page), "pz": str(page_size)}
                    resp = session.get(host, params=params, headers=headers, timeout=12, proxies={"http": None, "https": None})
                    resp.raise_for_status()
                    payload = resp.json()
                    data = payload.get("data") or {}
                    diff = data.get("diff") or []
                    if isinstance(diff, dict):
                        diff = list(diff.values())
                    if not diff:
                        break
                    host_items.extend(diff)
                    total = int(data.get("total") or total or 0)
                    if total and len(host_items) >= total:
                        break
                    page += 1
                    if page > 80:
                        break
                if host_items:
                    all_items = host_items
                    status["used_host"] = host
                    status["host_attempts"].append({"host": host, "success": True, "rows": len(host_items), "error": ""})
                    break
                host_error = "接口返回空 diff。"
            except Exception as exc:  # noqa: BLE001 - 每个 host 失败后继续尝试备用。
                host_error = f"{type(exc).__name__}: {exc}"
            status["host_attempts"].append({"host": host, "success": False, "rows": len(host_items), "error": host_error})

        status["raw_row_count"] = len(all_items)
        if not all_items:
            status["failure_reason"] = "所有 Eastmoney direct host 均未返回可用股票快照。"
            return status, rows, time.perf_counter() - start_ts

        date_info = decide_direct_snapshot_date(args, before_stats)
        status.update(date_info)
        if not status.get("can_write_cache") or not status.get("snapshot_date"):
            status["failure_reason"] = status.get("date_judgement") or "无法确认快照日期。"
            return status, rows, time.perf_counter() - start_ts

        invalid = 0
        abnormal = 0
        updated_at = now_text()
        for item in all_items:
            code = normalize_code(item.get("f12", ""))
            close = safe_float(item.get("f2"))
            open_price = safe_float(item.get("f17"))
            high = safe_float(item.get("f15"))
            low = safe_float(item.get("f16"))
            volume = safe_float(item.get("f5"))
            amount = safe_float(item.get("f6"))
            if not code or close is None or open_price is None or high is None or low is None or amount is None:
                invalid += 1
                continue
            if close <= 0 or open_price <= 0 or high <= 0 or low <= 0 or amount <= 0:
                invalid += 1
                continue
            if high < low or close > high * 1.5 or close < low * 0.5:
                abnormal += 1
                continue
            rows.append(
                {
                    "stock_code": code,
                    "date": status["snapshot_date"],
                    "open": open_price,
                    "high": high,
                    "low": low,
                    "close": close,
                    "volume": volume if volume is not None else "",
                    "amount": amount,
                    "adjust_flag": ADJUST_FLAG,
                    "source": "eastmoney.push2.clist.direct",
                    "updated_at": updated_at,
                }
            )
        status["valid_row_count"] = len(rows)
        status["invalid_row_count"] = invalid
        status["abnormal_price_count"] = abnormal
        threshold = calc_effective_threshold(stock_pool_count or len(rows))
        status["effective_threshold"] = threshold
        status["full_market_coverage"] = len(rows) >= threshold
        status["success"] = bool(rows)
        if not rows:
            status["failure_reason"] = "Eastmoney direct 返回数据全部被过滤，未生成可写入行。"
        return status, rows, time.perf_counter() - start_ts
    except Exception as exc:  # noqa: BLE001 - 顶层失败要写 traceback 摘要。
        status["failure_reason"] = f"{type(exc).__name__}: {exc}"
        status["traceback_summary"] = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__, limit=5))
        return status, rows, time.perf_counter() - start_ts
    finally:
        status["elapsed_seconds"] = round(time.perf_counter() - start_ts, 3)


def write_eastmoney_report(status: dict[str, Any]) -> None:
    """写出 Eastmoney direct 快照报告。"""

    EASTMONEY_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# Eastmoney Direct 最新全市场快照报告",
        "",
        f"- 生成时间：{status.get('generated_at') or now_text()}",
        f"- Eastmoney direct 是否成功：{'是' if status.get('success') else '否'}",
        f"- 请求成功 host：`{status.get('used_host') or '无'}`",
        f"- 请求耗时：{status.get('elapsed_seconds', 0)} 秒",
        f"- 返回股票数量：{status.get('raw_row_count', 0)}",
        f"- 有效股票数量：{status.get('valid_row_count', 0)}",
        f"- 是否达到全市场覆盖阈值：{'是' if status.get('full_market_coverage') else '否'}",
        f"- 无效股票数量：{status.get('invalid_row_count', 0)}",
        f"- 异常价格数量：{status.get('abnormal_price_count', 0)}",
        f"- 快照日期：{status.get('snapshot_date') or '未知'}",
        f"- 快照日期来源：{status.get('date_source') or 'uncertain'}",
        f"- 快照日期判断：{status.get('date_judgement') or '无'}",
        f"- 是否可能是盘中快照：{'是' if status.get('possible_intraday') else '否'}",
        f"- 是否写入主缓存：{'是' if status.get('written_to_cache') else '否'}",
        f"- 是否 fallback：{'是' if status.get('fallback') else '否'}",
        f"- fallback 到哪个源：{status.get('fallback_to') or '无'}",
        f"- 失败原因：{status.get('failure_reason') or '无'}",
        "",
        "## Host 尝试明细",
        "",
        "| host | success | rows | error |",
        "|---|---|---:|---|",
    ]
    for item in status.get("host_attempts", []):
        lines.append(f"| {item.get('host')} | {item.get('success')} | {item.get('rows', 0)} | {item.get('error') or ''} |")
    lines.extend(["", "## 字段映射", "", "| 缓存字段 | Eastmoney 字段 |", "|---|---|"])
    for key, value in (status.get("field_mapping") or {}).items():
        lines.append(f"| {key} | {value} |")
    if status.get("traceback_summary"):
        lines.extend(["", "## Traceback 摘要", "", "```text", str(status["traceback_summary"])[:2000], "```"])
    lines.extend(
        [
            "",
            "## 边界声明",
            "",
            "- Eastmoney direct 使用 requests 直连 push2 API，不依赖 AkShare。",
            "- 请求禁用系统代理：Session.trust_env=False，并传入 proxies={http: None, https: None}。",
            "- 如果快照不能确认日期，不会强行写入主缓存。",
            "- 如果快照是盘中数据，不得伪装成正式收盘日线。",
            "- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。",
            "- 不构成投资建议，不做自动交易，不做实盘下单。",
        ]
    )
    EASTMONEY_REPORT_MD.write_text("\n".join(lines), encoding="utf-8")


def _akshare_spot_worker(queue: mp.Queue, no_proxy: bool) -> None:
    """子进程执行 AkShare 请求，避免网络挂起拖死主流程。"""

    version = ""
    try:
        proxy_env_before = current_proxy_env()
        if no_proxy:
            clear_proxy_env()
            disable_requests_trust_env()
        proxy_env_after = current_proxy_env()
        import akshare as ak

        version = getattr(ak, "__version__", "unknown")
        df = ak.stock_zh_a_spot_em()
        queue.put(
            {
                "ok": True,
                "importable": True,
                "version": version,
                "df": df,
                "error": "",
                "proxy_env_before": proxy_env_before,
                "proxy_env_after": proxy_env_after,
            }
        )
    except Exception as exc:  # noqa: BLE001 - 子进程异常需要传回主进程写报告。
        queue.put(
            {
                "ok": False,
                "importable": bool(version),
                "version": version,
                "df": None,
                "error": f"{type(exc).__name__}: {exc}",
                "proxy_env_before": locals().get("proxy_env_before", {}),
                "proxy_env_after": locals().get("proxy_env_after", {}),
            }
        )


def load_akshare_spot_with_timeout(timeout: int, no_proxy: bool) -> tuple[bool, bool, str, pd.DataFrame, str, dict[str, str], dict[str, str]]:
    """带超时保护调用 AkShare 东方财富全市场快照。"""

    queue: mp.Queue = mp.Queue()
    proc = mp.Process(target=_akshare_spot_worker, args=(queue, no_proxy))
    proc.start()
    proc.join(max(timeout, 1))
    if proc.is_alive():
        proc.terminate()
        proc.join(5)
        return False, False, "", pd.DataFrame(), f"AkShare stock_zh_a_spot_em 超过 {timeout} 秒未返回，已终止。", current_proxy_env(), {}
    if queue.empty():
        return False, False, "", pd.DataFrame(), "AkShare 子进程未返回结果。", current_proxy_env(), {}
    result = queue.get()
    if not result.get("ok"):
        return (
            False,
            bool(result.get("importable")),
            str(result.get("version") or ""),
            pd.DataFrame(),
            str(result.get("error") or "AkShare 请求失败。"),
            result.get("proxy_env_before") or {},
            result.get("proxy_env_after") or {},
        )
    return True, True, str(result.get("version") or ""), result["df"], "", result.get("proxy_env_before") or {}, result.get("proxy_env_after") or {}


def try_akshare_snapshot(args: argparse.Namespace, before_stats: dict[str, Any], stock_pool_count: int) -> tuple[dict[str, Any], list[dict[str, Any]], float]:
    """尝试用 AkShare / 东方财富全市场快照一次性生成缓存兼容行。"""

    start_ts = time.perf_counter()
    status: dict[str, Any] = {
        "generated_at": now_text(),
        "source_mode": getattr(args, "source", "auto"),
        "no_proxy": bool(getattr(args, "no_proxy", False)),
        "no_fallback": bool(getattr(args, "no_fallback", False)),
        "force_akshare_mode": getattr(args, "source", "") == "akshare",
        "proxy_env_detected_main": current_proxy_env(),
        "proxy_env_detected_worker_before": {},
        "proxy_env_detected_worker_after": {},
        "akshare_importable": False,
        "akshare_version": "",
        "function_used": "stock_zh_a_spot_em",
        "raw_row_count": 0,
        "mapped_row_count": 0,
        "field_mapping": {},
        "snapshot_date": "",
        "date_column": "",
        "date_judgement": "",
        "date_source": "",
        "snapshot_type": "",
        "usable_for_daily_cache": False,
        "abnormal_price_count": 0,
        "fallback_to_baostock": False,
        "failure_reason": "",
        "elapsed_seconds": 0.0,
    }
    rows: list[dict[str, Any]] = []
    try:
        # 先在主进程做轻量 import 检查；真正网络请求仍放到子进程防卡死。
        try:
            import akshare as ak  # type: ignore

            status["akshare_importable"] = True
            status["akshare_version"] = getattr(ak, "__version__", "unknown")
        except Exception as exc:  # noqa: BLE001
            status["failure_reason"] = f"AkShare import 失败：{type(exc).__name__}: {exc}"
            return status, rows, time.perf_counter() - start_ts
        ok, importable, version, df, error, worker_proxy_before, worker_proxy_after = load_akshare_spot_with_timeout(
            int(getattr(args, "akshare_timeout", 45)),
            bool(getattr(args, "no_proxy", False)),
        )
        status["proxy_env_detected_worker_before"] = worker_proxy_before
        status["proxy_env_detected_worker_after"] = worker_proxy_after
        status["akshare_importable"] = bool(status.get("akshare_importable") or importable)
        status["akshare_version"] = status.get("akshare_version") or version
        if not ok:
            status["failure_reason"] = error
            return status, rows, time.perf_counter() - start_ts
        status["raw_row_count"] = int(len(df))
        columns = [str(col) for col in df.columns]
        mapping = {
            "stock_code": find_column(columns, ["代码", "证券代码", "股票代码", "code"]),
            "stock_name": find_column(columns, ["名称", "股票名称", "name"]),
            "close": find_column(columns, ["最新价", "最新价格", "收盘", "close"]),
            "open": find_column(columns, ["今开", "开盘", "open"]),
            "high": find_column(columns, ["最高", "最高价", "high"]),
            "low": find_column(columns, ["最低", "最低价", "low"]),
            "volume": find_column(columns, ["成交量", "volume", "vol"]),
            "amount": find_column(columns, ["成交额", "amount"]),
            "pct_chg": find_column(columns, ["涨跌幅", "涨幅", "pct_chg"]),
            "date": find_column(columns, ["交易日期", "日期", "date", "更新时间", "时间"]),
        }
        status["field_mapping"] = mapping
        required = ["stock_code", "close", "open", "high", "low", "volume", "amount"]
        missing = [field for field in required if not mapping.get(field)]
        if missing:
            status["failure_reason"] = f"AkShare 字段映射缺失：{missing}"
            return status, rows, time.perf_counter() - start_ts

        explicit_date, date_col, date_msg = parse_snapshot_date(df, mapping.get("date", ""))
        probe: dict[str, Any] = {"baostock_max_date": "", "results": [], "error": "强制 AkShare 模式未执行 baostock 探测。"}
        probe_elapsed = 0.0
        if not explicit_date and getattr(args, "source", "") != "akshare":
            probe, probe_elapsed = run_baostock_probe_safely()
        status["baostock_probe_for_date"] = probe
        status["baostock_probe_elapsed_seconds"] = round(probe_elapsed, 3)
        probe_date = probe.get("baostock_max_date") or ""
        if explicit_date:
            snapshot_date = explicit_date
            date_source = "akshare_field"
            date_judgement = date_msg
        elif probe_date:
            snapshot_date = probe_date
            date_source = "baostock_probe_inferred"
            date_judgement = "AkShare 快照未提供交易日期，使用 baostock 探测最大日期谨慎推断。"
        elif getattr(args, "source", "") == "akshare":
            snapshot_date = ""
            date_source = ""
            date_judgement = "AkShare 快照未提供交易日期；强制 AkShare 模式不使用 baostock 探测推断日期。"
        else:
            snapshot_date = ""
            date_source = ""
            date_judgement = "AkShare 快照未提供交易日期，且 baostock 探测失败；不能安全写入缓存。"
        status["snapshot_date"] = snapshot_date
        status["date_column"] = date_col
        status["date_source"] = date_source
        status["date_judgement"] = date_judgement
        if not snapshot_date:
            status["failure_reason"] = date_judgement
            return status, rows, time.perf_counter() - start_ts
        if args.target_date and snapshot_date != args.target_date:
            status["failure_reason"] = f"AkShare/探测日期 {snapshot_date} 不等于目标日期 {args.target_date}，不强行写入目标日期。"
            return status, rows, time.perf_counter() - start_ts
        local_effective = before_stats.get("effective_latest_date") or ""
        if not args.target_date and local_effective and snapshot_date < local_effective:
            status["failure_reason"] = f"AkShare/探测日期 {snapshot_date} 早于本地最新有效日期 {local_effective}。"
            return status, rows, time.perf_counter() - start_ts

        work = pd.DataFrame()
        work["stock_code"] = df[mapping["stock_code"]].apply(normalize_code)
        for field in ["open", "high", "low", "close", "volume", "amount"]:
            work[field] = numeric_series(df[mapping[field]])
        work = work.dropna(subset=["stock_code", "open", "high", "low", "close"])
        work = work[work["stock_code"].str.len() == 6]
        abnormal = (
            (work["open"] <= 0)
            | (work["high"] <= 0)
            | (work["low"] <= 0)
            | (work["close"] <= 0)
            | (work["high"] < work["low"])
            | (work["close"] > work["high"] * 1.5)
            | (work["close"] < work["low"] * 0.5)
        )
        status["abnormal_price_count"] = int(abnormal.sum())
        work = work[~abnormal].copy()
        updated_at = now_text()
        for _, row in work.iterrows():
            rows.append(
                {
                    "stock_code": row["stock_code"],
                    "date": snapshot_date,
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]) if pd.notna(row["volume"]) else "",
                    "amount": float(row["amount"]) if pd.notna(row["amount"]) else "",
                    "adjust_flag": ADJUST_FLAG,
                    "source": "akshare.stock_zh_a_spot_em",
                    "updated_at": updated_at,
                }
            )
        status["mapped_row_count"] = len(rows)
        threshold = calc_effective_threshold(stock_pool_count or len(rows))
        status["snapshot_type"] = classify_snapshot_type(snapshot_date, len(rows), threshold)
        status["usable_for_daily_cache"] = bool(rows and len(rows) >= threshold)
        if not status["usable_for_daily_cache"]:
            status["failure_reason"] = f"AkShare 可用行数 {len(rows)} 未达到全市场有效阈值 {threshold}。"
        return status, rows, time.perf_counter() - start_ts
    except Exception as exc:  # noqa: BLE001 - AkShare 失败必须写报告并允许 fallback。
        status["failure_reason"] = f"{type(exc).__name__}: {exc}"
        return status, rows, time.perf_counter() - start_ts
    finally:
        status["elapsed_seconds"] = round(time.perf_counter() - start_ts, 3)


def write_akshare_report(status: dict[str, Any]) -> None:
    """写出 AkShare 快照状态 JSON 和 Markdown 报告。"""

    AKSHARE_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    mapping = status.get("field_mapping") or {}
    lines = [
        "# AkShare 最新全市场快照报告",
        "",
        f"- 生成时间：{status.get('generated_at') or now_text()}",
        f"- source 模式：{status.get('source_mode') or '未知'}",
        f"- 是否启用 --no-proxy：{'是' if status.get('no_proxy') else '否'}",
        f"- 是否启用 --no-fallback：{'是' if status.get('no_fallback') else '否'}",
        f"- 强制 AkShare 模式：{'是' if status.get('force_akshare_mode') else '否'}",
        f"- AkShare 是否可 import：{'是' if status.get('akshare_importable') else '否'}",
        f"- AkShare 版本：{status.get('akshare_version') or '未知'}",
        f"- 使用的 AkShare 函数：`{status.get('function_used') or '未执行'}`",
        f"- 拉取原始股票数量：{status.get('raw_row_count', 0)}",
        f"- 映射后可用股票数量：{status.get('mapped_row_count', 0)}",
        f"- AkShare 拉取耗时：{status.get('elapsed_seconds', 0)} 秒",
        f"- 数据日期：{status.get('snapshot_date') or '未知'}",
        f"- 日期来源：{status.get('date_source') or '无'}",
        f"- 数据日期判断：{status.get('date_judgement') or '无'}",
        f"- 快照类型：{status.get('snapshot_type') or '未知'}",
        f"- 是否认为可用于日常缓存更新：{'是' if status.get('usable_for_daily_cache') else '否'}",
        f"- 明显异常价格数量：{status.get('abnormal_price_count', 0)}",
        f"- 是否 fallback 到 baostock：{'是' if status.get('fallback_to_baostock') else '否'}",
        f"- 失败原因：{status.get('failure_reason') or '无'}",
        "",
        "## 代理环境变量检测",
        "",
        "| 位置 | 代理环境变量 |",
        "|---|---|",
        f"| 主进程 | `{json.dumps(status.get('proxy_env_detected_main') or {}, ensure_ascii=False)}` |",
        f"| AkShare 子进程清理前 | `{json.dumps(status.get('proxy_env_detected_worker_before') or {}, ensure_ascii=False)}` |",
        f"| AkShare 子进程清理后 | `{json.dumps(status.get('proxy_env_detected_worker_after') or {}, ensure_ascii=False)}` |",
        "",
        "## 字段映射",
        "",
        "| 标准字段 | AkShare 字段 |",
        "|---|---|",
    ]
    for key in ["stock_code", "stock_name", "open", "high", "low", "close", "volume", "amount", "pct_chg", "date"]:
        lines.append(f"| {key} | {mapping.get(key) or ''} |")
    lines.extend(
        [
            "",
            "## 日期与快照说明",
            "",
            "- 如果 AkShare 快照未提供交易日期，本脚本不会使用系统日期硬填。",
            "- 当前会优先使用 AkShare 字段中的日期；若不存在，则使用 baostock 探测最大日期谨慎推断，并在本报告中标注。",
            "- 如果快照是盘中数据，会标记为 `intraday_snapshot`，不得当作正式收盘日线。",
            "- 如果当前时间在 15:30 之后且覆盖全市场，可标记为 `close_snapshot_candidate`，但仍需注意其来源是东方财富快照。",
            "",
            "## 边界声明",
            "",
            "- AkShare 用于日常最新快照快速更新。",
            "- baostock 用于历史补齐和 AkShare 失败兜底。",
            "- 如果 `source=akshare`，这是强制 AkShare 模式，不 fallback baostock。",
            "- `scripts/update_full_market_baostock.py` 仍用于全量历史重建。",
            "- 本脚本不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。",
            "- 不构成投资建议，不做自动交易，不做实盘下单。",
        ]
    )
    AKSHARE_REPORT_MD.write_text("\n".join(lines), encoding="utf-8")


def calc_date_range(args: argparse.Namespace) -> tuple[str, str]:
    """计算本次 baostock 查询区间。"""

    if args.target_date:
        target = datetime.strptime(args.target_date, "%Y-%m-%d").date()
        start = target - timedelta(days=max(args.days, 1))
        end = target + timedelta(days=1)
    else:
        end = date.today()
        start = end - timedelta(days=max(args.days, 1))
    return start.isoformat(), end.isoformat()


def read_progress() -> dict[str, dict[str, str]]:
    """读取断点续传进度。"""

    if not PROGRESS_CSV.exists():
        return {}
    with PROGRESS_CSV.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return {normalize_code(row.get("stock_code", "")): row for row in reader if normalize_code(row.get("stock_code", ""))}


def write_progress(progress: dict[str, dict[str, str]]) -> None:
    """写入断点续传进度。"""

    fields = ["stock_code", "status", "updated_rows", "latest_date", "error_message", "updated_at"]
    with PROGRESS_CSV.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for code in sorted(progress):
            writer.writerow({field: progress[code].get(field, "") for field in fields})


def read_failed_codes() -> set[str]:
    """读取上次失败股票，供 --retry-failed 使用。"""

    if not FAILED_CSV.exists():
        return set()
    with FAILED_CSV.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return {normalize_code(row.get("stock_code", "")) for row in reader if normalize_code(row.get("stock_code", ""))}


def build_plan(codes: list[str], args: argparse.Namespace) -> list[str]:
    """根据 resume、retry-failed 和 limit 构造本次更新计划。"""

    progress = read_progress() if args.resume else {}
    if not args.resume and not args.retry_failed:
        write_progress({})
    failed_codes = read_failed_codes() if args.retry_failed else set()
    planned: list[str] = []
    for code in codes:
        if args.retry_failed and code not in failed_codes:
            continue
        if args.resume and progress.get(code, {}).get("status") == "success":
            # 目标日补缺时，只能跳过已经成功更新到该目标日的股票；
            # 否则旧进度会导致今天缺失股票被误认为已完成。
            if not args.only_missing_target_date:
                continue
            if args.target_date and progress.get(code, {}).get("latest_date") == args.target_date:
                continue
        planned.append(code)
        if args.limit and len(planned) >= args.limit:
            break
    return planned


def fetch_one_stock(bs: Any, stock_code: str, start_date: str, end_date: str) -> FetchResult:
    """通过 baostock 拉取单只股票最近几天日线。"""

    updated_at = now_text()
    try:
        rs = bs.query_history_k_data_plus(
            to_baostock_code(stock_code),
            BAOSTOCK_FIELDS,
            start_date=start_date,
            end_date=end_date,
            frequency="d",
            adjustflag=BAOSTOCK_ADJUSTFLAG_UNADJUSTED,
        )
        if rs.error_code != "0":
            return FetchResult(stock_code, "failed", [], error_message=rs.error_msg)
        rows: list[dict[str, Any]] = []
        prev_close: float | None = None
        while rs.next():
            data = dict(zip(rs.fields, rs.get_row_data()))
            date_text = data.get("date", "")
            close = pd.to_numeric(data.get("close", ""), errors="coerce")
            if not date_text or pd.isna(close) or float(close) <= 0:
                continue
            row = {
                "stock_code": stock_code,
                "date": date_text,
                "open": data.get("open", ""),
                "high": data.get("high", ""),
                "low": data.get("low", ""),
                "close": data.get("close", ""),
                "volume": data.get("volume", ""),
                "amount": data.get("amount", ""),
                "adjust_flag": ADJUST_FLAG,
                "source": "baostock.query_history_k_data_plus",
                "updated_at": updated_at,
            }
            fixed, action = normalize_price_row(row, prev_close)
            if fixed is None:
                continue
            rows.append(fixed)
            fixed_close = safe_float(fixed.get("close"))
            if fixed_close is not None:
                prev_close = fixed_close
        if not rows:
            return FetchResult(stock_code, "empty", [], error_message="baostock 返回空数据。")
        return FetchResult(stock_code, "success", rows, latest_date=max(row["date"] for row in rows))
    except Exception as exc:  # noqa: BLE001 - 单股失败不能中断全市场更新。
        return FetchResult(stock_code, "failed", [], error_message=repr(exc))


def trim_cache_window(df: pd.DataFrame) -> pd.DataFrame:
    """保留至少最近 220 个交易日或最近 320 个自然日。"""

    if df.empty:
        return df
    work = df.copy()
    dates = sorted(work["date"].dropna().astype(str).unique())
    if not dates:
        return work
    max_dt = datetime.strptime(dates[-1], "%Y-%m-%d").date()
    natural_cutoff = (max_dt - timedelta(days=KEEP_NATURAL_DAYS)).isoformat()
    trade_cutoff = dates[-KEEP_TRADE_DAYS] if len(dates) >= KEEP_TRADE_DAYS else dates[0]
    cutoff = min(natural_cutoff, trade_cutoff)
    return work[work["date"].astype(str) >= cutoff].copy()


def merge_and_write_cache(old_cache: pd.DataFrame, new_rows: list[dict[str, Any]]) -> tuple[bool, str, int]:
    """原子合并新旧缓存；新数据覆盖旧数据。"""

    if not new_rows:
        return False, "本次无新行情行，主缓存未改写。", 0
    clean_rows, price_safety = clean_new_rows_against_cache(old_cache, new_rows)
    if not clean_rows:
        return False, f"新行情全部被价格安全检查拦截：{price_safety}", 0
    new_df = pd.DataFrame(clean_rows, columns=PRICE_FIELDS)
    merged = pd.concat([old_cache, new_df], ignore_index=True)
    merged["stock_code"] = merged["stock_code"].apply(normalize_code)
    merged["date"] = merged["date"].astype(str)
    merged["_order"] = range(len(merged))
    merged = merged.sort_values(["stock_code", "date", "_order"]).drop_duplicates(["stock_code", "date"], keep="last")
    merged = trim_cache_window(merged.drop(columns=["_order"]))
    merged = merged[PRICE_FIELDS].sort_values(["stock_code", "date"])

    tmp_path = PRICE_CACHE_CSV.with_suffix(".csv.tmp")
    backup_path = ""
    if PRICE_CACHE_CSV.exists():
        archive_dir = OUTPUT_DIR / "archive"
        archive_dir.mkdir(parents=True, exist_ok=True)
        backup = archive_dir / f"full_market_recent_price_cache_before_daily_fast_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        shutil.copy2(PRICE_CACHE_CSV, backup)
        backup_path = str(backup)
    merged.to_csv(tmp_path, index=False, encoding="utf-8-sig")
    tmp_path.replace(PRICE_CACHE_CSV)
    return True, backup_path, int(len(new_df))


def write_failed_csv(results: list[FetchResult]) -> None:
    """写出失败股票清单。"""

    fields = ["stock_code", "status", "updated_rows", "latest_date", "error_message", "updated_at"]
    with FAILED_CSV.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for result in results:
            if result.status == "failed":
                writer.writerow(
                    {
                        "stock_code": result.stock_code,
                        "status": result.status,
                        "updated_rows": len(result.rows),
                        "latest_date": result.latest_date,
                        "error_message": result.error_message,
                        "updated_at": now_text(),
                    }
                )


def write_status_report(payload: dict[str, Any]) -> None:
    """写出状态 JSON 和 Markdown 报告。"""

    STATUS_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    before = payload["cache_before"]
    after = payload["cache_after"]
    lines = [
        "# 极速日常行情增量更新报告",
        "",
        f"- 生成时间：{payload['generated_at']}",
        f"- 更新区间：{payload['start_date']} ~ {payload['end_date']}",
        f"- 本次使用数据源：{payload.get('data_source_used') or payload['args'].get('source') or '未知'}",
        f"- 参数 days：{payload['args']['days']}",
        f"- source 参数：{payload['args'].get('source', 'auto')}",
        f"- 是否启用 --no-proxy：{'是' if payload['args'].get('no_proxy') else '否'}",
        f"- 是否启用 --no-fallback：{'是' if payload['args'].get('no_fallback') else '否'}",
        f"- 是否仅补目标日期缺失股票：{'是' if payload['args'].get('only_missing_target_date') else '否'}",
        f"- target-date：{payload['args']['target_date'] or '未指定'}",
        f"- 本次尝试更新股票数：{payload['planned_stock_count']}",
        f"- 成功数：{payload['success_stock_count']}",
        f"- 失败数：{payload['failed_stock_count']}",
        f"- 空数据数：{payload['empty_stock_count']}",
        f"- 本次新增/覆盖行情行数：{payload['new_row_count']}",
        f"- 是否改写主缓存：{'是' if payload['cache_written'] else '否'}",
        f"- 旧缓存备份：`{payload.get('cache_backup') or '未生成'}`",
        f"- Eastmoney direct 请求耗时：{payload.get('eastmoney_elapsed_seconds', 0)} 秒",
        f"- AkShare 拉取耗时：{payload.get('akshare_elapsed_seconds', 0)} 秒",
        f"- baostock 拉取耗时：{payload.get('baostock_elapsed_seconds', 0)} 秒",
        f"- 总耗时：{payload.get('total_elapsed_seconds', 0)} 秒",
        f"- 是否 fallback 到 baostock：{'是' if payload.get('fallback_to_baostock') else '否'}",
        "",
        "## Eastmoney Direct 快照状态",
        "",
        f"- Eastmoney direct 是否成功：{'是' if (payload.get('eastmoney_status') or {}).get('success') else '否'}",
        f"- 请求成功 host：`{(payload.get('eastmoney_status') or {}).get('used_host') or '无'}`",
        f"- 请求耗时：{(payload.get('eastmoney_status') or {}).get('elapsed_seconds', 0)} 秒",
        f"- 返回股票数量：{(payload.get('eastmoney_status') or {}).get('raw_row_count', 0)}",
        f"- 有效股票数量：{(payload.get('eastmoney_status') or {}).get('valid_row_count', 0)}",
        f"- 快照日期来源：{(payload.get('eastmoney_status') or {}).get('date_source') or '无'}",
        f"- 是否写入主缓存：{'是' if (payload.get('eastmoney_status') or {}).get('written_to_cache') else '否'}",
        f"- 失败原因：{(payload.get('eastmoney_status') or {}).get('failure_reason') or '无'}",
        f"- Eastmoney direct 报告：`{EASTMONEY_REPORT_MD}`",
        "",
        "## AkShare 快照状态",
        "",
        f"- AkShare 是否可用并用于缓存：{'是' if payload.get('akshare_used') else '否'}",
        f"- AkShare 快照日期：{(payload.get('akshare_status') or {}).get('snapshot_date') or '未知'}",
        f"- AkShare 快照类型：{(payload.get('akshare_status') or {}).get('snapshot_type') or '未知'}",
        f"- AkShare 失败或未采用原因：{(payload.get('akshare_status') or {}).get('failure_reason') or '无'}",
        f"- 强制 AkShare 模式：{'是' if (payload.get('akshare_status') or {}).get('force_akshare_mode') else '否'}",
        f"- AkShare 报告：`{AKSHARE_REPORT_MD}`",
        "",
        "## baostock 数据源探测",
        "",
        f"- baostock 探测最大日期：{(payload.get('probe') or {}).get('baostock_max_date') or '未知'}",
        f"- 是否因数据源未更新而跳过全市场更新：{'是' if payload.get('skipped_by_probe') else '否'}",
        f"- 跳过或未达目标原因：{payload.get('skip_reason') or payload.get('target_gap_reason') or '无'}",
        "",
        "## 更新前缓存状态",
        "",
        f"- 更新前缓存最大日期：{before['max_date'] or '未知'}",
        f"- 更新前缓存最大日期覆盖股票数：{before['max_date_stock_count']}",
        f"- 更新前最新有效全市场日期：{before['effective_latest_date'] or '未知'}",
        f"- 更新前最新有效日期覆盖股票数：{before['effective_latest_date_stock_count']}",
        "",
        "## 更新后缓存状态",
        "",
        f"- 更新后缓存最大日期：{after['max_date'] or '未知'}",
        f"- 更新后缓存最大日期覆盖股票数：{after['max_date_stock_count']}",
        f"- 更新后最新有效全市场日期：{after['effective_latest_date'] or '未知'}",
        f"- 更新后最新有效日期覆盖股票数：{after['effective_latest_date_stock_count']}",
        f"- 最新有效日期覆盖阈值：{after['effective_threshold']}",
        f"- 是否达到全市场有效覆盖：{'是' if after['is_effective'] else '否'}",
        "",
        "## 最近 10 个日期覆盖股票数",
        "",
        "| date | stock_count |",
        "|---|---:|",
    ]
    for item in after.get("recent_10_date_coverage", []):
        lines.append(f"| {item['date']} | {item['stock_count']} |")
    if payload.get("akshare_used") and not payload.get("fallback_to_baostock"):
        lines.extend(
            [
                "",
                "## 极速模式说明",
                "",
                "- 本次 AkShare / 东方财富全市场快照一次性更新成功。",
                "- 本次未逐只调用 baostock。",
            ]
        )
    elif payload.get("eastmoney_used") and not payload.get("fallback_to_baostock"):
        lines.extend(
            [
                "",
                "## Eastmoney Direct 极速模式说明",
                "",
                f"- 本次 Eastmoney direct 快照更新成功，有效股票数：{(payload.get('eastmoney_status') or {}).get('valid_row_count', 0)}。",
                f"- 是否达到全市场覆盖阈值：{'是' if (payload.get('eastmoney_status') or {}).get('full_market_coverage') else '否'}。",
                "- 本次未逐只调用 baostock。",
            ]
        )
    elif (payload.get("akshare_status") or {}).get("force_akshare_mode"):
        lines.extend(
            [
                "",
                "## 强制 AkShare 模式说明",
                "",
                "- 本次 source=akshare，是强制 AkShare 模式。",
                "- AkShare 失败时不会 fallback 到 baostock。",
                "- 本次未进入逐只股票 baostock 更新。",
            ]
        )
    lines.extend(
        [
            "",
            "## 股票池来源",
            "",
        ]
    )
    for note in payload.get("stock_pool_notes", []):
        lines.append(f"- {note}")
    lines.extend(
        [
            "",
            "## 失败股票",
            "",
        ]
    )
    failed = payload.get("failed_stocks", [])
    if failed:
        for item in failed[:100]:
            lines.append(f"- {item['stock_code']}：{item['error_message']}")
        if len(failed) > 100:
            lines.append(f"- 其余 {len(failed) - 100} 只请查看 `{FAILED_CSV}`。")
    else:
        lines.append("- 无失败股票。")
    lines.extend(
        [
            "",
            "## 边界声明",
            "",
            "- 这是独立缓存更新，不代表 Sequoia-X 数据库完整更新。",
            "- 本脚本不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。",
            "- 本脚本只做研究数据维护，不构成投资建议，不做自动交易，不做实盘下单，不调用真实账户。",
            "- 如果数据源当天未更新，本脚本不会伪造最新日期。",
            "- 如果某日只有部分股票更新，该日期不会被判定为全市场最新有效日期。",
            "- AkShare 用于日常最新快照快速更新；baostock 用于历史补齐和 AkShare 失败兜底。",
            "- Eastmoney direct 是日常极速更新第一优先级；AkShare 是第二快速源。",
            "- `scripts/update_full_market_baostock.py` 仍用于全量历史重建。",
        ]
    )
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")


def run_baostock_incremental(
    args: argparse.Namespace,
    stock_codes: list[str],
    before_stats: dict[str, Any],
    start_date: str,
    end_date: str,
    progress: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """执行原 baostock 逐只股票增量更新逻辑，作为 AkShare 失败兜底。"""

    start_ts = time.perf_counter()
    output: dict[str, Any] = {
        "success": True,
        "probe": {"baostock_max_date": "", "results": [], "error": ""},
        "results": [],
        "new_rows": [],
        "skipped_by_probe": False,
        "skip_reason": "",
        "error": "",
        "elapsed_seconds": 0.0,
    }
    try:
        import baostock as bs
    except Exception as exc:  # noqa: BLE001
        output["success"] = False
        output["error"] = f"无法导入 baostock：{exc}"
        output["elapsed_seconds"] = round(time.perf_counter() - start_ts, 3)
        return output

    login = bs.login()
    if getattr(login, "error_code", "1") != "0":
        output["success"] = False
        output["error"] = f"baostock 登录失败：{getattr(login, 'error_msg', '')}"
        output["elapsed_seconds"] = round(time.perf_counter() - start_ts, 3)
        return output

    results: list[FetchResult] = []
    new_rows: list[dict[str, Any]] = []
    try:
        probe = probe_baostock_latest(bs)
        output["probe"] = probe
        probe_max = probe.get("baostock_max_date") or ""
        local_effective = before_stats.get("effective_latest_date") or ""
        if not args.target_date and probe_max and local_effective and probe_max <= local_effective:
            output["skipped_by_probe"] = True
            output["skip_reason"] = f"baostock 探测最大日期 {probe_max} 未超过本地最新有效日期 {local_effective}，跳过全市场更新。"
            return output
        planned = build_plan(stock_codes, args)
        for idx, code in enumerate(planned, start=1):
            result = fetch_one_stock(bs, code, start_date, end_date)
            if args.only_missing_target_date and args.target_date:
                # 收盘后自动流水线只补目标日期，避免把查询窗口里的其他日期误计入本轮结果。
                target_rows = [row for row in result.rows if row.get("date") == args.target_date]
                if target_rows:
                    result.rows = target_rows
                    result.status = "success"
                    result.latest_date = args.target_date
                    result.error_message = ""
                elif result.status == "success":
                    result.rows = []
                    result.status = "empty"
                    result.latest_date = ""
                    result.error_message = f"baostock 未返回目标日期 {args.target_date} 数据。"
            results.append(result)
            progress[code] = {
                "stock_code": code,
                "status": result.status,
                "updated_rows": str(len(result.rows)),
                "latest_date": result.latest_date,
                "error_message": result.error_message,
                "updated_at": now_text(),
            }
            write_progress(progress)
            if result.rows:
                new_rows.extend(result.rows)
            print(f"[{idx}/{len(planned)}] {code} {result.status} rows={len(result.rows)} latest={result.latest_date}")
            time.sleep(max(args.sleep, 0))
    finally:
        bs.logout()
        output["elapsed_seconds"] = round(time.perf_counter() - start_ts, 3)
    output["results"] = results
    output["new_rows"] = new_rows
    return output


def run_pipeline() -> int:
    """主入口：探测、增量拉取、合并缓存、写报告。"""

    args = parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"当前 source 模式：{args.source}")
    print(f"是否启用 --no-proxy：{'是' if args.no_proxy else '否'}")
    print(f"是否启用 --no-fallback：{'是' if args.no_fallback else '否'}")
    print(f"是否仅补目标日期缺失股票：{'是' if args.only_missing_target_date else '否'}")
    old_cache = read_price_cache()
    stock_codes, stock_notes = load_stock_pool(old_cache)
    full_stock_pool_count = len(stock_codes)
    if args.only_missing_target_date and not args.target_date:
        before_stats = coverage_stats(old_cache, full_stock_pool_count)
        payload = {
            "generated_at": now_text(),
            "args": vars(args),
            "success": False,
            "probe": {},
            "start_date": "",
            "end_date": "",
            "stock_pool_count": full_stock_pool_count,
            "stock_pool_notes": stock_notes,
            "cache_before": before_stats,
            "cache_after": before_stats,
            "planned_stock_count": 0,
            "success_stock_count": 0,
            "failed_stock_count": 0,
            "empty_stock_count": 0,
            "new_row_count": 0,
            "cache_written": False,
            "cache_backup": "",
            "failed_stocks": [],
            "skip_reason": "--only-missing-target-date 必须配合 --target-date 使用。",
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
            },
        }
        write_status_report(payload)
        return 0
    if args.only_missing_target_date:
        stock_codes, note = filter_missing_target_date_codes(stock_codes, old_cache, args.target_date)
        stock_notes.append(note)
    before_stats = coverage_stats(old_cache, full_stock_pool_count)
    start_date, end_date = calc_date_range(args)
    progress = read_progress() if args.resume else {}

    payload_base = {
        "generated_at": now_text(),
        "args": vars(args),
        "start_date": start_date,
        "end_date": end_date,
        "stock_pool_count": full_stock_pool_count,
        "stock_pool_notes": stock_notes,
        "cache_before": before_stats,
        "project_boundary": {
            "modify_sequoia_core": False,
            "write_sequoia_db": False,
            "auto_trading": False,
            "live_order": False,
            "broker_account": False,
        },
    }

    if not stock_codes:
        payload = {
            **payload_base,
            "success": False,
            "probe": {},
            "planned_stock_count": 0,
            "success_stock_count": 0,
            "failed_stock_count": 0,
            "empty_stock_count": 0,
            "new_row_count": 0,
            "cache_written": False,
            "cache_backup": "",
            "cache_after": before_stats,
            "failed_stocks": [],
            "skip_reason": "无法从旧缓存或股票基础缓存识别股票池。",
        }
        write_status_report(payload)
        return 0

    total_start_ts = time.perf_counter()
    results: list[FetchResult] = []
    new_rows: list[dict[str, Any]] = []
    cache_written = False
    cache_backup = ""
    skipped_by_probe = False
    skip_reason = ""
    probe: dict[str, Any] = {"baostock_max_date": "", "results": [], "error": ""}
    eastmoney_status: dict[str, Any] = {"success": False, "elapsed_seconds": 0.0, "failure_reason": "未尝试 Eastmoney direct。"}
    akshare_status: dict[str, Any] = {"elapsed_seconds": 0.0, "failure_reason": "未尝试 AkShare。"}
    eastmoney_elapsed = 0.0
    akshare_elapsed = 0.0
    baostock_elapsed = 0.0
    eastmoney_used = False
    akshare_used = False
    fallback_to_baostock = False
    fallback_allowed = args.source in {"auto", "eastmoney"} and not args.no_fallback
    data_source_used = "baostock" if args.source == "baostock" else args.source

    if args.source in {"auto", "eastmoney"}:
        eastmoney_status, eastmoney_rows, eastmoney_elapsed = fetch_eastmoney_direct_snapshot(args, before_stats, full_stock_pool_count)
        if eastmoney_status.get("success") and eastmoney_rows:
            new_rows = eastmoney_rows
            eastmoney_used = True
            data_source_used = "eastmoney"
            print(f"Eastmoney direct 成功：已一次性获取 {len(new_rows)} 行，日期 {eastmoney_status.get('snapshot_date')}。")
        else:
            print(f"Eastmoney direct 失败/未采用：{eastmoney_status.get('failure_reason')}")
            if args.source == "eastmoney" and args.no_fallback:
                print("source=eastmoney 且 --no-fallback：不进入 baostock fallback。")
                data_source_used = "eastmoney_failed_no_fallback"
            elif args.source == "eastmoney" and fallback_allowed:
                fallback_to_baostock = True
                data_source_used = "fallback"
                eastmoney_status["fallback"] = True
                eastmoney_status["fallback_to"] = "baostock"
                print("source=eastmoney：进入 baostock fallback。")

    if not eastmoney_used and not fallback_to_baostock and args.source in {"auto", "akshare"}:
        akshare_status, akshare_rows, akshare_elapsed = try_akshare_snapshot(args, before_stats, full_stock_pool_count)
        if akshare_status.get("usable_for_daily_cache") and akshare_rows:
            new_rows = akshare_rows
            akshare_used = True
            data_source_used = "akshare"
            probe = akshare_status.get("baostock_probe_for_date") or probe
            print(f"AkShare 成功：已一次性获取 {len(new_rows)} 行，日期 {akshare_status.get('snapshot_date')}。")
        else:
            print(f"AkShare 失败/未采用：{akshare_status.get('failure_reason')}")
            if args.source == "akshare":
                print("强制 AkShare 模式，不 fallback baostock。")
                data_source_used = "akshare_failed"
            elif args.no_fallback:
                print("--no-fallback 已启用，不进入 baostock fallback。")
                data_source_used = "akshare_failed_no_fallback"
            elif fallback_allowed:
                fallback_to_baostock = True
                data_source_used = "fallback"
                akshare_status["fallback_to_baostock"] = True
                if args.source == "auto":
                    eastmoney_status["fallback"] = True
                    eastmoney_status["fallback_to"] = "akshare_then_baostock"
                print("进入 baostock fallback。")
    if args.source == "baostock" or fallback_to_baostock:
        if args.source == "baostock":
            print("source=baostock：只使用 baostock。")
        baostock_result = run_baostock_incremental(args, stock_codes, before_stats, start_date, end_date, progress)
        baostock_elapsed = float(baostock_result.get("elapsed_seconds", 0.0))
        probe = baostock_result.get("probe") or probe
        skipped_by_probe = bool(baostock_result.get("skipped_by_probe"))
        skip_reason = str(baostock_result.get("skip_reason") or baostock_result.get("error") or "")
        results = list(baostock_result.get("results") or [])
        new_rows = list(baostock_result.get("new_rows") or [])
        if baostock_result.get("error"):
            failed_result = FetchResult("baostock", "failed", [], error_message=str(baostock_result["error"]))
            results.append(failed_result)
        if not fallback_to_baostock:
            data_source_used = "baostock"

    akshare_status["fallback_to_baostock"] = fallback_to_baostock
    if eastmoney_used:
        eastmoney_status["written_to_cache"] = False
    write_akshare_report(akshare_status)

    if new_rows:
        cache_written, cache_backup, new_row_count = merge_and_write_cache(old_cache, new_rows)
        if eastmoney_used:
            eastmoney_status["written_to_cache"] = True
    else:
        new_row_count = 0
    write_eastmoney_report(eastmoney_status)
    after_cache = read_price_cache()
    after_stats = coverage_stats(after_cache, full_stock_pool_count)
    write_failed_csv(results)

    target_gap_reason = ""
    target = args.target_date or akshare_status.get("snapshot_date") or probe.get("baostock_max_date") or ""
    if target and after_stats.get("effective_latest_date") and after_stats["effective_latest_date"] < target:
        target_gap_reason = (
            f"缓存最新有效日期 {after_stats['effective_latest_date']} 尚未达到目标/探测日期 {target}；"
            "可能是数据源尚未全市场更新，或本次只有部分股票返回数据。"
        )

    failed = [item for item in results if item.status == "failed"]
    empty = [item for item in results if item.status == "empty"]
    success = [item for item in results if item.status == "success"]
    payload = {
        **payload_base,
        "success": True,
        "probe": probe,
        "planned_stock_count": len(results),
        "success_stock_count": len(success),
        "failed_stock_count": len(failed),
        "empty_stock_count": len(empty),
        "new_row_count": new_row_count,
        "cache_written": cache_written,
        "cache_backup": cache_backup,
        "cache_after": after_stats,
        "data_source_used": data_source_used,
        "eastmoney_used": eastmoney_used,
        "eastmoney_status": eastmoney_status,
        "akshare_used": akshare_used,
        "akshare_status": akshare_status,
        "fallback_to_baostock": fallback_to_baostock,
        "eastmoney_elapsed_seconds": round(eastmoney_elapsed, 3),
        "akshare_elapsed_seconds": round(akshare_elapsed, 3),
        "baostock_elapsed_seconds": round(baostock_elapsed, 3),
        "total_elapsed_seconds": round(time.perf_counter() - total_start_ts, 3),
        "skipped_by_probe": skipped_by_probe,
        "skip_reason": skip_reason,
        "target_gap_reason": target_gap_reason,
        "failed_stocks": [{"stock_code": item.stock_code, "error_message": item.error_message} for item in failed],
        "outputs": {
            "status_json": str(STATUS_JSON),
            "report_md": str(REPORT_MD),
            "failed_csv": str(FAILED_CSV),
            "probe_json": str(PROBE_JSON),
            "probe_md": str(PROBE_MD),
        },
    }
    write_status_report(payload)
    print(f"极速日常更新报告已生成：{REPORT_MD}")
    print(f"极速日常更新状态已生成：{STATUS_JSON}")
    if probe.get("baostock_max_date") or probe.get("results"):
        print(f"baostock 探测报告已生成：{PROBE_MD}")
    else:
        print("本次未执行 baostock 探测或 fallback。")
    return 0


def main() -> int:
    """顶层兜底入口，确保异常也写入 Markdown/JSON 报告。"""

    try:
        return run_pipeline()
    except Exception as exc:  # noqa: BLE001 - 顶层兜底，避免用户只看到 traceback。
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        reason = f"{type(exc).__name__}: {exc}"
        payload = {
            "generated_at": now_text(),
            "success": False,
            "reason": reason,
            "cache_written": False,
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
            },
        }
        STATUS_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        REPORT_MD.write_text(
            "\n".join(
                [
                    "# 极速日常行情增量更新报告",
                    "",
                    "本次极速日常更新未成功完成。",
                    "",
                    f"- 失败原因：{reason}",
                    "- 主缓存不会因为本次失败被清空。",
                    "- 这是独立缓存更新，不代表 Sequoia-X 数据库完整更新。",
                    "- 不构成投资建议，不做自动交易，不做实盘下单。",
                ]
            ),
            encoding="utf-8",
        )
        print(f"极速日常更新失败，已写入报告：{REPORT_MD}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
