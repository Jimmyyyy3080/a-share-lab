#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AKQuant 独立因子研究适配器。

第一版只读取本地 CSV 缓存计算多因子研究分，不接日报主流程，不调用交易接口。
输出：
- outputs/akquant_factor_scores.csv
- outputs/akquant_factor_report.md
- outputs/akquant_factor_status.json
"""

from __future__ import annotations

import json
import math
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
PRICE_CACHE = OUTPUT_DIR / "full_market_recent_price_cache.csv"
PROFESSIONAL_SIGNALS = OUTPUT_DIR / "professional_signals.csv"
FINAL_WATCHLIST = OUTPUT_DIR / "final_watchlist.csv"
SCORES_CSV = OUTPUT_DIR / "akquant_factor_scores.csv"
REPORT_MD = OUTPUT_DIR / "akquant_factor_report.md"
STATUS_JSON = OUTPUT_DIR / "akquant_factor_status.json"


def now_text() -> str:
    """返回统一格式时间。"""

    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def normalize_code(value: Any) -> str:
    """统一股票代码为 6 位数字。"""

    text = str(value).strip()
    if "." in text:
        text = text.split(".")[-1]
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits.zfill(6) if digits else ""


def minmax_score(series: pd.Series, higher_is_better: bool = True) -> pd.Series:
    """把因子压缩到 0-100 分，避免极端值直接支配总分。"""

    values = pd.to_numeric(series, errors="coerce")
    if values.notna().sum() == 0:
        return pd.Series(50.0, index=series.index)
    low = values.quantile(0.02)
    high = values.quantile(0.98)
    if pd.isna(low) or pd.isna(high) or math.isclose(float(low), float(high)):
        score = pd.Series(50.0, index=series.index)
    else:
        clipped = values.clip(lower=low, upper=high)
        score = (clipped - low) / (high - low) * 100
    if not higher_is_better:
        score = 100 - score
    return score.fillna(50.0).clip(0, 100)


def load_price_cache() -> pd.DataFrame:
    """读取主行情缓存，只读不写。"""

    if not PRICE_CACHE.exists():
        raise FileNotFoundError(f"缺少主行情缓存：{PRICE_CACHE}")
    df = pd.read_csv(PRICE_CACHE, dtype={"stock_code": str})
    required = {"stock_code", "date", "open", "high", "low", "close", "volume", "amount"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise RuntimeError(f"主行情缓存缺少字段：{missing}")
    df = df[list(required)].copy()
    df["stock_code"] = df["stock_code"].map(normalize_code)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    for col in ["open", "high", "low", "close", "volume", "amount"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["stock_code", "date", "close"]).sort_values(["stock_code", "date"])
    return df[df["stock_code"] != ""].copy()


def load_optional_csv(path: Path) -> pd.DataFrame:
    """读取可选 CSV，缺失时返回空表。"""

    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path, dtype={"stock_code": str})
    if "stock_code" in df.columns:
        df["stock_code"] = df["stock_code"].map(normalize_code)
    return df


def compute_factors(price_df: pd.DataFrame) -> pd.DataFrame:
    """基于全市场缓存计算 AKQuant 第一版研究因子。"""

    work = price_df.copy()
    group = work.groupby("stock_code", group_keys=False)
    work["return_1d"] = group["close"].pct_change()
    work["momentum_20d"] = group["close"].pct_change(20) * 100
    work["momentum_60d"] = group["close"].pct_change(60) * 100
    work["volatility_20d"] = group["return_1d"].rolling(20, min_periods=10).std().reset_index(level=0, drop=True) * math.sqrt(20) * 100
    rolling_high_20 = group["close"].rolling(20, min_periods=10).max().reset_index(level=0, drop=True)
    work["drawdown_20d"] = (work["close"] / rolling_high_20 - 1) * 100
    work["avg_amount_20d"] = group["amount"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
    work["ma5"] = group["close"].rolling(5, min_periods=5).mean().reset_index(level=0, drop=True)
    work["ma10"] = group["close"].rolling(10, min_periods=10).mean().reset_index(level=0, drop=True)
    work["ma20"] = group["close"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    work["ma60"] = group["close"].rolling(60, min_periods=60).mean().reset_index(level=0, drop=True)
    work["trade_days"] = group["date"].cumcount() + 1

    latest_idx = work.groupby("stock_code")["date"].idxmax()
    latest = work.loc[latest_idx].copy().reset_index(drop=True)
    latest["latest_date"] = latest["date"].dt.strftime("%Y-%m-%d")
    latest["rps20"] = latest["momentum_20d"].rank(pct=True, method="average") * 100
    latest["rps60"] = latest["momentum_60d"].rank(pct=True, method="average") * 100

    # 多因子评分：偏向趋势强度、相对强度和流动性，同时扣除高波动/深回撤/低价等风险。
    latest["momentum_20_score"] = minmax_score(latest["momentum_20d"], True)
    latest["momentum_60_score"] = minmax_score(latest["momentum_60d"], True)
    latest["liquidity_score"] = minmax_score(latest["avg_amount_20d"], True)
    latest["volatility_health_score"] = minmax_score(latest["volatility_20d"], False)
    latest["drawdown_health_score"] = minmax_score(latest["drawdown_20d"], True)
    latest["ma_trend_score"] = 0.0
    latest.loc[latest["close"] > latest["ma20"], "ma_trend_score"] += 25
    latest.loc[latest["ma5"] > latest["ma10"], "ma_trend_score"] += 20
    latest.loc[latest["ma10"] > latest["ma20"], "ma_trend_score"] += 25
    latest.loc[latest["ma20"] > latest["ma60"], "ma_trend_score"] += 30

    latest["risk_penalty"] = 0.0
    latest.loc[latest["trade_days"] < 120, "risk_penalty"] += 12
    latest.loc[latest["avg_amount_20d"] < 50_000_000, "risk_penalty"] += 10
    latest.loc[latest["close"] < 3, "risk_penalty"] += 10
    latest.loc[latest["volatility_20d"] > latest["volatility_20d"].quantile(0.90), "risk_penalty"] += 8
    latest.loc[latest["drawdown_20d"] < -25, "risk_penalty"] += 8
    latest.loc[(latest["momentum_20d"] > 45) & (latest["rps20"] > 95), "risk_penalty"] += 6

    raw_score = (
        latest["momentum_20_score"] * 0.10
        + latest["momentum_60_score"] * 0.10
        + latest["rps20"].fillna(50) * 0.15
        + latest["rps60"].fillna(50) * 0.15
        + latest["volatility_health_score"] * 0.10
        + latest["drawdown_health_score"] * 0.10
        + latest["liquidity_score"] * 0.12
        + latest["ma_trend_score"] * 0.18
    )
    latest["akquant_factor_score"] = (raw_score - latest["risk_penalty"]).clip(0, 100).round(3)
    latest["akquant_factor_level"] = pd.cut(
        latest["akquant_factor_score"],
        bins=[-0.1, 50, 60, 75, 100],
        labels=["AKQ-R", "AKQ-C", "AKQ-B", "AKQ-A"],
    ).astype(str)
    latest.loc[latest["risk_penalty"] >= 24, "akquant_factor_level"] = "AKQ-R"

    latest["ma_trend_status"] = "弱势/待确认"
    latest.loc[(latest["close"] > latest["ma20"]) & (latest["ma5"] > latest["ma10"]) & (latest["ma10"] > latest["ma20"]), "ma_trend_status"] = "短中期多头"
    latest.loc[(latest["ma5"] > latest["ma10"]) & (latest["ma10"] > latest["ma20"]) & (latest["ma20"] > latest["ma60"]), "ma_trend_status"] = "均线多头排列"

    columns = [
        "stock_code",
        "latest_date",
        "trade_days",
        "close",
        "amount",
        "avg_amount_20d",
        "momentum_20d",
        "momentum_60d",
        "rps20",
        "rps60",
        "volatility_20d",
        "drawdown_20d",
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "ma_trend_status",
        "momentum_20_score",
        "momentum_60_score",
        "liquidity_score",
        "volatility_health_score",
        "drawdown_health_score",
        "ma_trend_score",
        "risk_penalty",
        "akquant_factor_score",
        "akquant_factor_level",
    ]
    return latest[columns].sort_values(["akquant_factor_score", "rps60"], ascending=False).reset_index(drop=True)


def enrich_with_cross_validation(scores: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """与 professional_signals 和 final_watchlist 做交叉验证。"""

    result = scores.copy()
    professional = load_optional_csv(PROFESSIONAL_SIGNALS)
    final_watchlist = load_optional_csv(FINAL_WATCHLIST)

    if not professional.empty:
        keep_cols = [
            col
            for col in [
                "stock_code",
                "stock_name",
                "industry",
                "sector",
                "professional_score",
                "professional_level",
                "signal_types",
                "risk_flags",
            ]
            if col in professional.columns
        ]
        result = result.merge(professional[keep_cols], on="stock_code", how="left")
    else:
        result["professional_score"] = pd.NA
        result["professional_level"] = ""

    if not final_watchlist.empty:
        keep_cols = [
            col
            for col in ["stock_code", "stock_name", "industry", "sector", "watchlist_level", "candidate_score"]
            if col in final_watchlist.columns
        ]
        result = result.merge(final_watchlist[keep_cols], on="stock_code", how="left", suffixes=("", "_watchlist"))
        # professional_signals 不覆盖全市场，缺失的名称/行业/板块用 final_watchlist 补齐。
        for col in ["stock_name", "industry", "sector"]:
            backup = f"{col}_watchlist"
            if col in result.columns and backup in result.columns:
                result[col] = result[col].where(result[col].notna() & (result[col].astype(str) != ""), result[backup])
                result = result.drop(columns=[backup])
    else:
        result["watchlist_level"] = ""
        result["candidate_score"] = pd.NA

    result["professional_cross_signal"] = "未命中专业信号"
    result.loc[
        (result["akquant_factor_level"] == "AKQ-A") & (result.get("professional_level", "") == "A 级重点观察"),
        "professional_cross_signal",
    ] = "AKQ-A 与专业 A 级共振"
    result.loc[
        (result["akquant_factor_level"].isin(["AKQ-A", "AKQ-B"]))
        & (result.get("professional_level", "").isin(["A 级重点观察", "B 级普通观察"]))
        & (result["professional_cross_signal"] == "未命中专业信号"),
        "professional_cross_signal",
    ] = "AKQ 强势与专业观察池共振"
    result.loc[
        (result["akquant_factor_level"] == "AKQ-A")
        & (~result.get("professional_level", "").isin(["A 级重点观察", "B 级普通观察"])),
        "professional_cross_signal",
    ] = "AKQ-A 单独强势，需人工复核"
    result.loc[
        (result["akquant_factor_level"].isin(["AKQ-R", "AKQ-C"]))
        & (result.get("professional_level", "") == "A 级重点观察"),
        "professional_cross_signal",
    ] = "专业 A 级但 AKQ 风险/弱势，需复核"

    for col in ["stock_name", "industry", "sector", "professional_level", "signal_types", "risk_flags", "watchlist_level"]:
        if col not in result.columns:
            result[col] = ""
        result[col] = result[col].fillna("")

    summary = {
        "professional_signals_exists": PROFESSIONAL_SIGNALS.exists(),
        "final_watchlist_exists": FINAL_WATCHLIST.exists(),
        "akq_a_count": int((result["akquant_factor_level"] == "AKQ-A").sum()),
        "akq_b_count": int((result["akquant_factor_level"] == "AKQ-B").sum()),
        "akq_c_count": int((result["akquant_factor_level"] == "AKQ-C").sum()),
        "akq_r_count": int((result["akquant_factor_level"] == "AKQ-R").sum()),
        "akq_a_professional_a_overlap": int(
            ((result["akquant_factor_level"] == "AKQ-A") & (result.get("professional_level", "") == "A 级重点观察")).sum()
        ),
        "akq_ab_professional_ab_overlap": int(
            (
                result["akquant_factor_level"].isin(["AKQ-A", "AKQ-B"])
                & result.get("professional_level", "").isin(["A 级重点观察", "B 级普通观察"])
            ).sum()
        ),
    }
    return result, summary


def write_outputs(scores: pd.DataFrame, status: dict[str, Any]) -> None:
    """写出 CSV、JSON 和 Markdown 报告。"""

    scores.to_csv(SCORES_CSV, index=False, encoding="utf-8-sig")
    STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")

    def display(value: Any) -> str:
        """Markdown 展示时隐藏 NaN/None。"""

        if pd.isna(value):
            return ""
        return str(value)

    top = scores.head(30)
    lines = [
        "# AKQuant 独立多因子研究报告",
        "",
        f"- 生成时间：{status['generated_at']}",
        f"- 输入行情缓存：`{PRICE_CACHE}`",
        f"- 输出 CSV：`{SCORES_CSV}`",
        f"- 计算股票数：{status.get('stock_count', 0)}",
        f"- 行情缓存最新有效截面日期：{status.get('latest_factor_date') or '未知'}",
        f"- professional_signals 是否存在：{'是' if status['cross_validation'].get('professional_signals_exists') else '否'}",
        f"- final_watchlist 是否存在：{'是' if status['cross_validation'].get('final_watchlist_exists') else '否'}",
        "",
        "## 分层统计",
        "",
        "| level | count |",
        "|---|---:|",
        f"| AKQ-A | {status['cross_validation'].get('akq_a_count', 0)} |",
        f"| AKQ-B | {status['cross_validation'].get('akq_b_count', 0)} |",
        f"| AKQ-C | {status['cross_validation'].get('akq_c_count', 0)} |",
        f"| AKQ-R | {status['cross_validation'].get('akq_r_count', 0)} |",
        "",
        "## 交叉验证摘要",
        "",
        f"- AKQ-A 与专业 A 级重合数量：{status['cross_validation'].get('akq_a_professional_a_overlap', 0)}",
        f"- AKQ-A/B 与专业 A/B 重合数量：{status['cross_validation'].get('akq_ab_professional_ab_overlap', 0)}",
        "",
        "## Top 30 因子股票",
        "",
        "| stock_code | stock_name | level | score | rps20 | rps60 | momentum_20d | momentum_60d | professional_level | cross_signal |",
        "|---|---|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for _, row in top.iterrows():
        lines.append(
            f"| {display(row.get('stock_code',''))} | {display(row.get('stock_name',''))} | {display(row.get('akquant_factor_level',''))} | "
            f"{row.get('akquant_factor_score',0):.3f} | {row.get('rps20',0):.3f} | {row.get('rps60',0):.3f} | "
            f"{row.get('momentum_20d',0):.3f} | {row.get('momentum_60d',0):.3f} | "
            f"{display(row.get('professional_level',''))} | {display(row.get('professional_cross_signal',''))} |"
        )
    lines.extend(
        [
            "",
            "## 因子说明",
            "",
            "- 20日动量、60日动量：按最新收盘价相对 N 日前收盘价计算。",
            "- RPS20、RPS60：按全市场 20/60 日动量横截面百分位计算。",
            "- 20日波动率：日收益标准差按 20 日尺度折算，分数中低波动更优。",
            "- 20日回撤：最新价相对近 20 日高点回撤，回撤越浅越优。",
            "- 成交额流动性：近 20 日平均成交额，越高越优。",
            "- 均线趋势：close、MA5、MA10、MA20、MA60 的趋势结构打分。",
            "- 风险扣分：交易日不足、低成交额、低价、高波动、深回撤、短期过热等扣分。",
            "",
            "## 边界声明",
            "",
            "- 这是 AKQuant 独立因子研究层的第一版输出，不替代 `professional_signal_engine.py`。",
            "- 第一版没有接入 `scripts/daily_a_share_report.sh`，也没有修改自动更新 cron。",
            "- 本脚本只读取本地 CSV，不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。",
            "- 不构成投资建议，不做自动交易，不做实盘下单，不调用真实账户。",
        ]
    )
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")


def run() -> int:
    """执行因子计算。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        price_df = load_price_cache()
        scores = compute_factors(price_df)
        scores, cross_summary = enrich_with_cross_validation(scores)
        latest_factor_date = scores["latest_date"].mode().iloc[0] if not scores.empty else ""
        status = {
            "generated_at": now_text(),
            "success": True,
            "inputs": {
                "price_cache": str(PRICE_CACHE),
                "professional_signals": str(PROFESSIONAL_SIGNALS),
                "final_watchlist": str(FINAL_WATCHLIST),
            },
            "outputs": {
                "csv": str(SCORES_CSV),
                "markdown": str(REPORT_MD),
                "status": str(STATUS_JSON),
            },
            "row_count": int(len(price_df)),
            "stock_count": int(scores["stock_code"].nunique()),
            "latest_factor_date": latest_factor_date,
            "cross_validation": cross_summary,
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
                "daily_report_integration": False,
            },
        }
        write_outputs(scores, status)
        print(f"AKQuant 因子评分 CSV 已生成：{SCORES_CSV}")
        print(f"AKQuant 因子研究报告已生成：{REPORT_MD}")
        return 0
    except Exception as exc:  # noqa: BLE001 - 失败必须写报告，不让用户只看到 traceback。
        status = {
            "generated_at": now_text(),
            "success": False,
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(limit=8),
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
                "daily_report_integration": False,
            },
        }
        STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        REPORT_MD.write_text(
            "\n".join(
                [
                    "# AKQuant 独立多因子研究报告",
                    "",
                    "本次因子研究未成功完成。",
                    "",
                    f"- 失败原因：{status['error']}",
                    "- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。",
                    "- 不构成投资建议，不做自动交易，不做实盘下单。",
                    "",
                    "```text",
                    status["traceback"],
                    "```",
                ]
            ),
            encoding="utf-8",
        )
        print(f"AKQuant 因子研究失败，已写入报告：{REPORT_MD}")
        return 0


if __name__ == "__main__":
    raise SystemExit(run())
