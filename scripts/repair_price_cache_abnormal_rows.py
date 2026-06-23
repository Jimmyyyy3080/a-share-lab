#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修复全市场行情缓存中的异常价格行。

本脚本只处理 outputs/full_market_recent_price_cache.csv 中命中的异常行：
- OHLC 结构异常；
- 明显价格单位异常；
- 极端相邻交易日收益，默认 ±1000%。

处理方式：
- 如果 OHLC 同时除以 100 后能恢复与前收的连续性，则修复该行；
- 如果无法安全修复，则只删除该异常行；
- 运行前自动备份旧缓存，不清空、不重建整个缓存；
- 不修改 Sequoia-X 核心代码，不写 Sequoia-X SQLite 数据库，不做自动交易，不做实盘下单。
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
ARCHIVE_DIR = OUTPUT_DIR / "archive"
PRICE_CACHE_CSV = OUTPUT_DIR / "full_market_recent_price_cache.csv"
AUDIT_CSV = OUTPUT_DIR / "price_cache_repair_audit.csv"
REPORT_MD = OUTPUT_DIR / "price_cache_repair_report.md"
STATUS_JSON = OUTPUT_DIR / "price_cache_repair_status.json"

PRICE_COLUMNS = ["open", "high", "low", "close"]
DEFAULT_MAX_CLOSE = 500.0
DEFAULT_MAX_DAILY_RETURN = 0.30
DEFAULT_EXTREME_DAILY_RETURN = 10.0


def now_text() -> str:
    """返回当前时间字符串。"""

    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""

    parser = argparse.ArgumentParser(description="只修复/删除行情缓存中的异常价格行")
    parser.add_argument("--cache", default=str(PRICE_CACHE_CSV), help="行情缓存路径")
    parser.add_argument("--max-close", type=float, default=DEFAULT_MAX_CLOSE, help="close 异常阈值，默认 500")
    parser.add_argument("--max-daily-return", type=float, default=DEFAULT_MAX_DAILY_RETURN, help="审计用单日收益阈值，默认 0.3")
    parser.add_argument("--extreme-daily-return", type=float, default=DEFAULT_EXTREME_DAILY_RETURN, help="阻断级极端单日收益阈值，默认 10，即 1000%")
    parser.add_argument("--dry-run", action="store_true", help="只生成审计报告，不写回缓存")
    return parser.parse_args()


def safe_float(value: Any) -> float | None:
    """把行情字段转为 float，失败返回 None。"""

    try:
        text = str(value).replace(",", "").strip()
        if text in {"", "-", "--", "None", "nan"}:
            return None
        return float(text)
    except Exception:
        return None


def format_price(value: float) -> str:
    """把修复后的价格写成紧凑小数字符串。"""

    return f"{value:.4f}".rstrip("0").rstrip(".")


def ohlc_is_valid(values: dict[str, float]) -> bool:
    """检查 OHLC 结构是否合理。"""

    return (
        all(values.get(col, 0) > 0 for col in PRICE_COLUMNS)
        and values["high"] >= values["low"]
        and values["low"] <= values["open"] <= values["high"]
        and values["low"] <= values["close"] <= values["high"]
    )


def load_cache(path: Path) -> pd.DataFrame:
    """读取行情缓存，并保留原字段。"""

    if not path.exists():
        raise FileNotFoundError(f"未找到行情缓存：{path}")
    df = pd.read_csv(path, dtype={"stock_code": str}).fillna("")
    df["stock_code"] = df["stock_code"].astype(str).str.extract(r"(\d+)", expand=False).fillna("").str.zfill(6)
    df["date"] = df["date"].astype(str)
    for col in PRICE_COLUMNS + ["volume", "amount"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.sort_values(["stock_code", "date"]).reset_index(drop=True)


def backup_cache(path: Path) -> str:
    """备份旧缓存，返回备份路径。"""

    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    backup = ARCHIVE_DIR / f"full_market_recent_price_cache_before_price_repair_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    shutil.copy2(path, backup)
    return str(backup)


def try_repair_div100(row: pd.Series, prev_close: float | None, max_daily_return: float) -> tuple[dict[str, str] | None, str]:
    """尝试把 OHLC 除以 100 修复；只有连续性合理时才返回修复行。"""

    values: dict[str, float] = {}
    for col in PRICE_COLUMNS:
        value = safe_float(row.get(col))
        if value is None:
            return None, f"{col}缺失"
        values[col] = value / 100
    if not ohlc_is_valid(values):
        return None, "除以100后OHLC仍异常"
    if prev_close and prev_close > 0:
        repaired_return = values["close"] / prev_close - 1
        if abs(repaired_return) > max_daily_return:
            return None, f"除以100后收益仍异常 {repaired_return:.2%}"
    repaired = row.to_dict()
    for col in PRICE_COLUMNS:
        repaired[col] = format_price(values[col])
    repaired["source"] = f"{repaired.get('source', '')};price_cache_repaired_div100".strip(";")
    return repaired, "repair_div100"


def repair_cache(
    df: pd.DataFrame,
    max_close: float,
    max_daily_return: float,
    extreme_daily_return: float,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """逐股票修复或删除异常行，返回新缓存、审计明细和统计。"""

    kept_rows: list[dict[str, Any]] = []
    audit_rows: list[dict[str, Any]] = []
    stats = {
        "input_rows": int(len(df)),
        "kept_rows": 0,
        "repaired_rows": 0,
        "deleted_rows": 0,
        "close_gt_max_count": 0,
        "abnormal_return_count": 0,
    }

    for code, group in df.groupby("stock_code", sort=True):
        prev_close: float | None = None
        for _, row in group.sort_values("date").iterrows():
            close = safe_float(row.get("close"))
            raw_return = None
            flags: list[str] = []
            if close is None or close <= 0:
                flags.append("close<=0")
            if close is not None and close > max_close:
                flags.append(f"close>{max_close:g}")
                stats["close_gt_max_count"] += 1
            if close is not None and prev_close and prev_close > 0:
                raw_return = close / prev_close - 1
                if abs(raw_return) > max_daily_return:
                    flags.append(f"review_jump>{max_daily_return:.0%}")
                    stats["abnormal_return_count"] += 1
                if abs(raw_return) > extreme_daily_return:
                    flags.append(f"extreme_jump>{extreme_daily_return:.0%}")

            values = {col: safe_float(row.get(col)) for col in PRICE_COLUMNS}
            structural_error = not all(value is not None for value in values.values())
            if not structural_error:
                structural_error = not ohlc_is_valid({col: float(value) for col, value in values.items() if value is not None})
            if structural_error:
                flags.append("ohlc_structure_error")

            action = "keep"
            output_row: dict[str, Any] | None = row.to_dict()
            reason = ""
            should_modify = bool(
                structural_error
                or any(flag.startswith("extreme_jump>") for flag in flags)
                or (
                    "eastmoney" in str(row.get("source", "")).lower()
                    and any(flag.startswith("close>") for flag in flags)
                    and any(flag.startswith("extreme_jump>") for flag in flags)
                )
            )
            if flags and should_modify:
                repaired, repair_reason = try_repair_div100(row, prev_close, max_daily_return)
                if repaired is not None:
                    output_row = repaired
                    action = "repair_div100"
                    stats["repaired_rows"] += 1
                    reason = repair_reason
                else:
                    output_row = None
                    action = "delete_row"
                    stats["deleted_rows"] += 1
                    reason = repair_reason
            elif flags:
                # 真实高价股也可能 close > 500；未复权价格也会在除权/复牌时出现大跳变。
                # 没有结构异常或极端跳变时只审计，不自动改写。
                action = "keep_review"
                reason = "仅审计项，保留并供人工复核"

            audit_rows.append(
                {
                    "stock_code": code,
                    "date": row.get("date", ""),
                    "prev_close": prev_close if prev_close is not None else "",
                    "raw_open": row.get("open", ""),
                    "raw_high": row.get("high", ""),
                    "raw_low": row.get("low", ""),
                    "raw_close": row.get("close", ""),
                    "raw_return": raw_return if raw_return is not None else "",
                    "flags": "、".join(flags) if flags else "ok",
                    "action": action,
                    "reason": reason,
                    "source": row.get("source", ""),
                }
            )
            if output_row is None:
                continue
            kept_rows.append(output_row)
            fixed_close = safe_float(output_row.get("close"))
            if fixed_close is not None and fixed_close > 0:
                prev_close = fixed_close

    repaired_df = pd.DataFrame(kept_rows, columns=df.columns).sort_values(["stock_code", "date"])
    audit_df = pd.DataFrame(audit_rows)
    stats["kept_rows"] = int(len(repaired_df))
    return repaired_df, audit_df, stats


def write_reports(status: dict[str, Any], audit_df: pd.DataFrame) -> None:
    """写出审计 CSV、JSON 和 Markdown 报告。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    audit_df.to_csv(AUDIT_CSV, index=False, encoding="utf-8-sig")
    STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")

    abnormal = audit_df[audit_df["action"].isin(["repair_div100", "delete_row"])] if not audit_df.empty else pd.DataFrame()
    lines = [
        "# 行情缓存异常价格修复报告",
        "",
        f"- 运行时间：{status.get('generated_at')}",
        f"- dry_run：{'是' if status.get('dry_run') else '否'}",
        f"- 缓存文件：`{status.get('cache_path')}`",
        f"- 备份文件：`{status.get('backup_path') or 'dry-run 未备份/未写回'}`",
        f"- 输入行数：{status.get('input_rows')}",
        f"- 保留行数：{status.get('kept_rows')}",
        f"- 修复行数：{status.get('repaired_rows')}",
        f"- 删除异常行数：{status.get('deleted_rows')}",
        f"- close 超阈值命中数：{status.get('close_gt_max_count')}",
        f"- 单日收益超阈值命中数：{status.get('abnormal_return_count')}",
        "",
        "## 处理原则",
        "",
        "- 只处理命中的异常价格行，不清空、不重建整个缓存。",
        "- 能用 OHLC 除以 100 且恢复相邻交易日连续性的行会被修复。",
        "- 无法安全修复的异常行只删除该行。",
        "- 本脚本不修改 Sequoia-X 核心代码，不写数据库，不做自动交易，不做实盘下单。",
        "",
        "## 异常样例",
        "",
    ]
    if abnormal.empty:
        lines.append("- 未发现需要修复或删除的异常行。")
    else:
        for _, item in abnormal.head(100).iterrows():
            lines.append(
                f"- {item['stock_code']} {item['date']}：prev={item['prev_close']} "
                f"raw_close={item['raw_close']} raw_return={item['raw_return']} action={item['action']} reason={item['reason']}"
            )
        if len(abnormal) > 100:
            lines.append(f"- 其余 {len(abnormal) - 100} 条请查看 `{AUDIT_CSV}`。")
    lines.extend(["", "## 免责声明", "", "本报告仅用于本地研究数据质量检查，不构成投资建议。"])
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    """命令行入口。"""

    args = parse_args()
    cache_path = Path(args.cache)
    df = load_cache(cache_path)
    repaired_df, audit_df, stats = repair_cache(df, args.max_close, args.max_daily_return, args.extreme_daily_return)
    backup_path = ""
    if not args.dry_run and (stats["repaired_rows"] or stats["deleted_rows"]):
        backup_path = backup_cache(cache_path)
        tmp_path = cache_path.with_suffix(".csv.tmp")
        repaired_df.to_csv(tmp_path, index=False, encoding="utf-8-sig")
        tmp_path.replace(cache_path)

    status = {
        "generated_at": now_text(),
        "cache_path": str(cache_path),
        "dry_run": bool(args.dry_run),
        "backup_path": backup_path,
        "max_close": args.max_close,
        "max_daily_return": args.max_daily_return,
        "extreme_daily_return": args.extreme_daily_return,
        **stats,
        "outputs": {
            "audit_csv": str(AUDIT_CSV),
            "report_md": str(REPORT_MD),
            "status_json": str(STATUS_JSON),
        },
        "project_boundary": {
            "modify_sequoia_core": False,
            "write_sequoia_db": False,
            "auto_trading": False,
            "live_order": False,
            "delete_full_cache": False,
        },
    }
    write_reports(status, audit_df)
    print(f"修复审计报告：{REPORT_MD}")
    print(f"修复审计明细：{AUDIT_CSV}")
    if args.dry_run:
        print("dry-run 模式：未写回主缓存。")
    elif backup_path:
        print(f"已备份旧缓存：{backup_path}")
        print(f"已写回修复后的缓存：{cache_path}")
    else:
        print("未发现需要写回的异常行。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
