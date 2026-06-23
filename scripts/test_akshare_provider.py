#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""独立测试 AkShare A股全市场行情数据源。

本脚本只测试 AkShare，不修改现有 baostock 逻辑。
默认只写测试报告和快照 CSV，不写入 full_market_recent_price_cache.csv。
只有显式传入 --write-cache 才会把通过价格校验的快照合并进旧缓存。

边界声明：不修改 Sequoia-X 核心代码，不写 Sequoia-X SQLite 数据库，
不做自动交易，不做实盘下单，不覆盖历史缓存。
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import shutil
import socket
import time
import traceback
from datetime import date, datetime, time as dt_time
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
ARCHIVE_DIR = OUTPUT_DIR / "archive"
PRICE_CACHE_CSV = OUTPUT_DIR / "full_market_recent_price_cache.csv"
REPORT_MD = OUTPUT_DIR / "akshare_provider_test_report.md"
STATUS_JSON = OUTPUT_DIR / "akshare_provider_test_status.json"
SNAPSHOT_CSV = OUTPUT_DIR / "akshare_provider_snapshot.csv"

PRICE_FIELDS = ["stock_code", "date", "open", "high", "low", "close", "volume", "amount", "adjust_flag", "source", "updated_at"]
SNAPSHOT_FIELDS = PRICE_FIELDS + ["stock_name", "pct_chg", "date_source", "price_check_action"]
PRICE_COLUMNS = ["open", "high", "low", "close"]
PROXY_ENV_VARS = ["HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"]
MAX_SUSPICIOUS_CLOSE = 500.0
MAX_ALLOWED_DAILY_RETURN = 0.30


def now_text() -> str:
    """返回当前时间字符串。"""

    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""

    parser = argparse.ArgumentParser(description="独立测试 AkShare A股全市场行情源")
    parser.add_argument("--write-cache", action="store_true", help="通过校验后合并写入 full_market_recent_price_cache.csv；默认不写")
    parser.add_argument("--target-date", default="", help="指定快照写入日期 YYYY-MM-DD；建议 --write-cache 时显式传入")
    parser.add_argument("--timeout", type=int, default=60, help="每次 AkShare 请求超时秒数，默认 60")
    parser.add_argument("--proxy", default="", help="启用代理测试时使用的代理地址，如 http://127.0.0.1:7897；不传则自动探测")
    return parser.parse_args()


def normalize_code(value: Any) -> str:
    """归一化股票代码为 6 位数字。"""

    text = str(value).strip()
    if "." in text:
        text = text.split(".")[-1]
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits.zfill(6) if digits else ""


def current_proxy_env() -> dict[str, str]:
    """读取当前代理环境变量。"""

    return {name: os.environ.get(name, "") for name in PROXY_ENV_VARS if os.environ.get(name)}


def clear_proxy_env() -> None:
    """清除代理环境变量。"""

    for name in PROXY_ENV_VARS:
        os.environ.pop(name, None)


def set_proxy_env(proxy: str) -> None:
    """设置代理环境变量。"""

    for name in PROXY_ENV_VARS:
        os.environ.pop(name, None)
    os.environ["HTTP_PROXY"] = proxy
    os.environ["HTTPS_PROXY"] = proxy
    os.environ["http_proxy"] = proxy
    os.environ["https_proxy"] = proxy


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
        return


def port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    """检测本地代理端口是否可连接。"""

    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def choose_proxy(explicit_proxy: str = "") -> dict[str, Any]:
    """选择启用代理测试使用的代理。"""

    if explicit_proxy:
        return {"proxy": explicit_proxy, "source": "arg", "connectable": None}
    env = current_proxy_env()
    for value in env.values():
        if value:
            return {"proxy": value, "source": "env", "connectable": None}
    for port in [7897, 7890]:
        if port_open("127.0.0.1", port):
            return {"proxy": f"http://127.0.0.1:{port}", "source": f"port_{port}", "connectable": True}
    return {"proxy": "http://127.0.0.1:7897", "source": "default_7897_not_connectable", "connectable": False}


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
    """格式化价格。"""

    return f"{value:.4f}".rstrip("0").rstrip(".")


def ohlc_is_valid(values: dict[str, float]) -> bool:
    """检查 OHLC 结构。"""

    return (
        all(values.get(col, 0) > 0 for col in PRICE_COLUMNS)
        and values["high"] >= values["low"]
        and values["low"] <= values["open"] <= values["high"]
        and values["low"] <= values["close"] <= values["high"]
    )


def normalize_price_row(row: dict[str, Any], prev_close: float | None) -> tuple[dict[str, Any] | None, str]:
    """校验 AkShare 快照价格，必要时按 /100 修复明显单位异常。"""

    values: dict[str, float] = {}
    for col in PRICE_COLUMNS:
        value = safe_float(row.get(col))
        if value is None:
            return None, f"{col}缺失"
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


def akshare_worker(queue: mp.Queue, mode: str, proxy: str) -> None:
    """子进程请求 AkShare，避免网络卡死主流程。"""

    started = time.perf_counter()
    proxy_before = current_proxy_env()
    try:
        if mode == "no_proxy":
            clear_proxy_env()
            disable_requests_trust_env()
        else:
            set_proxy_env(proxy)
        proxy_after = current_proxy_env()
        import akshare as ak  # type: ignore

        version = getattr(ak, "__version__", "unknown")
        df = ak.stock_zh_a_spot_em()
        queue.put(
            {
                "ok": True,
                "mode": mode,
                "akshare_importable": True,
                "akshare_version": version,
                "function_used": "stock_zh_a_spot_em",
                "raw_row_count": int(len(df)),
                "columns": list(df.columns),
                "df": df,
                "error": "",
                "traceback": "",
                "proxy_env_before": proxy_before,
                "proxy_env_after": proxy_after,
                "elapsed_seconds": round(time.perf_counter() - started, 3),
            }
        )
    except Exception as exc:  # noqa: BLE001
        queue.put(
            {
                "ok": False,
                "mode": mode,
                "akshare_importable": "ak" in locals(),
                "akshare_version": locals().get("version", ""),
                "function_used": "stock_zh_a_spot_em",
                "raw_row_count": 0,
                "columns": [],
                "df": None,
                "error": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc(limit=6),
                "proxy_env_before": proxy_before,
                "proxy_env_after": locals().get("proxy_after", current_proxy_env()),
                "elapsed_seconds": round(time.perf_counter() - started, 3),
            }
        )


def run_akshare_attempt(mode: str, timeout: int, proxy: str) -> tuple[dict[str, Any], pd.DataFrame]:
    """运行一次 AkShare 测试。"""

    queue: mp.Queue = mp.Queue()
    proc = mp.Process(target=akshare_worker, args=(queue, mode, proxy))
    proc.start()
    proc.join(max(timeout, 1))
    if proc.is_alive():
        proc.terminate()
        proc.join(5)
        return {
            "ok": False,
            "mode": mode,
            "error": f"AkShare 请求超过 {timeout} 秒未返回，已终止。",
            "elapsed_seconds": timeout,
            "proxy_env_before": current_proxy_env(),
            "proxy_env_after": {},
            "columns": [],
            "raw_row_count": 0,
        }, pd.DataFrame()
    if queue.empty():
        return {
            "ok": False,
            "mode": mode,
            "error": "AkShare 子进程未返回结果。",
            "elapsed_seconds": 0,
            "proxy_env_before": current_proxy_env(),
            "proxy_env_after": {},
            "columns": [],
            "raw_row_count": 0,
        }, pd.DataFrame()
    result = queue.get()
    df = result.pop("df", None)
    return result, df if isinstance(df, pd.DataFrame) else pd.DataFrame()


def find_column(columns: list[str], candidates: list[str]) -> str:
    """自动识别 AkShare 中文字段。"""

    normalized = {str(col).strip().lower(): col for col in columns}
    for candidate in candidates:
        key = candidate.lower()
        if key in normalized:
            return str(normalized[key])
    for col in columns:
        text = str(col).strip().lower()
        for candidate in candidates:
            if candidate.lower() in text:
                return str(col)
    return ""


def decide_snapshot_date(target_date: str, write_cache: bool) -> dict[str, Any]:
    """决定快照日期来源。"""

    if target_date:
        return {
            "date": datetime.strptime(target_date, "%Y-%m-%d").date().isoformat(),
            "date_source": "target-date",
            "can_write_cache": True,
            "note": "按用户指定 target-date 标记 AkShare 快照日期。",
        }
    now = datetime.now()
    after_close = now.weekday() < 5 and now.time() >= dt_time(15, 30)
    if after_close:
        return {
            "date": now.date().isoformat(),
            "date_source": "current_after_close",
            "can_write_cache": True,
            "note": "AkShare spot 未提供明确交易日期；当前为工作日 15:30 后，按收盘候选快照处理。",
        }
    return {
        "date": now.date().isoformat(),
        "date_source": "current_runtime_snapshot",
        "can_write_cache": not write_cache,
        "note": "AkShare spot 未提供明确交易日期；未指定 target-date 且非收盘后，默认只生成快照，不写主缓存。",
    }


def read_price_cache() -> pd.DataFrame:
    """读取旧缓存。"""

    if not PRICE_CACHE_CSV.exists():
        return pd.DataFrame(columns=PRICE_FIELDS)
    df = pd.read_csv(PRICE_CACHE_CSV, dtype={"stock_code": str}).fillna("")
    for col in PRICE_FIELDS:
        if col not in df.columns:
            df[col] = ""
    df["stock_code"] = df["stock_code"].map(normalize_code)
    df["date"] = df["date"].astype(str)
    return df[PRICE_FIELDS].copy()


def latest_prev_close_map(cache: pd.DataFrame, snapshot_date: str) -> dict[str, float]:
    """读取快照日期之前的最近收盘价。"""

    if cache.empty:
        return {}
    work = cache[cache["date"].astype(str) < snapshot_date].copy()
    work["close"] = pd.to_numeric(work["close"], errors="coerce")
    work = work.dropna(subset=["stock_code", "date", "close"]).sort_values(["stock_code", "date"])
    latest = work.groupby("stock_code").tail(1)
    return {str(row["stock_code"]): float(row["close"]) for _, row in latest.iterrows() if float(row["close"]) > 0}


def convert_snapshot(df: pd.DataFrame, snapshot_date: str, date_source: str, old_cache: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """把 AkShare 快照转换为统一字段并做价格校验。"""

    if df.empty:
        return pd.DataFrame(columns=SNAPSHOT_FIELDS), {"mapped_rows": 0, "valid_rows": 0, "invalid_rows": 0, "repaired_rows": 0}
    cols = list(df.columns)
    mapping = {
        "stock_code": find_column(cols, ["代码", "股票代码", "code"]),
        "stock_name": find_column(cols, ["名称", "股票简称", "name"]),
        "close": find_column(cols, ["最新价", "收盘", "close"]),
        "open": find_column(cols, ["今开", "开盘", "open"]),
        "high": find_column(cols, ["最高", "high"]),
        "low": find_column(cols, ["最低", "low"]),
        "volume": find_column(cols, ["成交量", "volume", "vol"]),
        "amount": find_column(cols, ["成交额", "amount"]),
        "pct_chg": find_column(cols, ["涨跌幅", "pct_chg", "changepercent"]),
    }
    required = ["stock_code", "close", "open", "high", "low", "amount"]
    missing = [key for key in required if not mapping.get(key)]
    if missing:
        return pd.DataFrame(columns=SNAPSHOT_FIELDS), {
            "mapped_rows": int(len(df)),
            "valid_rows": 0,
            "invalid_rows": int(len(df)),
            "repaired_rows": 0,
            "field_mapping": mapping,
            "missing_required_mapping": missing,
        }

    prev_map = latest_prev_close_map(old_cache, snapshot_date)
    rows: list[dict[str, Any]] = []
    invalid = 0
    repaired = 0
    updated_at = now_text()
    for _, item in df.iterrows():
        code = normalize_code(item.get(mapping["stock_code"], ""))
        if not code:
            invalid += 1
            continue
        row = {
            "stock_code": code,
            "date": snapshot_date,
            "open": item.get(mapping["open"], ""),
            "high": item.get(mapping["high"], ""),
            "low": item.get(mapping["low"], ""),
            "close": item.get(mapping["close"], ""),
            "volume": item.get(mapping["volume"], "") if mapping.get("volume") else "",
            "amount": item.get(mapping["amount"], ""),
            "adjust_flag": "unadjusted",
            "source": "akshare.stock_zh_a_spot_em;provider_test",
            "updated_at": updated_at,
            "stock_name": item.get(mapping["stock_name"], "") if mapping.get("stock_name") else "",
            "pct_chg": item.get(mapping["pct_chg"], "") if mapping.get("pct_chg") else "",
            "date_source": date_source,
        }
        fixed, action = normalize_price_row(row, prev_map.get(code))
        if fixed is None:
            invalid += 1
            continue
        if action.startswith("repaired"):
            repaired += 1
        fixed["price_check_action"] = action
        rows.append(fixed)
    out = pd.DataFrame(rows, columns=SNAPSHOT_FIELDS)
    return out, {
        "mapped_rows": int(len(df)),
        "valid_rows": int(len(out)),
        "invalid_rows": invalid,
        "repaired_rows": repaired,
        "field_mapping": mapping,
        "missing_required_mapping": [],
    }


def merge_write_cache(old_cache: pd.DataFrame, snapshot_df: pd.DataFrame) -> tuple[bool, str, int]:
    """可选合并写入主缓存；新快照覆盖同股票同日期旧行。"""

    if snapshot_df.empty:
        return False, "", 0
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    backup = ARCHIVE_DIR / f"full_market_recent_price_cache_before_akshare_provider_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    if PRICE_CACHE_CSV.exists():
        shutil.copy2(PRICE_CACHE_CSV, backup)
    new_df = snapshot_df[PRICE_FIELDS].copy()
    merged = pd.concat([old_cache, new_df], ignore_index=True, sort=False)
    merged["stock_code"] = merged["stock_code"].map(normalize_code)
    merged["date"] = merged["date"].astype(str)
    merged["_order"] = range(len(merged))
    merged = merged.sort_values(["stock_code", "date", "_order"]).drop_duplicates(["stock_code", "date"], keep="last")
    merged = merged.drop(columns=["_order"]).sort_values(["stock_code", "date"])
    tmp = PRICE_CACHE_CSV.with_suffix(".csv.tmp")
    merged[PRICE_FIELDS].to_csv(tmp, index=False, encoding="utf-8-sig")
    tmp.replace(PRICE_CACHE_CSV)
    return True, str(backup), int(len(new_df))


def write_reports(status: dict[str, Any]) -> None:
    """写出 JSON 和 Markdown 报告。"""

    STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# AkShare 数据源独立测试报告",
        "",
        f"- 生成时间：{status.get('generated_at')}",
        f"- AkShare 是否成功：{'是' if status.get('akshare_success') else '否'}",
        f"- 采用模式：{status.get('selected_mode') or '无'}",
        f"- 快照日期：{status.get('snapshot_date') or '未知'}",
        f"- 日期来源：{status.get('date_source') or '未知'}",
        f"- 原始行数：{status.get('raw_row_count', 0)}",
        f"- 有效快照行数：{status.get('valid_rows', 0)}",
        f"- 无效/过滤行数：{status.get('invalid_rows', 0)}",
        f"- 价格 /100 修复行数：{status.get('repaired_rows', 0)}",
        f"- 是否写入缓存：{'是' if status.get('cache_written') else '否'}",
        f"- 写入行数：{status.get('cache_written_rows', 0)}",
        f"- 缓存备份：`{status.get('cache_backup') or ''}`",
        f"- 日期说明：{status.get('date_note') or ''}",
        "",
        "## 两种网络模式测试结果",
        "",
        "| 模式 | 成功 | 耗时 | 原始行数 | 错误 |",
        "|---|---|---:|---:|---|",
    ]
    for attempt in status.get("attempts", []):
        lines.append(
            f"| {attempt.get('mode')} | {attempt.get('ok')} | {attempt.get('elapsed_seconds', 0)} | "
            f"{attempt.get('raw_row_count', 0)} | {str(attempt.get('error') or '')[:180]} |"
        )
    lines.extend(["", "## 字段映射", "", "| 统一字段 | AkShare 字段 |", "|---|---|"])
    for key, value in (status.get("field_mapping") or {}).items():
        lines.append(f"| {key} | {value} |")
    lines.extend(
        [
            "",
            "## 输出文件",
            "",
            f"- 快照 CSV：`{SNAPSHOT_CSV}`",
            f"- 状态 JSON：`{STATUS_JSON}`",
            f"- 报告 Markdown：`{REPORT_MD}`",
            "",
            "## 边界声明",
            "",
            "- 本脚本只测试 AkShare，不修改现有 baostock 逻辑。",
            "- 默认不写入 full_market_recent_price_cache.csv，只有 --write-cache 才合并写入。",
            "- AkShare 失败时只生成报告，不动缓存。",
            "- 不修改 Sequoia-X 核心代码，不写 Sequoia-X SQLite 数据库。",
            "- 不做自动交易，不做实盘下单，不构成投资建议。",
        ]
    )
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    """主入口。"""

    args = parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    old_cache = read_price_cache()
    proxy_info = choose_proxy(args.proxy)
    attempts: list[dict[str, Any]] = []

    no_proxy_status, no_proxy_df = run_akshare_attempt("no_proxy", args.timeout, "")
    attempts.append(no_proxy_status)
    proxy_status, proxy_df = run_akshare_attempt("with_proxy", args.timeout, str(proxy_info["proxy"]))
    proxy_status["proxy_used"] = proxy_info
    attempts.append(proxy_status)

    selected_mode = ""
    selected_df = pd.DataFrame()
    if no_proxy_status.get("ok") and not no_proxy_df.empty:
        selected_mode = "no_proxy"
        selected_df = no_proxy_df
    elif proxy_status.get("ok") and not proxy_df.empty:
        selected_mode = "with_proxy"
        selected_df = proxy_df

    date_info = decide_snapshot_date(args.target_date, args.write_cache)
    snapshot_df = pd.DataFrame(columns=SNAPSHOT_FIELDS)
    convert_meta: dict[str, Any] = {"valid_rows": 0, "invalid_rows": 0, "repaired_rows": 0, "field_mapping": {}}
    cache_written = False
    cache_backup = ""
    cache_written_rows = 0
    if not selected_df.empty:
        snapshot_df, convert_meta = convert_snapshot(selected_df, date_info["date"], date_info["date_source"], old_cache)
        snapshot_df.to_csv(SNAPSHOT_CSV, index=False, encoding="utf-8-sig")
        if args.write_cache and date_info["can_write_cache"] and not snapshot_df.empty:
            cache_written, cache_backup, cache_written_rows = merge_write_cache(old_cache, snapshot_df)
    else:
        pd.DataFrame(columns=SNAPSHOT_FIELDS).to_csv(SNAPSHOT_CSV, index=False, encoding="utf-8-sig")

    status = {
        "generated_at": now_text(),
        "akshare_success": bool(not selected_df.empty and not snapshot_df.empty),
        "selected_mode": selected_mode,
        "write_cache_requested": bool(args.write_cache),
        "cache_written": cache_written,
        "cache_backup": cache_backup,
        "cache_written_rows": cache_written_rows,
        "snapshot_date": date_info["date"],
        "date_source": date_info["date_source"],
        "date_note": date_info["note"],
        "raw_row_count": int(len(selected_df)),
        "valid_rows": int(convert_meta.get("valid_rows", 0)),
        "invalid_rows": int(convert_meta.get("invalid_rows", 0)),
        "repaired_rows": int(convert_meta.get("repaired_rows", 0)),
        "field_mapping": convert_meta.get("field_mapping") or {},
        "missing_required_mapping": convert_meta.get("missing_required_mapping") or [],
        "attempts": attempts,
        "proxy_info": proxy_info,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "outputs": {
            "report_md": str(REPORT_MD),
            "status_json": str(STATUS_JSON),
            "snapshot_csv": str(SNAPSHOT_CSV),
        },
        "project_boundary": {
            "modify_sequoia_core": False,
            "write_sequoia_db": False,
            "auto_trading": False,
            "live_order": False,
            "modify_baostock_logic": False,
            "overwrite_history_cache": False,
        },
    }
    write_reports(status)
    print(f"AkShare 测试报告已生成：{REPORT_MD}")
    print(f"AkShare 测试状态已生成：{STATUS_JSON}")
    print(f"AkShare 快照 CSV 已生成：{SNAPSHOT_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
