"""全市场行情缓存价格校验脚本。

本脚本只读取 outputs/full_market_recent_price_cache.csv，不修改 Sequoia-X 源码，
不写入 Sequoia-X 数据库，不做自动交易，不做实盘下单。
"""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PRICE_CACHE_CSV = PROJECT_ROOT / "outputs" / "full_market_recent_price_cache.csv"
VALIDATION_CSV = PROJECT_ROOT / "outputs" / "price_cache_validation.csv"
VALIDATION_MD = PROJECT_ROOT / "outputs" / "price_cache_validation.md"
VALIDATION_JSON = PROJECT_ROOT / "outputs" / "price_cache_validation.json"

REQUIRED_COLUMNS = {"stock_code", "date", "open", "high", "low", "close", "volume", "amount", "adjust_flag"}
VALID_ADJUST_FLAGS = {"unadjusted", "none", "no_adjust"}
MAX_SUSPICIOUS_CLOSE = 500
HIGH_PRICE_NOTICE = 200
MAX_SUSPICIOUS_DAILY_RETURN = 0.30
MIN_FULL_COVERAGE_RATIO = 0.85
MAX_ALLOWED_SUSPICIOUS_COUNT = 50
MAX_ALLOWED_SUSPICIOUS_RATIO = 0.01


def now_text() -> str:
    """返回当前时间字符串。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def split_flags(flags: list[str]) -> str:
    """把异常标记列表转成 CSV 友好的字符串。"""
    return "、".join(flags) if flags else "ok"


def load_cache(path: Path = PRICE_CACHE_CSV) -> pd.DataFrame:
    """读取行情缓存并做基础字段转换。"""
    if not path.exists():
        raise FileNotFoundError(f"未找到行情缓存：{path}")
    df = pd.read_csv(path, dtype={"stock_code": str}).fillna("")
    df["stock_code"] = df.get("stock_code", pd.Series(dtype=str)).astype(str).str.zfill(6)
    for col in ["open", "high", "low", "close", "volume", "amount"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def validate_cache(path: Path = PRICE_CACHE_CSV, write_outputs: bool = True) -> dict[str, Any]:
    """校验行情缓存并输出报告；返回机器可读状态。"""
    issues: list[str] = []
    try:
        df = load_cache(path)
    except Exception as exc:  # noqa: BLE001
        payload = {
            "validation_time": now_text(),
            "cache_path": str(path),
            "is_valid": False,
            "fatal_error": str(exc),
            "warning_message": "行情缓存价格校验失败，请先修复价格口径。",
        }
        if write_outputs:
            write_reports(pd.DataFrame(), pd.DataFrame(), payload, issues)
        return payload

    missing_columns = sorted(REQUIRED_COLUMNS - set(df.columns))
    if missing_columns:
        issues.append(f"缺少必要字段：{missing_columns}")

    duplicate_mask = df.duplicated(subset=["stock_code", "date"], keep=False) if {"stock_code", "date"} <= set(df.columns) else pd.Series(False, index=df.index)
    coverage_by_date = df.groupby("date")["stock_code"].nunique() if {"date", "stock_code"} <= set(df.columns) and not df.empty else pd.Series(dtype=int)
    stock_count = int(df["stock_code"].nunique()) if "stock_code" in df.columns else 0
    coverage_threshold = int(stock_count * MIN_FULL_COVERAGE_RATIO) if stock_count else 0
    latest_date = str(df["date"].max() or "") if "date" in df.columns and not df.empty else ""
    latest_effective_date = ""
    if not coverage_by_date.empty and coverage_threshold:
        effective_dates = coverage_by_date[coverage_by_date >= coverage_threshold]
        if not effective_dates.empty:
            latest_effective_date = str(effective_dates.index.max())
    latest = df[df["date"] == latest_date].copy() if latest_date else pd.DataFrame()

    # 全缓存按股票和日期计算前收，避免只看最新日期而漏掉历史异常行。
    if {"stock_code", "date", "close"} <= set(df.columns):
        df = df.sort_values(["stock_code", "date"]).copy()
        df["prev_close"] = df.groupby("stock_code")["close"].shift(1)
        df["daily_return"] = df["close"] / df["prev_close"] - 1
    else:
        df["prev_close"] = pd.NA
        df["daily_return"] = pd.NA

    validation_rows: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        flags: list[str] = []
        close = row.get("close")
        open_price = row.get("open")
        high = row.get("high")
        low = row.get("low")
        volume = row.get("volume")
        amount = row.get("amount")
        daily_return = row.get("daily_return")
        adjust_flag = str(row.get("adjust_flag", "")).strip().lower()
        if pd.isna(close) or close <= 0:
            flags.append("close<=0")
        if pd.notna(high) and pd.notna(low) and high < low:
            flags.append("high<low")
        if pd.notna(open_price) and pd.notna(high) and open_price > high:
            flags.append("open>high")
        if pd.notna(open_price) and pd.notna(low) and open_price < low:
            flags.append("open<low")
        if pd.notna(close) and pd.notna(high) and close > high:
            flags.append("close>high")
        if pd.notna(close) and pd.notna(low) and close < low:
            flags.append("close<low")
        if pd.notna(close) and close > MAX_SUSPICIOUS_CLOSE:
            flags.append("suspicious_price_close>500")
        if pd.notna(close) and close > HIGH_PRICE_NOTICE:
            flags.append("notice_close>200")
        if pd.notna(daily_return) and abs(float(daily_return)) > MAX_SUSPICIOUS_DAILY_RETURN:
            # A 股历史未复权价格会在除权除息、送转、复牌等事件上出现大跳变。
            # 只把它作为审计项；价格结构异常才阻断后端。
            flags.append("corporate_action_or_resume_jump_abs>30%")
        if pd.notna(daily_return) and abs(float(daily_return)) > 10:
            flags.append("extreme_price_jump_abs>1000%")
        if pd.isna(volume) or volume <= 0:
            flags.append("volume缺失或为0")
        if pd.isna(amount) or amount <= 0:
            flags.append("amount缺失或为0")
        if "adjust_flag" not in df.columns or adjust_flag not in VALID_ADJUST_FLAGS:
            flags.append("adjust_flag缺失或非未复权")
        if duplicate_mask.loc[row.name]:
            flags.append("同股票同日期重复行")
        validation_rows.append(
            {
                "stock_code": row.get("stock_code", ""),
                "date": row.get("date", ""),
                "open": row.get("open", ""),
                "high": high,
                "low": low,
                "close": close,
                "volume": volume,
                "amount": amount,
                "prev_close": row.get("prev_close", ""),
                "daily_return": daily_return,
                "adjust_flag": row.get("adjust_flag", ""),
                "issue_flags": split_flags(flags),
            }
        )

    validation_df = pd.DataFrame(validation_rows)
    if not validation_df.empty:
        issue_series = validation_df["issue_flags"].astype(str)
        # 本脚本聚焦价格单位/连续性；停牌或无成交导致的 volume/amount 缺失只提示，不阻断价格校验。
        critical_mask = issue_series.str.contains("close<=0|high<low|open>high|open<low|close>high|close<low|重复行|adjust_flag缺失", regex=True)
        suspicious_mask = issue_series.str.contains("suspicious_price_close>500", regex=False)
        return_mask = issue_series.str.contains("corporate_action_or_resume_jump_abs>30%", regex=False)
        extreme_jump_mask = issue_series.str.contains("extreme_price_jump_abs>1000%", regex=False)
        notice_mask = issue_series.str.contains("notice_close>200", regex=False)
    else:
        critical_mask = pd.Series(dtype=bool)
        suspicious_mask = pd.Series(dtype=bool)
        return_mask = pd.Series(dtype=bool)
        extreme_jump_mask = pd.Series(dtype=bool)
        notice_mask = pd.Series(dtype=bool)

    latest_stock_count = int(latest["stock_code"].nunique()) if "stock_code" in latest.columns else 0
    suspicious_count = int(suspicious_mask.sum()) if len(suspicious_mask) else 0
    suspicious_ratio = suspicious_count / len(df) if len(df) else 1
    abnormal_return_count = int(return_mask.sum()) if len(return_mask) else 0
    extreme_jump_count = int(extreme_jump_mask.sum()) if len(extreme_jump_mask) else 0
    critical_count = int(critical_mask.sum()) if len(critical_mask) else 0
    # close > 500 可能是真实高价股；单日收益超过 ±30% 也可能是未复权价格在除权、
    # 送转、复牌、上市初期交易中的正常跳变。二者默认只做审计，不阻断后端。
    field_misalignment_suspected = bool(critical_count > 0 or extreme_jump_count > 0)
    if abnormal_return_count:
        issues.append("检测到单日收益超过 ±30% 的跳变；未复权行情中常见于除权/复牌，已降级为审计项。")
    if extreme_jump_count:
        issues.append("检测到单日收益超过 ±1000% 的极端跳变，请人工复核是否存在价格单位或字段错位。")
    if suspicious_count:
        issues.append("检测到 close>500 行；A 股存在真实高价股，该项仅用于人工复核。")
    if latest_date and latest_effective_date and latest_date != latest_effective_date:
        issues.append(f"最新日 {latest_date} 覆盖 {latest_stock_count} 只，低于完整覆盖阈值 {coverage_threshold}，研究有效日回退到 {latest_effective_date}。")
    if missing_columns:
        issues.append("缓存字段不完整，无法确认价格口径。")

    is_valid = not missing_columns and critical_count == 0 and extreme_jump_count == 0
    payload = {
        "validation_time": now_text(),
        "cache_path": str(path),
        "is_valid": bool(is_valid),
        "latest_date": latest_date,
        "latest_date_is_partial": bool(latest_effective_date and latest_date != latest_effective_date),
        "latest_effective_date": latest_effective_date,
        "coverage_threshold": coverage_threshold,
        "total_stock_count": stock_count,
        "latest_date_stock_count": latest_stock_count,
        "row_count": int(len(df)),
        "abnormal_price_stock_count": critical_count + extreme_jump_count,
        "critical_issue_count": critical_count,
        "suspicious_close_gt_500_count": suspicious_count,
        "suspicious_daily_return_abs_gt_30pct_count": abnormal_return_count,
        "extreme_daily_return_abs_gt_1000pct_count": extreme_jump_count,
        "close_gt_200_count": int(notice_mask.sum()) if len(notice_mask) else 0,
        "field_misalignment_suspected": field_misalignment_suspected,
        "missing_columns": missing_columns,
        "issues": issues,
        "warning_message": "" if is_valid else "行情缓存价格校验失败，请先修复价格口径。",
    }
    if write_outputs:
        write_reports(df, validation_df, payload, issues)
    return payload


def write_reports(df: pd.DataFrame, validation_df: pd.DataFrame, payload: dict[str, Any], issues: list[str]) -> None:
    """写出 CSV、Markdown 和 JSON 校验报告。"""
    VALIDATION_CSV.parent.mkdir(parents=True, exist_ok=True)
    if validation_df.empty:
        with VALIDATION_CSV.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=["stock_code", "date", "issue_flags"])
            writer.writeheader()
    else:
        validation_df.to_csv(VALIDATION_CSV, index=False, encoding="utf-8-sig")
    VALIDATION_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    close_gt_500 = validation_df[validation_df["issue_flags"].astype(str).str.contains("suspicious_price_close>500", regex=False)] if not validation_df.empty else pd.DataFrame()
    close_gt_200 = validation_df[validation_df["issue_flags"].astype(str).str.contains("notice_close>200", regex=False)] if not validation_df.empty else pd.DataFrame()
    abnormal_return = validation_df[validation_df["issue_flags"].astype(str).str.contains("suspicious_daily_return_abs>30%", regex=False)] if not validation_df.empty else pd.DataFrame()
    lines = [
        "# 行情缓存价格校验报告",
        "",
        f"- 校验时间：{payload.get('validation_time')}",
        f"- 缓存文件：`{payload.get('cache_path')}`",
        f"- 总股票数：{payload.get('total_stock_count', 0)}",
        f"- 最新日期：{payload.get('latest_date') or '未知'}",
        f"- 最新日期覆盖股票数：{payload.get('latest_date_stock_count', 0)}",
        f"- 最新有效研究日期：{payload.get('latest_effective_date') or payload.get('latest_date') or '未知'}",
        f"- 完整覆盖阈值：{payload.get('coverage_threshold', 0)}",
        f"- 阻断级异常价格行数：{payload.get('abnormal_price_stock_count', 0)}",
        f"- 严重结构异常数：{payload.get('critical_issue_count', 0)}",
        f"- close > 500 股票数：{payload.get('suspicious_close_gt_500_count', 0)}",
        f"- 单日收益 > ±30% 审计行数：{payload.get('suspicious_daily_return_abs_gt_30pct_count', 0)}",
        f"- 单日收益 > ±1000% 阻断行数：{payload.get('extreme_daily_return_abs_gt_1000pct_count', 0)}",
        f"- close > 200 股票数：{payload.get('close_gt_200_count', 0)}",
        f"- 字段错位嫌疑：{'是' if payload.get('field_misalignment_suspected') else '否'}",
        f"- 最新日是否部分覆盖：{'是' if payload.get('latest_date_is_partial') else '否'}",
        f"- 是否建议重新拉取缓存：{'否' if payload.get('is_valid') else '是'}",
        f"- 校验结论：{'通过' if payload.get('is_valid') else '失败'}",
        "",
    ]
    if payload.get("missing_columns"):
        lines.extend(["## 缺失字段", "", f"- {payload['missing_columns']}", ""])
    if issues:
        lines.extend(["## 主要问题", ""])
        lines.extend([f"- {item}" for item in issues])
        lines.append("")

    lines.extend(["## close > 500 的股票列表", ""])
    if close_gt_500.empty:
        lines.append("- 无。")
    else:
        for _, row in close_gt_500.sort_values("close", ascending=False).head(100).iterrows():
            lines.append(f"- {row['stock_code']}：{row['date']} close={row['close']} high={row['high']} low={row['low']} adjust_flag={row.get('adjust_flag', '')}")
        if len(close_gt_500) > 100:
            lines.append(f"- 其余 {len(close_gt_500) - 100} 只请查看 `{VALIDATION_CSV}`。")

    lines.extend(["", "## 单日收益 > ±30% 的审计列表", ""])
    if abnormal_return.empty:
        lines.append("- 无。")
    else:
        for _, row in abnormal_return.sort_values("daily_return", key=lambda series: series.abs(), ascending=False).head(100).iterrows():
            lines.append(
                f"- {row['stock_code']}：{row['date']} prev_close={row.get('prev_close', '')} "
                f"close={row['close']} daily_return={row.get('daily_return', '')}"
            )
        if len(abnormal_return) > 100:
            lines.append(f"- 其余 {len(abnormal_return) - 100} 条请查看 `{VALIDATION_CSV}`。")

    lines.extend(["", "## close > 200 的股票列表", ""])
    if close_gt_200.empty:
        lines.append("- 无。")
    else:
        for _, row in close_gt_200.sort_values("close", ascending=False).head(100).iterrows():
            lines.append(f"- {row['stock_code']}：{row['date']} close={row['close']} adjust_flag={row.get('adjust_flag', '')}")
        if len(close_gt_200) > 100:
            lines.append(f"- 其余 {len(close_gt_200) - 100} 只请查看 `{VALIDATION_CSV}`。")

    lines.extend(
        [
            "",
            "## 字段错位嫌疑",
            "",
            "未复权行情在除权除息、送转、复牌、上市初期交易等场景可能出现超过 ±30% 的相邻日跳变。当前规则只在 OHLC 结构异常、重复行、adjust_flag 异常或极端跳变时阻断后端。",
            "",
            "## 修复命令",
            "",
            "```bash",
            "cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab",
            "source .venv/bin/activate",
            ".venv/bin/python scripts/update_full_market_baostock.py --resume --refresh-cache",
            ".venv/bin/python scripts/validate_price_cache.py",
            "```",
        ]
    )
    VALIDATION_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    """命令行入口。校验失败返回非 0，方便 shell 工作流拦截。"""
    payload = validate_cache()
    print(f"价格校验 CSV 已生成：{VALIDATION_CSV}")
    print(f"价格校验 Markdown 已生成：{VALIDATION_MD}")
    if payload.get("is_valid"):
        print("价格缓存校验通过。")
        return 0
    print("行情缓存价格校验失败，请先修复价格口径。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
