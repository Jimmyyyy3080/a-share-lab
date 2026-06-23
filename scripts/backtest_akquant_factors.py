#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AKQuant 因子未来收益验证脚本。

本脚本只读取本地 CSV，统计 AKQuant 因子分层和交叉组合的未来收益。
不修改 Sequoia-X 核心代码，不写数据库，不接自动交易，不做实盘下单。
"""

from __future__ import annotations

import json
import math
import traceback
import argparse
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
FACTOR_SCORES_CSV = OUTPUT_DIR / "akquant_factor_scores.csv"
PRICE_CACHE_CSV = OUTPUT_DIR / "full_market_recent_price_cache.csv"
PROFESSIONAL_SIGNALS_CSV = OUTPUT_DIR / "professional_signals.csv"

OUT_CSV = OUTPUT_DIR / "akquant_factor_forward_return.csv"
OUT_MD = OUTPUT_DIR / "akquant_factor_forward_return.md"
OUT_STATUS_JSON = OUTPUT_DIR / "akquant_factor_forward_return_status.json"
ROLLING_OUT_CSV = OUTPUT_DIR / "akquant_factor_rolling_forward_return.csv"
ROLLING_OUT_MD = OUTPUT_DIR / "akquant_factor_rolling_forward_return.md"
ROLLING_STATUS_JSON = OUTPUT_DIR / "akquant_factor_rolling_status.json"
PORTFOLIO_OUT_CSV = OUTPUT_DIR / "akquant_portfolio_backtest.csv"
PORTFOLIO_OUT_MD = OUTPUT_DIR / "akquant_portfolio_backtest.md"
PORTFOLIO_STATUS_JSON = OUTPUT_DIR / "akquant_portfolio_backtest_status.json"
PORTFOLIO_AUDIT_CSV = OUTPUT_DIR / "akquant_portfolio_backtest_audit.csv"
PORTFOLIO_CLEAN_MD = OUTPUT_DIR / "akquant_portfolio_backtest_clean.md"
PORTFOLIO_CLEAN_STATUS_JSON = OUTPUT_DIR / "akquant_portfolio_backtest_clean_status.json"
HISTORICAL_PROF_AKQ_CSV = OUTPUT_DIR / "historical_professional_akq_backtest.csv"
HISTORICAL_PROF_AKQ_MD = OUTPUT_DIR / "historical_professional_akq_backtest.md"
HISTORICAL_PROF_AKQ_STATUS_JSON = OUTPUT_DIR / "historical_professional_akq_backtest_status.json"
HISTORICAL_PROF_AKQ_TIMING_CSV = OUTPUT_DIR / "historical_professional_akq_timing_backtest.csv"
HISTORICAL_PROF_AKQ_TIMING_MD = OUTPUT_DIR / "historical_professional_akq_timing_backtest.md"
HISTORICAL_PROF_AKQ_TIMING_STATUS_JSON = OUTPUT_DIR / "historical_professional_akq_timing_status.json"

HORIZONS = [1, 3, 5, 10, 20]
PROFESSIONAL_AB_LEVELS = {"A 级重点观察", "B 级普通观察"}
MIN_VALID_FORWARD_RETURN = -95.0
MAX_VALID_FORWARD_RETURN = 500.0
DEFAULT_MIN_AMOUNT = 50_000_000.0
TRADING_DAYS_PER_YEAR = 252


def now_text() -> str:
    """返回统一格式时间。"""

    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""

    parser = argparse.ArgumentParser(description="AKQuant 因子未来收益验证")
    parser.add_argument("--rolling-history", action="store_true", help="启用历史滚动回放模式，每隔 5 个交易日重算一次 AKQ 因子分层")
    parser.add_argument("--portfolio-backtest", action="store_true", help="启用 AKQ 历史截面等权组合回测")
    parser.add_argument("--historical-professional-backtest", action="store_true", help="启用历史 professional 标签重算 + AKQ 交叉组合回测")
    parser.add_argument("--market-timing", action="store_true", help="启用 historical professional + AKQ 市场择时对比回测")
    parser.add_argument("--step", type=int, default=5, help="滚动回放截面间隔交易日，默认 5")
    parser.add_argument("--min-history-days", type=int, default=60, help="滚动回放最少历史交易日，默认 60")
    parser.add_argument("--cost-bps", type=float, default=10.0, help="组合回测单边交易成本，单位 bps，默认 10")
    parser.add_argument("--min-amount", type=float, default=DEFAULT_MIN_AMOUNT, help="组合回测成交额过滤阈值，默认 5000 万")
    parser.add_argument("--max-daily-return", type=float, default=0.3, help="单票日收益异常阈值，默认 0.3，即 30%")
    parser.add_argument("--keep-abnormal", action="store_true", help="组合回测中保留异常单票日收益，默认剔除")
    return parser.parse_args()


def normalize_code(value: Any) -> str:
    """统一股票代码为 6 位数字。"""

    if pd.isna(value):
        return ""
    text = str(value).strip()
    if "." in text:
        text = text.split(".")[-1]
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits.zfill(6) if digits else ""


def minmax_score(series: pd.Series, higher_is_better: bool = True) -> pd.Series:
    """把单个截面的因子压缩到 0-100 分。"""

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


def calc_valid_forward_return(entry_close: float, future_close: float) -> tuple[Any, bool]:
    """计算未来收益，并过滤明显异常的未复权价格跳变。"""

    if not math.isfinite(entry_close) or not math.isfinite(future_close) or entry_close <= 0 or future_close <= 0:
        return pd.NA, True
    ret = (future_close / entry_close - 1) * 100
    if ret < MIN_VALID_FORWARD_RETURN or ret > MAX_VALID_FORWARD_RETURN:
        return pd.NA, True
    return round(ret, 4), False


def load_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """读取输入文件。"""

    missing = [str(path) for path in [FACTOR_SCORES_CSV, PRICE_CACHE_CSV, PROFESSIONAL_SIGNALS_CSV] if not path.exists()]
    if missing:
        raise FileNotFoundError(f"缺少输入文件：{missing}")

    factor_df = pd.read_csv(FACTOR_SCORES_CSV, dtype={"stock_code": str})
    price_df = pd.read_csv(PRICE_CACHE_CSV, dtype={"stock_code": str})
    professional_df = pd.read_csv(PROFESSIONAL_SIGNALS_CSV, dtype={"stock_code": str})

    required_factor = {"stock_code", "latest_date", "akquant_factor_level", "akquant_factor_score"}
    required_price = {"stock_code", "date", "open", "high", "low", "close", "amount"}
    missing_factor = sorted(required_factor - set(factor_df.columns))
    missing_price = sorted(required_price - set(price_df.columns))
    if missing_factor:
        raise RuntimeError(f"AKQuant 因子分缺少字段：{missing_factor}")
    if missing_price:
        raise RuntimeError(f"行情缓存缺少字段：{missing_price}")

    for df in [factor_df, price_df, professional_df]:
        if "stock_code" in df.columns:
            df["stock_code"] = df["stock_code"].map(normalize_code)
    price_df["date"] = pd.to_datetime(price_df["date"], errors="coerce")
    for col in ["open", "high", "low", "close", "amount"]:
        price_df[col] = pd.to_numeric(price_df[col], errors="coerce")
    price_df = price_df.dropna(subset=["stock_code", "date", "close"]).sort_values(["stock_code", "date"])
    return factor_df, price_df, professional_df


def ensure_professional_columns(factor_df: pd.DataFrame, professional_df: pd.DataFrame) -> pd.DataFrame:
    """确保因子表拥有 professional_level 等交叉验证字段。"""

    result = factor_df.copy()
    if "professional_level" in result.columns:
        result["professional_level"] = result["professional_level"].fillna("").astype(str)
        return result

    keep_cols = [col for col in ["stock_code", "professional_level", "professional_score", "signal_types"] if col in professional_df.columns]
    if keep_cols:
        result = result.merge(professional_df[keep_cols], on="stock_code", how="left")
    if "professional_level" not in result.columns:
        result["professional_level"] = ""
    result["professional_level"] = result["professional_level"].fillna("").astype(str)
    return result


def calc_forward_returns(factor_df: pd.DataFrame, price_df: pd.DataFrame) -> pd.DataFrame:
    """为每只股票计算从因子截面日开始的未来收益。"""

    rows: list[dict[str, Any]] = []
    price_groups = {code: g.reset_index(drop=True) for code, g in price_df.groupby("stock_code")}

    for _, item in factor_df.iterrows():
        code = normalize_code(item.get("stock_code", ""))
        if not code or code not in price_groups:
            continue
        one = price_groups[code]
        signal_date = pd.to_datetime(item.get("latest_date"), errors="coerce")
        if pd.isna(signal_date):
            continue
        exact_idx = one.index[one["date"] == signal_date].tolist()
        if not exact_idx:
            # 因子截面必须能在行情缓存中找到，找不到就跳过，避免伪造入场价。
            continue
        idx = exact_idx[-1]
        entry_close = float(one.loc[idx, "close"])
        if not math.isfinite(entry_close) or entry_close <= 0:
            continue

        row = {
            "stock_code": code,
            "stock_name": item.get("stock_name", ""),
            "signal_date": signal_date.date().isoformat(),
            "entry_close": entry_close,
            "akquant_factor_level": item.get("akquant_factor_level", ""),
            "akquant_factor_score": item.get("akquant_factor_score", ""),
            "professional_level": item.get("professional_level", ""),
            "professional_score": item.get("professional_score", ""),
            "professional_cross_signal": item.get("professional_cross_signal", ""),
        }
        for horizon in HORIZONS:
            future_idx = idx + horizon
            if future_idx < len(one):
                future_close = float(one.loc[future_idx, "close"])
                ret, abnormal = calc_valid_forward_return(entry_close, future_close)
                row[f"future_date_{horizon}d"] = one.loc[future_idx, "date"].date().isoformat()
                row[f"return_{horizon}d"] = ret
                row[f"abnormal_return_{horizon}d"] = abnormal
            else:
                row[f"future_date_{horizon}d"] = ""
                row[f"return_{horizon}d"] = pd.NA
                row[f"abnormal_return_{horizon}d"] = False
        rows.append(row)

    return pd.DataFrame(rows)


def add_group_memberships(detail_df: pd.DataFrame) -> list[dict[str, Any]]:
    """生成分层和交叉组合的成员定义。"""

    groups: list[dict[str, Any]] = []
    for level in ["AKQ-A", "AKQ-B", "AKQ-C", "AKQ-R"]:
        mask = detail_df["akquant_factor_level"].fillna("").astype(str) == level
        groups.append({"group_type": "akquant_level", "group_name": level, "mask": mask})

    professional = detail_df["professional_level"].fillna("").astype(str)
    akq = detail_df["akquant_factor_level"].fillna("").astype(str)
    groups.extend(
        [
            {
                "group_type": "cross_combo",
                "group_name": "AKQ-A 且 professional A/B",
                "mask": (akq == "AKQ-A") & professional.isin(PROFESSIONAL_AB_LEVELS),
            },
            {
                "group_type": "cross_combo",
                "group_name": "AKQ-A 但 professional 剔除",
                "mask": (akq == "AKQ-A") & professional.str.contains("剔除", na=False),
            },
            {
                "group_type": "cross_combo",
                "group_name": "professional A 但 AKQ 非 A",
                "mask": (professional == "A 级重点观察") & (akq != "AKQ-A"),
            },
        ]
    )
    return groups


def summarize_groups(detail_df: pd.DataFrame) -> pd.DataFrame:
    """按 AKQ 分层和交叉组合统计未来收益。"""

    summary_rows: list[dict[str, Any]] = []
    groups = add_group_memberships(detail_df)
    for group in groups:
        g = detail_df[group["mask"]].copy()
        total = int(len(g))
        for horizon in HORIZONS:
            col = f"return_{horizon}d"
            abnormal_col = f"abnormal_return_{horizon}d"
            valid = pd.to_numeric(g[col], errors="coerce").dropna() if col in g.columns else pd.Series(dtype=float)
            abnormal_count = int(g[abnormal_col].fillna(False).astype(bool).sum()) if abnormal_col in g.columns else 0
            summary_rows.append(
                {
                    "group_type": group["group_type"],
                    "group_name": group["group_name"],
                    "horizon_days": horizon,
                    "total_candidates": total,
                    "sample_count": int(len(valid)),
                    "missing_future_count": int(total - len(valid)),
                    "abnormal_return_count": abnormal_count,
                    "win_rate": round(float((valid > 0).mean() * 100), 4) if len(valid) else pd.NA,
                    "average_return": round(float(valid.mean()), 4) if len(valid) else pd.NA,
                    "median_return": round(float(valid.median()), 4) if len(valid) else pd.NA,
                    "max_loss": round(float(valid.min()), 4) if len(valid) else pd.NA,
                    "max_gain": round(float(valid.max()), 4) if len(valid) else pd.NA,
                }
            )
    return pd.DataFrame(summary_rows)


def choose_best_combo(summary_df: pd.DataFrame) -> dict[str, Any]:
    """在交叉组合中寻找已有未来数据下表现最好的组合。"""

    combo = summary_df[(summary_df["group_type"] == "cross_combo") & (summary_df["sample_count"] > 0)].copy()
    if combo.empty:
        return {
            "available": False,
            "reason": "交叉组合暂无未来行情样本，无法判断哪个组合后续表现最好。",
        }
    preferred = combo[combo["horizon_days"] == 5]
    rank_base = preferred if not preferred.empty else combo
    rank_base = rank_base.copy()
    rank_base["average_return_num"] = pd.to_numeric(rank_base["average_return"], errors="coerce")
    rank_base["win_rate_num"] = pd.to_numeric(rank_base["win_rate"], errors="coerce")
    rank_base = rank_base.sort_values(["average_return_num", "win_rate_num", "sample_count"], ascending=[False, False, False])
    best = rank_base.iloc[0].to_dict()
    best["available"] = True
    best["selection_rule"] = "优先比较 5 日平均收益；若 5 日没有样本，则比较已有 horizon 的平均收益、胜率和样本数。"
    return best


def prepare_rolling_feature_frame(price_df: pd.DataFrame) -> pd.DataFrame:
    """预计算每只股票每个交易日的历史滚动因子，所有指标只使用当日及之前数据。"""

    work = price_df.copy().sort_values(["stock_code", "date"])
    group = work.groupby("stock_code", group_keys=False)
    work["prev_close"] = group["close"].shift(1)
    work["return_1d"] = group["close"].pct_change()
    delta = group["close"].diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.groupby(work["stock_code"]).rolling(14, min_periods=14).mean().reset_index(level=0, drop=True)
    avg_loss = loss.groupby(work["stock_code"]).rolling(14, min_periods=14).mean().reset_index(level=0, drop=True)
    rs = avg_gain / avg_loss.replace(0, pd.NA)
    work["rsi14"] = (100 - 100 / (1 + rs)).fillna(50.0)
    work["ema12"] = group["close"].transform(lambda s: s.ewm(span=12, adjust=False).mean())
    work["ema26"] = group["close"].transform(lambda s: s.ewm(span=26, adjust=False).mean())
    work["macd_dif"] = work["ema12"] - work["ema26"]
    work["macd_dea"] = work.groupby("stock_code")["macd_dif"].transform(lambda s: s.ewm(span=9, adjust=False).mean())
    work["macd_bar"] = 2 * (work["macd_dif"] - work["macd_dea"])
    work["prev_macd_dif"] = group["macd_dif"].shift(1)
    work["prev_macd_dea"] = group["macd_dea"].shift(1)
    work["prev_macd_bar"] = group["macd_bar"].shift(1)
    work["momentum_20d"] = group["close"].pct_change(20) * 100
    work["momentum_60d"] = group["close"].pct_change(60) * 100
    work["volatility_20d"] = group["return_1d"].rolling(20, min_periods=10).std().reset_index(level=0, drop=True) * math.sqrt(20) * 100
    rolling_high_20 = group["close"].rolling(20, min_periods=10).max().reset_index(level=0, drop=True)
    work["high_20d"] = group["high"].rolling(20, min_periods=10).max().reset_index(level=0, drop=True)
    work["drawdown_20d"] = (work["close"] / rolling_high_20 - 1) * 100
    work["avg_amount_20d"] = group["amount"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
    work["ma5"] = group["close"].rolling(5, min_periods=5).mean().reset_index(level=0, drop=True)
    work["ma10"] = group["close"].rolling(10, min_periods=10).mean().reset_index(level=0, drop=True)
    work["ma20"] = group["close"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    work["ma60"] = group["close"].rolling(60, min_periods=60).mean().reset_index(level=0, drop=True)
    work["ma20_prev5"] = group["ma20"].shift(5)
    work["ma20_up"] = work["ma20"] > work["ma20_prev5"]
    work["trade_days"] = group["date"].cumcount() + 1
    return work


def score_one_snapshot(snapshot: pd.DataFrame, snapshot_date: pd.Timestamp) -> pd.DataFrame:
    """对单个历史截面计算 AKQ 因子分层。"""

    if snapshot.empty:
        return pd.DataFrame()
    latest = snapshot.copy()
    latest = latest.dropna(subset=["momentum_20d", "momentum_60d", "ma20", "ma60", "avg_amount_20d"])
    latest = latest[latest["close"] > 0].copy()
    if latest.empty:
        return pd.DataFrame()

    latest["rps20"] = latest["momentum_20d"].rank(pct=True, method="average") * 100
    latest["rps60"] = latest["momentum_60d"].rank(pct=True, method="average") * 100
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
    latest["signal_date"] = snapshot_date.date().isoformat()
    return latest[
        [
            "stock_code",
            "signal_date",
            "open",
            "high",
            "low",
            "close",
            "amount",
            "avg_amount_20d",
            "prev_close",
            "akquant_factor_score",
            "akquant_factor_level",
            "rps20",
            "rps60",
            "momentum_20d",
            "momentum_60d",
            "volatility_20d",
            "drawdown_20d",
            "high_20d",
            "ma5",
            "ma10",
            "ma20",
            "ma60",
            "ma20_up",
            "rsi14",
            "macd_dif",
            "macd_dea",
            "macd_bar",
            "prev_macd_bar",
            "risk_penalty",
        ]
    ].copy()


def attach_static_professional_labels(snapshot_scores: pd.DataFrame, professional_df: pd.DataFrame) -> pd.DataFrame:
    """给滚动截面附加当前 professional 标签，用于静态交叉切片。"""

    result = snapshot_scores.copy()
    keep_cols = [
        col
        for col in ["stock_code", "stock_name", "professional_level", "professional_score", "risk_flags"]
        if col in professional_df.columns
    ]
    if keep_cols:
        result = result.merge(professional_df[keep_cols].drop_duplicates("stock_code"), on="stock_code", how="left")
    if "professional_level" not in result.columns:
        result["professional_level"] = ""
    result["professional_level"] = result["professional_level"].fillna("").astype(str)
    return result


def calc_rolling_forward_returns(
    price_df: pd.DataFrame,
    professional_df: pd.DataFrame,
    step: int = 5,
    min_history_days: int = 60,
) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """历史滚动回放：每隔 N 个交易日重算 AKQ 分层并计算未来收益。"""

    feature_df = prepare_rolling_feature_frame(price_df)
    trading_dates = sorted(feature_df["date"].dropna().unique())
    if not trading_dates:
        return pd.DataFrame(), pd.DataFrame(), []
    usable_dates = trading_dates[min_history_days:: max(step, 1)]
    price_groups = {code: g.reset_index(drop=True) for code, g in price_df.groupby("stock_code")}
    rows: list[dict[str, Any]] = []
    used_dates: list[str] = []

    for snapshot_date in usable_dates:
        snapshot = feature_df[feature_df["date"] == snapshot_date].copy()
        scored = score_one_snapshot(snapshot, pd.Timestamp(snapshot_date))
        if scored.empty:
            continue
        scored = attach_static_professional_labels(scored, professional_df)
        used_dates.append(pd.Timestamp(snapshot_date).date().isoformat())

        for _, item in scored.iterrows():
            code = normalize_code(item.get("stock_code", ""))
            if code not in price_groups:
                continue
            one = price_groups[code]
            idx_list = one.index[one["date"] == snapshot_date].tolist()
            if not idx_list:
                continue
            idx = idx_list[-1]
            entry_close = float(one.loc[idx, "close"])
            if not math.isfinite(entry_close) or entry_close <= 0:
                continue
            row = {
                "snapshot_date": pd.Timestamp(snapshot_date).date().isoformat(),
                "stock_code": code,
                "entry_close": entry_close,
                "akquant_factor_level": item.get("akquant_factor_level", ""),
                "akquant_factor_score": item.get("akquant_factor_score", ""),
                "professional_level": item.get("professional_level", ""),
                "professional_score": item.get("professional_score", ""),
            }
            for horizon in HORIZONS:
                future_idx = idx + horizon
                if future_idx < len(one):
                    future_close = float(one.loc[future_idx, "close"])
                    ret, abnormal = calc_valid_forward_return(entry_close, future_close)
                    row[f"future_date_{horizon}d"] = one.loc[future_idx, "date"].date().isoformat()
                    row[f"return_{horizon}d"] = ret
                    row[f"abnormal_return_{horizon}d"] = abnormal
                else:
                    row[f"future_date_{horizon}d"] = ""
                    row[f"return_{horizon}d"] = pd.NA
                    row[f"abnormal_return_{horizon}d"] = False
            rows.append(row)

    detail_df = pd.DataFrame(rows)
    summary_df = summarize_groups(detail_df) if not detail_df.empty else pd.DataFrame()
    return detail_df, summary_df, used_dates


def build_daily_return_map(price_df: pd.DataFrame) -> pd.DataFrame:
    """构造日收益矩阵，后续组合净值只使用真实缓存行情。"""

    work = price_df.copy().sort_values(["stock_code", "date"])
    work["daily_return"] = work.groupby("stock_code")["close"].pct_change()
    pivot = work.pivot(index="date", columns="stock_code", values="daily_return").sort_index()
    return pivot


def build_price_lookup(price_df: pd.DataFrame) -> pd.DataFrame:
    """构造价格查询表，用于组合收益审计。"""

    work = price_df.copy().sort_values(["stock_code", "date"])
    work["prev_close_for_return"] = work.groupby("stock_code")["close"].shift(1)
    keep_cols = ["date", "stock_code", "prev_close_for_return", "close"]
    return work[keep_cols].set_index(["date", "stock_code"]).sort_index()


def build_market_timing_frame(price_df: pd.DataFrame) -> pd.DataFrame:
    """用全市场等权收益和中位数 5 日收益构造市场择时环境。"""

    work = price_df.copy().sort_values(["stock_code", "date"])
    work["daily_return"] = work.groupby("stock_code")["close"].pct_change()
    work["return_5d"] = work.groupby("stock_code")["close"].pct_change(5)
    daily = work.groupby("date").agg(
        market_equal_return=("daily_return", "mean"),
        market_median_return_1d=("daily_return", "median"),
        market_median_return_5d=("return_5d", "median"),
        stock_count=("stock_code", "nunique"),
    )
    daily["market_equal_return"] = daily["market_equal_return"].fillna(0.0)
    daily["market_index"] = (1.0 + daily["market_equal_return"]).cumprod()
    daily["market_ma20"] = daily["market_index"].rolling(20, min_periods=20).mean()
    daily["market_ma20_prev5"] = daily["market_ma20"].shift(5)
    daily["above_ma20"] = daily["market_index"] > daily["market_ma20"]
    daily["ma20_up"] = daily["market_ma20"] > daily["market_ma20_prev5"]
    daily["median_5d_positive"] = daily["market_median_return_5d"] > 0
    daily["market_regime"] = "risk_off"
    daily.loc[daily["above_ma20"] & daily["ma20_up"] & daily["median_5d_positive"], "market_regime"] = "risk_on"
    return daily.reset_index()


def is_st_like(row: pd.Series) -> bool:
    """基于当前可用字段近似识别 ST 或风险标记股票。"""

    stock_name = str(row.get("stock_name", "") or "").upper()
    risk_flags = str(row.get("risk_flags", "") or "").upper()
    return "ST" in stock_name or "ST" in risk_flags


def is_limit_up_unable_to_buy(row: pd.Series) -> bool:
    """近似识别涨停无法买入，避免把不可成交标的纳入新开仓。"""

    prev_close = pd.to_numeric(row.get("prev_close"), errors="coerce")
    close = pd.to_numeric(row.get("close"), errors="coerce")
    high = pd.to_numeric(row.get("high"), errors="coerce")
    if pd.isna(prev_close) or pd.isna(close) or pd.isna(high) or prev_close <= 0 or close <= 0:
        return False
    pct = close / prev_close - 1
    # A 股涨停幅度因板块不同存在 10%/20%/30% 差异，这里只做保守近似：收盘接近最高且涨幅显著。
    return bool(pct >= 0.095 and high <= close * 1.002)


def tradable_filter(scored: pd.DataFrame, min_amount: float) -> tuple[pd.DataFrame, dict[str, int]]:
    """组合开仓前过滤 ST、低流动性、明显异常和涨停无法买入样本。"""

    if scored.empty:
        return scored.copy(), {"input": 0, "st": 0, "low_amount": 0, "bad_price": 0, "limit_up": 0, "output": 0}

    work = scored.copy()
    bad_price = (
        (pd.to_numeric(work.get("open"), errors="coerce") <= 0)
        | (pd.to_numeric(work.get("high"), errors="coerce") <= 0)
        | (pd.to_numeric(work.get("low"), errors="coerce") <= 0)
        | (pd.to_numeric(work.get("close"), errors="coerce") <= 0)
    )
    low_amount = (
        (pd.to_numeric(work.get("amount"), errors="coerce") < min_amount)
        | (pd.to_numeric(work.get("avg_amount_20d"), errors="coerce") < min_amount)
    )
    st_mask = work.apply(is_st_like, axis=1)
    limit_up = work.apply(is_limit_up_unable_to_buy, axis=1)
    keep = ~(bad_price | low_amount | st_mask | limit_up)
    stats = {
        "input": int(len(work)),
        "st": int(st_mask.sum()),
        "low_amount": int(low_amount.sum()),
        "bad_price": int(bad_price.sum()),
        "limit_up": int(limit_up.sum()),
        "output": int(keep.sum()),
    }
    return work[keep].copy(), stats


def select_portfolio(scored: pd.DataFrame, strategy: str) -> pd.DataFrame:
    """按指定组合规则从历史截面中选择等权持仓。"""

    if scored.empty:
        return pd.DataFrame()
    professional = scored.get("professional_level", pd.Series("", index=scored.index)).fillna("").astype(str)
    akq = scored.get("akquant_factor_level", pd.Series("", index=scored.index)).fillna("").astype(str)
    base = scored.copy()
    if strategy == "AKQ-A Top10":
        selected = base[akq == "AKQ-A"].copy().nlargest(10, "akquant_factor_score")
    elif strategy == "AKQ-A Top20":
        selected = base[akq == "AKQ-A"].copy().nlargest(20, "akquant_factor_score")
    elif strategy == "AKQ-A 且 professional A/B":
        selected = base[(akq == "AKQ-A") & professional.isin(PROFESSIONAL_AB_LEVELS)].copy().nlargest(20, "akquant_factor_score")
    elif strategy == "professional A Top10":
        selected = base[professional == "A 级重点观察"].copy().nlargest(10, "akquant_factor_score")
    elif strategy == "AKQ-A 但 professional 剔除":
        selected = base[(akq == "AKQ-A") & professional.str.contains("剔除", na=False)].copy().nlargest(20, "akquant_factor_score")
    else:
        selected = pd.DataFrame()
    return selected.copy()


def score_historical_professional_snapshot(scored: pd.DataFrame) -> pd.DataFrame:
    """在历史截面上重新计算 professional 标签，避免使用当前静态标签。"""

    if scored.empty:
        return scored.copy()
    work = scored.copy()
    for col in [
        "close",
        "amount",
        "avg_amount_20d",
        "rps20",
        "rps60",
        "momentum_20d",
        "momentum_60d",
        "volatility_20d",
        "drawdown_20d",
        "high_20d",
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "rsi14",
        "macd_dif",
        "macd_dea",
        "macd_bar",
        "prev_macd_bar",
        "risk_penalty",
    ]:
        if col in work.columns:
            work[col] = pd.to_numeric(work[col], errors="coerce")

    work["historical_professional_risk_flags"] = "无"
    work["historical_signal_types"] = ""
    work["historical_professional_score"] = 0.0
    work["historical_professional_level"] = "剔除"

    close_above_ma20 = work["close"] > work["ma20"]
    ma_bullish = (work["ma5"] > work["ma10"]) & (work["ma10"] > work["ma20"])
    ma_full_bullish = ma_bullish & (work["ma20"] > work["ma60"])
    macd_bullish = work["macd_dif"] > work["macd_dea"]
    macd_cross = (work["macd_dif"] > work["macd_dea"]) & (work.get("prev_macd_bar", 0) <= 0)
    macd_dead = work["macd_dif"] < work["macd_dea"]
    ma20_up = work["ma20_up"].fillna(False).astype(bool)
    close_ma20_ratio = work["close"] / work["ma20"].replace(0, pd.NA)

    trend = (
        ((work["rps20"] > 90) | (work["rps60"] > 90))
        & close_above_ma20
        & ma_bullish
        & (macd_bullish | macd_cross)
        & work["rsi14"].between(50, 78)
        & (work["momentum_20d"] < 45)
    )
    breakout = (
        (work["close"] >= work["high_20d"] * 0.97)
        & (work["amount"] > DEFAULT_MIN_AMOUNT)
        & (macd_bullish | macd_cross)
        & (close_ma20_ratio < 1.25)
        & (work["rsi14"] < 78)
    )
    pullback = (
        (work["rps60"] > 85)
        & close_ma20_ratio.between(0.97, 1.06)
        & ma20_up
        & work["rsi14"].between(45, 70)
        & (~macd_dead | (work["macd_bar"] >= work["prev_macd_bar"].fillna(work["macd_bar"])))
    )

    risk_items: list[list[str]] = []
    for _, row in work.iterrows():
        flags: list[str] = []
        if pd.to_numeric(row.get("avg_amount_20d"), errors="coerce") < DEFAULT_MIN_AMOUNT:
            flags.append("近20日平均成交额过低")
        if pd.to_numeric(row.get("close"), errors="coerce") < 3:
            flags.append("收盘价低于3元")
        if pd.to_numeric(row.get("close"), errors="coerce") < pd.to_numeric(row.get("ma60"), errors="coerce") and bool(
            pd.to_numeric(row.get("macd_dif"), errors="coerce") < pd.to_numeric(row.get("macd_dea"), errors="coerce")
        ):
            flags.append("跌破MA60且MACD空头")
        if pd.to_numeric(row.get("rsi14"), errors="coerce") > 85 and pd.to_numeric(row.get("momentum_20d"), errors="coerce") > 45:
            flags.append("RSI>85且20日涨幅>45%")
        if pd.to_numeric(row.get("risk_penalty"), errors="coerce") >= 24:
            flags.append("AKQ基础风险偏高")
        risk_items.append(flags)
    work["historical_professional_risk_flags"] = ["、".join(items) if items else "无" for items in risk_items]

    signal_score = pd.Series(0.0, index=work.index)
    signal_score = signal_score.mask(trend, 18)
    signal_score = signal_score.mask(breakout & (signal_score < 14), 14)
    signal_score = signal_score.mask(pullback & (signal_score < 20), 20)
    trend_score = (
        close_above_ma20.astype(float) * 5
        + ma_bullish.astype(float) * 7
        + ma20_up.astype(float) * 4
        + (macd_bullish | macd_cross).astype(float) * 4
    )
    rps_score = work[["rps20", "rps60"]].max(axis=1).fillna(0).clip(0, 100) / 100 * 20
    liquidity_score = minmax_score(work["avg_amount_20d"], True) * 0.10
    health_score = minmax_score(work["volatility_20d"], False) * 0.05 + minmax_score(work["drawdown_20d"], True) * 0.05
    structure_bonus = ma_full_bullish.astype(float) * 5
    risk_penalty = 0.0
    risk_penalty = risk_penalty + (work["momentum_20d"] > 45).astype(float) * 8
    risk_penalty = risk_penalty + (work["rsi14"] > 80).astype(float) * 8
    risk_penalty = risk_penalty + (close_ma20_ratio > 1.25).fillna(False).astype(float) * 8
    risk_penalty = risk_penalty + (work["historical_professional_risk_flags"] != "无").astype(float) * 18

    work["historical_professional_score"] = (
        5 + trend_score + rps_score + signal_score + liquidity_score + health_score + structure_bonus - risk_penalty
    ).clip(0, 100).round(3)
    work.loc[trend, "historical_signal_types"] = "Trend Momentum"
    work.loc[breakout, "historical_signal_types"] = work.loc[breakout, "historical_signal_types"].replace("", "Breakout Confirmation")
    work.loc[pullback, "historical_signal_types"] = work.loc[pullback, "historical_signal_types"].replace("", "Pullback Continuation")
    work.loc[work["historical_signal_types"] == "", "historical_signal_types"] = "未触发"

    major_risk = work["historical_professional_risk_flags"].str.contains("成交额过低|收盘价低于3元|RSI>85|基础风险偏高", na=False)
    work.loc[(work["historical_professional_score"] >= 75) & (~major_risk) & (trend | pullback), "historical_professional_level"] = "A 级重点观察"
    work.loc[(work["historical_professional_score"] >= 60) & (work["historical_professional_level"] == "剔除"), "historical_professional_level"] = "B 级普通观察"
    work.loc[(work["historical_professional_score"] >= 50) & (work["historical_professional_level"] == "剔除"), "historical_professional_level"] = "C 级备选观察"
    work.loc[major_risk, "historical_professional_level"] = "剔除"
    return work


def select_historical_professional_portfolio(scored: pd.DataFrame, strategy: str) -> pd.DataFrame:
    """基于历史重算 professional 标签选择组合。"""

    if scored.empty:
        return pd.DataFrame()
    akq = scored["akquant_factor_level"].fillna("").astype(str)
    professional = scored["historical_professional_level"].fillna("").astype(str)
    if strategy == "historical professional A Top10":
        return scored[professional == "A 级重点观察"].copy().nlargest(10, "historical_professional_score")
    if strategy == "AKQ-A 且 historical professional A/B":
        return scored[(akq == "AKQ-A") & professional.isin(PROFESSIONAL_AB_LEVELS)].copy().nlargest(20, "akquant_factor_score")
    if strategy == "AKQ-A 但 historical professional 剔除":
        return scored[(akq == "AKQ-A") & professional.str.contains("剔除", na=False)].copy().nlargest(20, "akquant_factor_score")
    if strategy == "AKQ-A Top20":
        return scored[akq == "AKQ-A"].copy().nlargest(20, "akquant_factor_score")
    return pd.DataFrame()


def calc_turnover(old_weights: dict[str, float], new_weights: dict[str, float]) -> float:
    """计算组合调仓换手率。"""

    codes = set(old_weights) | set(new_weights)
    return float(sum(abs(new_weights.get(code, 0.0) - old_weights.get(code, 0.0)) for code in codes))


def summarize_portfolio_curve(curve_df: pd.DataFrame, cost_bps: float) -> pd.DataFrame:
    """根据日净值曲线计算组合绩效指标。"""

    rows: list[dict[str, Any]] = []
    group_cols = []
    if "timing_policy" in curve_df.columns:
        group_cols.append("timing_policy")
    if "return_mode" in curve_df.columns:
        group_cols.append("return_mode")
    group_cols.append("strategy")
    for group_key, part in curve_df.groupby(group_cols):
        if not isinstance(group_key, tuple):
            group_key = (group_key,)
        group_values = dict(zip(group_cols, group_key))
        timing_policy = group_values.get("timing_policy", "no_timing")
        return_mode = group_values.get("return_mode", "clean")
        strategy = group_values["strategy"]
        one = part.sort_values("date").copy()
        returns = pd.to_numeric(one["daily_return"], errors="coerce").fillna(0.0)
        nav = pd.to_numeric(one["nav"], errors="coerce")
        if one.empty or nav.dropna().empty:
            continue
        max_drawdown = float((nav / nav.cummax() - 1).min())
        annualized_vol = float(returns.std(ddof=0) * math.sqrt(TRADING_DAYS_PER_YEAR)) if len(returns) else 0.0
        sharpe = float(returns.mean() / returns.std(ddof=0) * math.sqrt(TRADING_DAYS_PER_YEAR)) if returns.std(ddof=0) > 0 else 0.0
        rows.append(
            {
                "return_mode": return_mode,
                "timing_policy": timing_policy,
                "strategy": strategy,
                "start_date": str(one["date"].min()),
                "end_date": str(one["date"].max()),
                "trading_days": int(len(one)),
                "final_nav": round(float(nav.iloc[-1]), 6),
                "cumulative_return_pct": round(float((nav.iloc[-1] - 1) * 100), 4),
                "max_drawdown_pct": round(max_drawdown * 100, 4),
                "win_rate_pct": round(float((returns > 0).mean() * 100), 4) if len(returns) else pd.NA,
                "daily_mean_return_pct": round(float(returns.mean() * 100), 4) if len(returns) else pd.NA,
                "daily_volatility_pct": round(annualized_vol * 100, 4),
                "sharpe": round(sharpe, 4),
                "total_turnover": round(float(pd.to_numeric(one["turnover"], errors="coerce").fillna(0).sum()), 4),
                "average_rebalance_turnover": round(
                    float(pd.to_numeric(one.loc[one["is_rebalance"], "turnover"], errors="coerce").fillna(0).mean()), 4
                )
                if bool(one["is_rebalance"].any())
                else 0.0,
                "rebalance_count": int(one["is_rebalance"].sum()),
                "average_holdings": round(float(pd.to_numeric(one["holdings_count"], errors="coerce").mean()), 2),
                "empty_days": int((pd.to_numeric(one.get("exposure", pd.Series(1.0, index=one.index)), errors="coerce").fillna(1.0) == 0).sum()),
                "half_exposure_days": int((pd.to_numeric(one.get("exposure", pd.Series(1.0, index=one.index)), errors="coerce").fillna(1.0) == 0.5).sum()),
                "average_exposure": round(
                    float(pd.to_numeric(one.get("exposure", pd.Series(1.0, index=one.index)), errors="coerce").fillna(1.0).mean()),
                    4,
                ),
                "low_holdings_days": int(one["low_holdings"].fillna(False).astype(bool).sum()) if "low_holdings" in one.columns else 0,
                "low_holdings_rebalance_count": int(one.loc[one["is_rebalance"], "low_holdings"].fillna(False).astype(bool).sum())
                if "low_holdings" in one.columns and bool(one["is_rebalance"].any())
                else 0,
                "main_conclusion_eligible": bool(
                    ("low_holdings" not in one.columns)
                    or not one.loc[one["is_rebalance"], "low_holdings"].fillna(False).astype(bool).any()
                ),
                "cost_bps": float(cost_bps),
            }
        )
    return pd.DataFrame(rows)


def calc_portfolio_backtest(
    price_df: pd.DataFrame,
    professional_df: pd.DataFrame,
    step: int = 5,
    min_history_days: int = 60,
    cost_bps: float = 10.0,
    min_amount: float = DEFAULT_MIN_AMOUNT,
    max_daily_return: float = 0.3,
    keep_abnormal: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """把 AKQ 滚动截面升级为等权组合回测，不接任何交易接口。"""

    feature_df = prepare_rolling_feature_frame(price_df)
    trading_dates = sorted(feature_df["date"].dropna().unique())
    if len(trading_dates) <= min_history_days + 1:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {"snapshot_count": 0, "filter_stats": {}}

    rebalance_dates = list(trading_dates[min_history_days:: max(step, 1)])
    return_pivot = build_daily_return_map(price_df)
    price_lookup = build_price_lookup(price_df)
    strategies = [
        "AKQ-A Top10",
        "AKQ-A Top20",
        "AKQ-A 且 professional A/B",
        "professional A Top10",
        "AKQ-A 但 professional 剔除",
    ]
    holdings_by_date: dict[pd.Timestamp, dict[str, list[str]]] = {}
    filter_totals = {"input": 0, "st": 0, "low_amount": 0, "bad_price": 0, "limit_up": 0, "output": 0}

    for snapshot_date in rebalance_dates:
        snapshot = feature_df[feature_df["date"] == snapshot_date].copy()
        scored = score_one_snapshot(snapshot, pd.Timestamp(snapshot_date))
        if scored.empty:
            continue
        scored = attach_static_professional_labels(scored, professional_df)
        tradable, stats = tradable_filter(scored, min_amount=min_amount)
        for key in filter_totals:
            filter_totals[key] += int(stats.get(key, 0))
        strategy_holdings: dict[str, list[str]] = {}
        for strategy in strategies:
            selected = select_portfolio(tradable, strategy)
            strategy_holdings[strategy] = selected["stock_code"].map(normalize_code).dropna().tolist()
        holdings_by_date[pd.Timestamp(snapshot_date)] = strategy_holdings

    if not holdings_by_date:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {"snapshot_count": 0, "filter_stats": filter_totals}

    first_date = min(holdings_by_date)
    backtest_dates = [pd.Timestamp(date) for date in trading_dates if pd.Timestamp(date) >= first_date]
    cost_rate = max(float(cost_bps), 0.0) / 10000.0
    abnormal_threshold = abs(float(max_daily_return))
    curve_rows: list[dict[str, Any]] = []
    audit_rows: list[dict[str, Any]] = []

    for strategy in strategies:
        nav_raw = 1.0
        nav_clean = 1.0
        old_weights: dict[str, float] = {}
        current_holdings: list[str] = []
        for current_date in backtest_dates:
            raw_stock_returns: list[float] = []
            clean_stock_returns: list[float] = []
            if current_holdings and current_date in return_pivot.index:
                for code in current_holdings:
                    stock_return = pd.to_numeric(return_pivot.at[current_date, code], errors="coerce") if code in return_pivot.columns else pd.NA
                    missing_return = pd.isna(stock_return)
                    stock_return_float = 0.0 if missing_return else float(stock_return)
                    abnormal = bool(abs(stock_return_float) > abnormal_threshold) if not missing_return else False
                    prev_close = pd.NA
                    close = pd.NA
                    if (current_date, code) in price_lookup.index:
                        prev_close = price_lookup.loc[(current_date, code), "prev_close_for_return"]
                        close = price_lookup.loc[(current_date, code), "close"]
                    raw_stock_returns.append(stock_return_float)
                    if keep_abnormal or not abnormal:
                        clean_stock_returns.append(stock_return_float)
                    audit_rows.append(
                        {
                            "strategy": strategy,
                            "date": current_date.date().isoformat(),
                            "stock_code": code,
                            "prev_close": round(float(prev_close), 6) if pd.notna(prev_close) else pd.NA,
                            "close": round(float(close), 6) if pd.notna(close) else pd.NA,
                            "daily_return": round(stock_return_float, 8),
                            "daily_return_pct": round(stock_return_float * 100, 4),
                            "abnormal_return": abnormal,
                            "missing_return": bool(missing_return),
                            "included_in_clean": bool(keep_abnormal or not abnormal),
                            "max_daily_return": abnormal_threshold,
                        }
                    )

            raw_holding_return = float(sum(raw_stock_returns) / len(raw_stock_returns)) if raw_stock_returns else 0.0
            clean_holding_return = float(sum(clean_stock_returns) / len(clean_stock_returns)) if clean_stock_returns else 0.0

            is_rebalance = current_date in holdings_by_date
            turnover = 0.0
            if is_rebalance:
                new_holdings = holdings_by_date[current_date].get(strategy, [])
                new_weight = 1.0 / len(new_holdings) if new_holdings else 0.0
                new_weights = {code: new_weight for code in new_holdings}
                turnover = calc_turnover(old_weights, new_weights)
                old_weights = new_weights
                current_holdings = new_holdings

            low_holdings = bool(len(current_holdings) < 5)
            raw_daily_return = raw_holding_return - turnover * cost_rate
            clean_daily_return = clean_holding_return - turnover * cost_rate
            nav_raw *= max(0.0, 1.0 + raw_daily_return)
            nav_clean *= max(0.0, 1.0 + clean_daily_return)
            for return_mode, nav, daily_return, holding_return in [
                ("raw", nav_raw, raw_daily_return, raw_holding_return),
                ("clean", nav_clean, clean_daily_return, clean_holding_return),
            ]:
                curve_rows.append(
                    {
                        "return_mode": return_mode,
                        "strategy": strategy,
                        "date": current_date.date().isoformat(),
                        "nav": round(nav, 8),
                        "daily_return": round(float(daily_return), 8),
                        "holding_return": round(float(holding_return), 8),
                        "turnover": round(float(turnover), 6),
                        "holdings_count": int(len(current_holdings)),
                        "low_holdings": low_holdings,
                        "raw_stock_count": int(len(raw_stock_returns)),
                        "clean_stock_count": int(len(clean_stock_returns)),
                        "excluded_abnormal_count": int(len(raw_stock_returns) - len(clean_stock_returns)),
                        "is_rebalance": bool(is_rebalance),
                        "cost_bps": float(cost_bps),
                    }
                )

    curve_df = pd.DataFrame(curve_rows)
    audit_df = pd.DataFrame(audit_rows)
    summary_df = summarize_portfolio_curve(curve_df, cost_bps=cost_bps) if not curve_df.empty else pd.DataFrame()
    abnormal_count = int(audit_df["abnormal_return"].fillna(False).astype(bool).sum()) if not audit_df.empty else 0
    meta = {
        "snapshot_count": int(len(holdings_by_date)),
        "rebalance_date_min": min(holdings_by_date).date().isoformat(),
        "rebalance_date_max": max(holdings_by_date).date().isoformat(),
        "filter_stats": filter_totals,
        "strategy_count": len(strategies),
        "audit_rows": int(len(audit_df)),
        "abnormal_return_count": abnormal_count,
        "max_daily_return": abnormal_threshold,
        "keep_abnormal": bool(keep_abnormal),
    }
    return curve_df, summary_df, audit_df, meta


def simulate_holdings_backtest(
    holdings_by_date: dict[pd.Timestamp, dict[str, list[str]]],
    price_df: pd.DataFrame,
    trading_dates: list[Any],
    strategies: list[str],
    cost_bps: float,
    max_daily_return: float,
    keep_abnormal: bool,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """基于给定调仓持仓表模拟组合净值，并生成持仓收益审计。"""

    if not holdings_by_date:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {"snapshot_count": 0}
    return_pivot = build_daily_return_map(price_df)
    price_lookup = build_price_lookup(price_df)
    first_date = min(holdings_by_date)
    backtest_dates = [pd.Timestamp(date) for date in trading_dates if pd.Timestamp(date) >= first_date]
    cost_rate = max(float(cost_bps), 0.0) / 10000.0
    abnormal_threshold = abs(float(max_daily_return))
    curve_rows: list[dict[str, Any]] = []
    audit_rows: list[dict[str, Any]] = []

    for strategy in strategies:
        nav_raw = 1.0
        nav_clean = 1.0
        old_weights: dict[str, float] = {}
        current_holdings: list[str] = []
        for current_date in backtest_dates:
            raw_stock_returns: list[float] = []
            clean_stock_returns: list[float] = []
            if current_holdings and current_date in return_pivot.index:
                for code in current_holdings:
                    stock_return = pd.to_numeric(return_pivot.at[current_date, code], errors="coerce") if code in return_pivot.columns else pd.NA
                    missing_return = pd.isna(stock_return)
                    stock_return_float = 0.0 if missing_return else float(stock_return)
                    abnormal = bool(abs(stock_return_float) > abnormal_threshold) if not missing_return else False
                    prev_close = pd.NA
                    close = pd.NA
                    if (current_date, code) in price_lookup.index:
                        prev_close = price_lookup.loc[(current_date, code), "prev_close_for_return"]
                        close = price_lookup.loc[(current_date, code), "close"]
                    raw_stock_returns.append(stock_return_float)
                    if keep_abnormal or not abnormal:
                        clean_stock_returns.append(stock_return_float)
                    audit_rows.append(
                        {
                            "record_type": "holding_audit",
                            "strategy": strategy,
                            "date": current_date.date().isoformat(),
                            "stock_code": code,
                            "prev_close": round(float(prev_close), 6) if pd.notna(prev_close) else pd.NA,
                            "close": round(float(close), 6) if pd.notna(close) else pd.NA,
                            "daily_return": round(stock_return_float, 8),
                            "daily_return_pct": round(stock_return_float * 100, 4),
                            "abnormal_return": abnormal,
                            "missing_return": bool(missing_return),
                            "included_in_clean": bool(keep_abnormal or not abnormal),
                            "max_daily_return": abnormal_threshold,
                        }
                    )

            raw_holding_return = float(sum(raw_stock_returns) / len(raw_stock_returns)) if raw_stock_returns else 0.0
            clean_holding_return = float(sum(clean_stock_returns) / len(clean_stock_returns)) if clean_stock_returns else 0.0
            is_rebalance = current_date in holdings_by_date
            turnover = 0.0
            if is_rebalance:
                new_holdings = holdings_by_date[current_date].get(strategy, [])
                new_weight = 1.0 / len(new_holdings) if new_holdings else 0.0
                new_weights = {code: new_weight for code in new_holdings}
                turnover = calc_turnover(old_weights, new_weights)
                old_weights = new_weights
                current_holdings = new_holdings

            low_holdings = bool(len(current_holdings) < 5)
            raw_daily_return = raw_holding_return - turnover * cost_rate
            clean_daily_return = clean_holding_return - turnover * cost_rate
            nav_raw *= max(0.0, 1.0 + raw_daily_return)
            nav_clean *= max(0.0, 1.0 + clean_daily_return)
            for return_mode, nav, daily_return, holding_return in [
                ("raw", nav_raw, raw_daily_return, raw_holding_return),
                ("clean", nav_clean, clean_daily_return, clean_holding_return),
            ]:
                curve_rows.append(
                    {
                        "record_type": "curve",
                        "return_mode": return_mode,
                        "strategy": strategy,
                        "date": current_date.date().isoformat(),
                        "nav": round(nav, 8),
                        "daily_return": round(float(daily_return), 8),
                        "holding_return": round(float(holding_return), 8),
                        "turnover": round(float(turnover), 6),
                        "holdings_count": int(len(current_holdings)),
                        "low_holdings": low_holdings,
                        "raw_stock_count": int(len(raw_stock_returns)),
                        "clean_stock_count": int(len(clean_stock_returns)),
                        "excluded_abnormal_count": int(len(raw_stock_returns) - len(clean_stock_returns)),
                        "is_rebalance": bool(is_rebalance),
                        "cost_bps": float(cost_bps),
                    }
                )

    curve_df = pd.DataFrame(curve_rows)
    audit_df = pd.DataFrame(audit_rows)
    summary_df = summarize_portfolio_curve(curve_df, cost_bps=cost_bps) if not curve_df.empty else pd.DataFrame()
    meta = {
        "snapshot_count": int(len(holdings_by_date)),
        "rebalance_date_min": min(holdings_by_date).date().isoformat(),
        "rebalance_date_max": max(holdings_by_date).date().isoformat(),
        "audit_rows": int(len(audit_df)),
        "abnormal_return_count": int(audit_df["abnormal_return"].fillna(False).astype(bool).sum()) if not audit_df.empty else 0,
        "max_daily_return": abnormal_threshold,
        "keep_abnormal": bool(keep_abnormal),
    }
    return curve_df, summary_df, audit_df, meta


def simulate_holdings_timing_backtest(
    holdings_by_date: dict[pd.Timestamp, dict[str, list[str]]],
    price_df: pd.DataFrame,
    trading_dates: list[Any],
    strategies: list[str],
    market_timing_df: pd.DataFrame,
    cost_bps: float,
    max_daily_return: float,
    keep_abnormal: bool,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """在同一持仓池上对比不择时、risk_on 才开仓和 risk_off 半仓。"""

    if not holdings_by_date:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {"snapshot_count": 0}
    return_pivot = build_daily_return_map(price_df)
    price_lookup = build_price_lookup(price_df)
    timing_map = {
        pd.Timestamp(row["date"]): str(row["market_regime"])
        for _, row in market_timing_df.iterrows()
        if pd.notna(row.get("date"))
    }
    first_date = min(holdings_by_date)
    backtest_dates = [pd.Timestamp(date) for date in trading_dates if pd.Timestamp(date) >= first_date]
    cost_rate = max(float(cost_bps), 0.0) / 10000.0
    abnormal_threshold = abs(float(max_daily_return))
    timing_policies = {
        "no_timing": "不择时原始结果",
        "risk_on_only": "risk_on 才开仓",
        "risk_off_half": "risk_off 半仓",
    }
    curve_rows: list[dict[str, Any]] = []
    audit_rows: list[dict[str, Any]] = []

    for timing_policy in timing_policies:
        for strategy in strategies:
            nav_raw = 1.0
            nav_clean = 1.0
            old_weights: dict[str, float] = {}
            current_holdings: list[str] = []
            for current_date in backtest_dates:
                market_regime = timing_map.get(current_date, "risk_off")
                if timing_policy == "risk_on_only":
                    exposure = 1.0 if market_regime == "risk_on" else 0.0
                elif timing_policy == "risk_off_half":
                    exposure = 1.0 if market_regime == "risk_on" else 0.5
                else:
                    exposure = 1.0

                raw_stock_returns: list[float] = []
                clean_stock_returns: list[float] = []
                if current_holdings and current_date in return_pivot.index:
                    for code in current_holdings:
                        stock_return = pd.to_numeric(return_pivot.at[current_date, code], errors="coerce") if code in return_pivot.columns else pd.NA
                        missing_return = pd.isna(stock_return)
                        stock_return_float = 0.0 if missing_return else float(stock_return)
                        abnormal = bool(abs(stock_return_float) > abnormal_threshold) if not missing_return else False
                        prev_close = pd.NA
                        close = pd.NA
                        if (current_date, code) in price_lookup.index:
                            prev_close = price_lookup.loc[(current_date, code), "prev_close_for_return"]
                            close = price_lookup.loc[(current_date, code), "close"]
                        raw_stock_returns.append(stock_return_float)
                        if keep_abnormal or not abnormal:
                            clean_stock_returns.append(stock_return_float)
                        audit_rows.append(
                            {
                                "record_type": "holding_audit",
                                "timing_policy": timing_policy,
                                "timing_policy_name": timing_policies[timing_policy],
                                "market_regime": market_regime,
                                "exposure": exposure,
                                "strategy": strategy,
                                "date": current_date.date().isoformat(),
                                "stock_code": code,
                                "prev_close": round(float(prev_close), 6) if pd.notna(prev_close) else pd.NA,
                                "close": round(float(close), 6) if pd.notna(close) else pd.NA,
                                "daily_return": round(stock_return_float, 8),
                                "daily_return_pct": round(stock_return_float * 100, 4),
                                "abnormal_return": abnormal,
                                "missing_return": bool(missing_return),
                                "included_in_clean": bool(keep_abnormal or not abnormal),
                                "max_daily_return": abnormal_threshold,
                            }
                        )

                raw_holding_return = float(sum(raw_stock_returns) / len(raw_stock_returns)) if raw_stock_returns else 0.0
                clean_holding_return = float(sum(clean_stock_returns) / len(clean_stock_returns)) if clean_stock_returns else 0.0
                is_rebalance = current_date in holdings_by_date
                turnover = 0.0
                if is_rebalance:
                    if timing_policy == "risk_on_only" and market_regime != "risk_on":
                        new_holdings = []
                    else:
                        new_holdings = holdings_by_date[current_date].get(strategy, [])
                    new_weight = exposure / len(new_holdings) if new_holdings else 0.0
                    new_weights = {code: new_weight for code in new_holdings}
                    turnover = calc_turnover(old_weights, new_weights)
                    old_weights = new_weights
                    current_holdings = new_holdings

                low_holdings = bool(len(current_holdings) < 5)
                raw_daily_return = raw_holding_return * exposure - turnover * cost_rate
                clean_daily_return = clean_holding_return * exposure - turnover * cost_rate
                nav_raw *= max(0.0, 1.0 + raw_daily_return)
                nav_clean *= max(0.0, 1.0 + clean_daily_return)
                for return_mode, nav, daily_return, holding_return in [
                    ("raw", nav_raw, raw_daily_return, raw_holding_return),
                    ("clean", nav_clean, clean_daily_return, clean_holding_return),
                ]:
                    curve_rows.append(
                        {
                            "record_type": "curve",
                            "timing_policy": timing_policy,
                            "timing_policy_name": timing_policies[timing_policy],
                            "return_mode": return_mode,
                            "market_regime": market_regime,
                            "exposure": exposure,
                            "strategy": strategy,
                            "date": current_date.date().isoformat(),
                            "nav": round(nav, 8),
                            "daily_return": round(float(daily_return), 8),
                            "holding_return": round(float(holding_return), 8),
                            "turnover": round(float(turnover), 6),
                            "holdings_count": int(len(current_holdings)),
                            "low_holdings": low_holdings,
                            "raw_stock_count": int(len(raw_stock_returns)),
                            "clean_stock_count": int(len(clean_stock_returns)),
                            "excluded_abnormal_count": int(len(raw_stock_returns) - len(clean_stock_returns)),
                            "is_rebalance": bool(is_rebalance),
                            "cost_bps": float(cost_bps),
                        }
                    )

    curve_df = pd.DataFrame(curve_rows)
    audit_df = pd.DataFrame(audit_rows)
    summary_df = summarize_portfolio_curve(curve_df, cost_bps=cost_bps) if not curve_df.empty else pd.DataFrame()
    meta = {
        "snapshot_count": int(len(holdings_by_date)),
        "rebalance_date_min": min(holdings_by_date).date().isoformat(),
        "rebalance_date_max": max(holdings_by_date).date().isoformat(),
        "audit_rows": int(len(audit_df)),
        "abnormal_return_count": int(audit_df["abnormal_return"].fillna(False).astype(bool).sum()) if not audit_df.empty else 0,
        "max_daily_return": abnormal_threshold,
        "keep_abnormal": bool(keep_abnormal),
        "timing_policies": timing_policies,
    }
    return curve_df, summary_df, audit_df, meta


def calc_historical_professional_akq_backtest(
    price_df: pd.DataFrame,
    step: int = 5,
    min_history_days: int = 60,
    cost_bps: float = 10.0,
    min_amount: float = DEFAULT_MIN_AMOUNT,
    max_daily_return: float = 0.3,
    keep_abnormal: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """每个历史截面重算 professional 标签，并与 AKQ 分层交叉回测。"""

    feature_df = prepare_rolling_feature_frame(price_df)
    trading_dates = sorted(feature_df["date"].dropna().unique())
    if len(trading_dates) <= min_history_days + 1:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {"snapshot_count": 0, "filter_stats": {}}

    rebalance_dates = list(trading_dates[min_history_days:: max(step, 1)])
    strategies = [
        "historical professional A Top10",
        "AKQ-A 且 historical professional A/B",
        "AKQ-A 但 historical professional 剔除",
        "AKQ-A Top20",
    ]
    holdings_by_date: dict[pd.Timestamp, dict[str, list[str]]] = {}
    snapshot_rows: list[pd.DataFrame] = []
    filter_totals = {"input": 0, "st": 0, "low_amount": 0, "bad_price": 0, "limit_up": 0, "output": 0}

    for snapshot_date in rebalance_dates:
        snapshot = feature_df[feature_df["date"] == snapshot_date].copy()
        scored = score_one_snapshot(snapshot, pd.Timestamp(snapshot_date))
        if scored.empty:
            continue
        scored = score_historical_professional_snapshot(scored)
        tradable, stats = tradable_filter(scored, min_amount=min_amount)
        for key in filter_totals:
            filter_totals[key] += int(stats.get(key, 0))
        strategy_holdings: dict[str, list[str]] = {}
        for strategy in strategies:
            selected = select_historical_professional_portfolio(tradable, strategy)
            strategy_holdings[strategy] = selected["stock_code"].map(normalize_code).dropna().tolist()
        holdings_by_date[pd.Timestamp(snapshot_date)] = strategy_holdings
        keep_cols = [
            "stock_code",
            "signal_date",
            "akquant_factor_score",
            "akquant_factor_level",
            "historical_professional_score",
            "historical_professional_level",
            "historical_professional_risk_flags",
            "historical_signal_types",
        ]
        snapshot_rows.append(scored[[col for col in keep_cols if col in scored.columns]].copy())

    if not holdings_by_date:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {"snapshot_count": 0, "filter_stats": filter_totals}

    curve_df, summary_df, audit_df, sim_meta = simulate_holdings_backtest(
        holdings_by_date=holdings_by_date,
        price_df=price_df,
        trading_dates=trading_dates,
        strategies=strategies,
        cost_bps=cost_bps,
        max_daily_return=max_daily_return,
        keep_abnormal=keep_abnormal,
    )
    snapshot_detail_df = pd.concat(snapshot_rows, ignore_index=True, sort=False) if snapshot_rows else pd.DataFrame()
    sim_meta.update(
        {
            "filter_stats": filter_totals,
            "strategy_count": len(strategies),
            "snapshot_detail_rows": int(len(snapshot_detail_df)),
        }
    )
    return curve_df, summary_df, audit_df, snapshot_detail_df, sim_meta


def calc_historical_professional_akq_timing_backtest(
    price_df: pd.DataFrame,
    step: int = 5,
    min_history_days: int = 60,
    cost_bps: float = 10.0,
    min_amount: float = DEFAULT_MIN_AMOUNT,
    max_daily_return: float = 0.3,
    keep_abnormal: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """在 historical professional + AKQ 组合上增加市场择时过滤。"""

    feature_df = prepare_rolling_feature_frame(price_df)
    market_timing_df = build_market_timing_frame(price_df)
    trading_dates = sorted(feature_df["date"].dropna().unique())
    if len(trading_dates) <= min_history_days + 1:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), market_timing_df, {"snapshot_count": 0, "filter_stats": {}}

    rebalance_dates = list(trading_dates[min_history_days:: max(step, 1)])
    strategies = [
        "historical professional A Top10",
        "AKQ-A 且 historical professional A/B",
        "AKQ-A 但 historical professional 剔除",
        "AKQ-A Top20",
    ]
    holdings_by_date: dict[pd.Timestamp, dict[str, list[str]]] = {}
    snapshot_rows: list[pd.DataFrame] = []
    filter_totals = {"input": 0, "st": 0, "low_amount": 0, "bad_price": 0, "limit_up": 0, "output": 0}

    for snapshot_date in rebalance_dates:
        snapshot = feature_df[feature_df["date"] == snapshot_date].copy()
        scored = score_one_snapshot(snapshot, pd.Timestamp(snapshot_date))
        if scored.empty:
            continue
        scored = score_historical_professional_snapshot(scored)
        tradable, stats = tradable_filter(scored, min_amount=min_amount)
        for key in filter_totals:
            filter_totals[key] += int(stats.get(key, 0))
        strategy_holdings: dict[str, list[str]] = {}
        for strategy in strategies:
            selected = select_historical_professional_portfolio(tradable, strategy)
            strategy_holdings[strategy] = selected["stock_code"].map(normalize_code).dropna().tolist()
        holdings_by_date[pd.Timestamp(snapshot_date)] = strategy_holdings
        keep_cols = [
            "stock_code",
            "signal_date",
            "akquant_factor_score",
            "akquant_factor_level",
            "historical_professional_score",
            "historical_professional_level",
            "historical_professional_risk_flags",
            "historical_signal_types",
        ]
        snapshot_rows.append(scored[[col for col in keep_cols if col in scored.columns]].copy())

    if not holdings_by_date:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), market_timing_df, {"snapshot_count": 0, "filter_stats": filter_totals}

    curve_df, summary_df, audit_df, sim_meta = simulate_holdings_timing_backtest(
        holdings_by_date=holdings_by_date,
        price_df=price_df,
        trading_dates=trading_dates,
        strategies=strategies,
        market_timing_df=market_timing_df,
        cost_bps=cost_bps,
        max_daily_return=max_daily_return,
        keep_abnormal=keep_abnormal,
    )
    snapshot_detail_df = pd.concat(snapshot_rows, ignore_index=True, sort=False) if snapshot_rows else pd.DataFrame()
    sim_meta.update(
        {
            "filter_stats": filter_totals,
            "strategy_count": len(strategies),
            "snapshot_detail_rows": int(len(snapshot_detail_df)),
            "market_timing_rows": int(len(market_timing_df)),
            "risk_on_days": int((market_timing_df["market_regime"] == "risk_on").sum()) if not market_timing_df.empty else 0,
            "risk_off_days": int((market_timing_df["market_regime"] == "risk_off").sum()) if not market_timing_df.empty else 0,
        }
    )
    return curve_df, summary_df, audit_df, snapshot_detail_df, market_timing_df, sim_meta


def write_outputs(detail_df: pd.DataFrame, summary_df: pd.DataFrame, status: dict[str, Any]) -> None:
    """写出 CSV、JSON 和 Markdown 报告。"""

    summary_df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
    OUT_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# AKQuant 因子未来收益验证报告",
        "",
        f"- 生成时间：{status['generated_at']}",
        f"- 输入因子文件：`{FACTOR_SCORES_CSV}`",
        f"- 输入行情缓存：`{PRICE_CACHE_CSV}`",
        f"- 输入专业信号：`{PROFESSIONAL_SIGNALS_CSV}`",
        f"- 输出 CSV：`{OUT_CSV}`",
        f"- 因子样本数：{status.get('factor_rows', 0)}",
        f"- 可计算入场样本数：{status.get('detail_rows', 0)}",
        f"- 因子信号日期范围：{status.get('signal_date_min') or '未知'} ~ {status.get('signal_date_max') or '未知'}",
        f"- 行情缓存日期范围：{status.get('price_date_min') or '未知'} ~ {status.get('price_date_max') or '未知'}",
        "",
        "> 本报告仅用于历史统计和因子验证，不构成投资建议，不做自动交易，不做实盘下单。",
        "",
    ]

    if not status.get("has_any_future_sample"):
        lines.extend(
            [
                "## 一、未来数据状态",
                "",
                "当前没有可用于未来收益验证的后续行情样本。",
                "",
                "这不是脚本错误：如果 AKQuant 因子截面日已经接近或等于缓存最新交易日，就无法计算真实未来 1/3/5/10/20 日收益。本脚本不会伪造未来数据。",
                "",
            ]
        )
    else:
        lines.extend(["## 一、未来数据状态", ""])
        for horizon in HORIZONS:
            col = f"return_{horizon}d"
            valid_count = int(pd.to_numeric(detail_df.get(col, pd.Series(dtype=float)), errors="coerce").notna().sum())
            lines.append(f"- 未来 {horizon} 日可验证样本数：{valid_count}")
        lines.append("")

    lines.extend(["## 二、按 AKQ 分层统计", ""])
    for level in ["AKQ-A", "AKQ-B", "AKQ-C", "AKQ-R"]:
        lines.append(f"### {level}")
        part = summary_df[(summary_df["group_type"] == "akquant_level") & (summary_df["group_name"] == level)]
        if part.empty:
            lines.append("- 无样本。")
            lines.append("")
            continue
        for _, row in part.iterrows():
            if int(row["sample_count"]) == 0:
                lines.append(f"- 未来 {int(row['horizon_days'])} 日：暂无未来数据，候选 {int(row['total_candidates'])}，缺失 {int(row['missing_future_count'])}")
            else:
                lines.append(
                    f"- 未来 {int(row['horizon_days'])} 日：样本 {int(row['sample_count'])}/{int(row['total_candidates'])}，"
                    f"胜率 {float(row['win_rate']):.2f}%｜平均 {float(row['average_return']):.2f}%｜"
                    f"中位数 {float(row['median_return']):.2f}%｜最大亏损 {float(row['max_loss']):.2f}%｜"
                    f"异常收益过滤 {int(row.get('abnormal_return_count', 0))}"
                )
        lines.append("")

    lines.extend(["## 三、交叉组合统计", ""])
    for name in ["AKQ-A 且 professional A/B", "AKQ-A 但 professional 剔除", "professional A 但 AKQ 非 A"]:
        lines.append(f"### {name}")
        part = summary_df[(summary_df["group_type"] == "cross_combo") & (summary_df["group_name"] == name)]
        for _, row in part.iterrows():
            if int(row["sample_count"]) == 0:
                lines.append(f"- 未来 {int(row['horizon_days'])} 日：暂无未来数据，候选 {int(row['total_candidates'])}")
            else:
                lines.append(
                    f"- 未来 {int(row['horizon_days'])} 日：样本 {int(row['sample_count'])}/{int(row['total_candidates'])}，"
                    f"胜率 {float(row['win_rate']):.2f}%｜平均 {float(row['average_return']):.2f}%｜"
                    f"中位数 {float(row['median_return']):.2f}%｜最大亏损 {float(row['max_loss']):.2f}%｜"
                    f"异常收益过滤 {int(row.get('abnormal_return_count', 0))}"
                )
        lines.append("")

    lines.extend(["## 四、哪个组合后续表现最好", ""])
    best = status.get("best_combo") or {}
    if best.get("available"):
        lines.append(
            f"- 当前已有未来数据下，表现最好组合：{best.get('group_name')}，"
            f"比较 horizon：{best.get('horizon_days')} 日，平均收益 {float(best.get('average_return')):.2f}%，"
            f"胜率 {float(best.get('win_rate')):.2f}%，样本数 {int(best.get('sample_count'))}。"
        )
        lines.append(f"- 选择规则：{best.get('selection_rule')}")
    else:
        lines.append(f"- 暂无法判断：{best.get('reason') or '没有可用未来数据。'}")
    lines.append("")

    lines.extend(
        [
            "## 五、重要说明",
            "",
            "- 本脚本使用每只股票 `akquant_factor_scores.csv` 中的 `latest_date` 作为因子信号日。",
            "- 只有行情缓存中真实存在信号日之后第 N 个交易日时，才计算未来 N 日收益。",
            "- 如果没有未来行情，本脚本会保留空值并在报告中说明，不会伪造未来数据。",
            f"- 为避免未复权价格或缓存异常跳变污染统计，未来收益低于 {MIN_VALID_FORWARD_RETURN:.0f}% 或高于 {MAX_VALID_FORWARD_RETURN:.0f}% 的样本会标记为异常并从收益统计中剔除。",
            "- 这是 AKQuant 因子研究层的独立验证，不接入日报主流程，不替代专业信号引擎。",
            "- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。",
            "- 不构成投资建议，不做自动交易，不做实盘下单，不调用真实账户。",
        ]
    )
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")


def write_rolling_outputs(detail_df: pd.DataFrame, summary_df: pd.DataFrame, status: dict[str, Any]) -> None:
    """写出历史滚动回放统计。"""

    summary_df.to_csv(ROLLING_OUT_CSV, index=False, encoding="utf-8-sig")
    ROLLING_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# AKQuant 因子历史滚动回放验证报告",
        "",
        f"- 生成时间：{status['generated_at']}",
        f"- 输入行情缓存：`{PRICE_CACHE_CSV}`",
        f"- 输入专业信号：`{PROFESSIONAL_SIGNALS_CSV}`",
        f"- 输出 CSV：`{ROLLING_OUT_CSV}`",
        f"- 滚动截面间隔：每 {status.get('step', 5)} 个交易日",
        f"- 最少历史交易日：{status.get('min_history_days', 60)}",
        f"- 使用截面数：{status.get('snapshot_count', 0)}",
        f"- 明细样本行数：{status.get('detail_rows', 0)}",
        f"- 截面日期范围：{status.get('snapshot_date_min') or '未知'} ~ {status.get('snapshot_date_max') or '未知'}",
        f"- 行情缓存日期范围：{status.get('price_date_min') or '未知'} ~ {status.get('price_date_max') or '未知'}",
        "",
        "> 本报告仅用于历史统计和因子验证，不构成投资建议，不做自动交易，不做实盘下单。",
        "",
        "## 一、无未来函数说明",
        "",
        "- 每个历史截面只使用该截面日期及之前的行情计算 AKQ 因子分层。",
        "- 未来 1/3/5/10/20 日收益只在截面之后真实存在对应交易日时计算。",
        "- 没有未来行情的数据保留为空，不伪造未来数据。",
        f"- 为避免未复权价格或缓存异常跳变污染统计，未来收益低于 {MIN_VALID_FORWARD_RETURN:.0f}% 或高于 {MAX_VALID_FORWARD_RETURN:.0f}% 的样本会标记为异常并从收益统计中剔除。",
        "- 交叉组合使用当前 `professional_signals.csv` 的 professional 标签做静态切片，仅用于观察当前专业标签与历史 AKQ 因子的关系，不等同于历史可交易专业信号。",
        "",
    ]

    if summary_df.empty:
        lines.extend(
            [
                "## 二、统计结果",
                "",
                "未生成有效滚动统计。可能原因：行情缓存不足、截面日期不足或字段缺失。",
                "",
            ]
        )
    else:
        lines.extend(["## 二、按 AKQ 分层统计", ""])
        for level in ["AKQ-A", "AKQ-B", "AKQ-C", "AKQ-R"]:
            lines.append(f"### {level}")
            part = summary_df[(summary_df["group_type"] == "akquant_level") & (summary_df["group_name"] == level)]
            if part.empty:
                lines.append("- 无样本。")
                lines.append("")
                continue
            for _, row in part.iterrows():
                if int(row["sample_count"]) == 0:
                    lines.append(f"- 未来 {int(row['horizon_days'])} 日：暂无未来数据，候选 {int(row['total_candidates'])}")
                else:
                    lines.append(
                        f"- 未来 {int(row['horizon_days'])} 日：样本 {int(row['sample_count'])}/{int(row['total_candidates'])}，"
                        f"胜率 {float(row['win_rate']):.2f}%｜平均 {float(row['average_return']):.2f}%｜"
                        f"中位数 {float(row['median_return']):.2f}%｜最大亏损 {float(row['max_loss']):.2f}%｜"
                        f"异常收益过滤 {int(row.get('abnormal_return_count', 0))}"
                    )
            lines.append("")

        lines.extend(["## 三、交叉组合统计", ""])
        for name in ["AKQ-A 且 professional A/B", "AKQ-A 但 professional 剔除", "professional A 但 AKQ 非 A"]:
            lines.append(f"### {name}")
            part = summary_df[(summary_df["group_type"] == "cross_combo") & (summary_df["group_name"] == name)]
            if part.empty:
                lines.append("- 无样本。")
                lines.append("")
                continue
            for _, row in part.iterrows():
                if int(row["sample_count"]) == 0:
                    lines.append(f"- 未来 {int(row['horizon_days'])} 日：暂无未来数据，候选 {int(row['total_candidates'])}")
                else:
                    lines.append(
                        f"- 未来 {int(row['horizon_days'])} 日：样本 {int(row['sample_count'])}/{int(row['total_candidates'])}，"
                        f"胜率 {float(row['win_rate']):.2f}%｜平均 {float(row['average_return']):.2f}%｜"
                        f"中位数 {float(row['median_return']):.2f}%｜最大亏损 {float(row['max_loss']):.2f}%｜"
                        f"异常收益过滤 {int(row.get('abnormal_return_count', 0))}"
                    )
            lines.append("")

        lines.extend(["## 四、哪个交叉组合后续表现最好", ""])
        best = status.get("best_combo") or {}
        if best.get("available"):
            lines.append(
                f"- 当前滚动样本中，表现最好组合：{best.get('group_name')}，"
                f"比较 horizon：{best.get('horizon_days')} 日，平均收益 {float(best.get('average_return')):.2f}%，"
                f"胜率 {float(best.get('win_rate')):.2f}%，样本数 {int(best.get('sample_count'))}。"
            )
            lines.append(f"- 选择规则：{best.get('selection_rule')}")
        else:
            lines.append(f"- 暂无法判断：{best.get('reason') or '没有可用未来数据。'}")
        lines.append("")

    lines.extend(
        [
            "## 五、边界声明",
            "",
            "- 这是 AKQuant 因子研究层的独立历史验证，不接入日报主流程，不替代专业信号引擎。",
            "- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。",
            "- 不构成投资建议，不做自动交易，不做实盘下单，不调用真实账户。",
        ]
    )
    ROLLING_OUT_MD.write_text("\n".join(lines), encoding="utf-8")


def write_portfolio_outputs(
    curve_df: pd.DataFrame,
    summary_df: pd.DataFrame,
    audit_df: pd.DataFrame,
    status: dict[str, Any],
) -> None:
    """写出 AKQ 组合回测净值、状态和 Markdown 报告。"""

    curve_df.to_csv(PORTFOLIO_OUT_CSV, index=False, encoding="utf-8-sig")
    audit_df.to_csv(PORTFOLIO_AUDIT_CSV, index=False, encoding="utf-8-sig")
    PORTFOLIO_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    PORTFOLIO_CLEAN_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# AKQuant 因子组合回测清洗报告",
        "",
        f"- 生成时间：{status['generated_at']}",
        f"- 输入行情缓存：`{PRICE_CACHE_CSV}`",
        f"- 输入专业信号：`{PROFESSIONAL_SIGNALS_CSV}`",
        f"- 输出净值 CSV：`{PORTFOLIO_OUT_CSV}`",
        f"- 输出持仓审计 CSV：`{PORTFOLIO_AUDIT_CSV}`",
        f"- 调仓频率：每 {status.get('step', 5)} 个交易日",
        f"- 单边交易成本：{status.get('cost_bps', 10)} bps",
        f"- 成交额过滤阈值：{status.get('min_amount', DEFAULT_MIN_AMOUNT):,.0f}",
        f"- 单票日收益异常阈值：±{float(status.get('max_daily_return', 0.3)) * 100:.2f}%",
        f"- 异常收益处理：{'保留异常收益' if status.get('keep_abnormal') else '默认剔除异常收益'}",
        f"- 回测截面数：{status.get('snapshot_count', 0)}",
        f"- 调仓日期范围：{status.get('rebalance_date_min') or '未知'} ~ {status.get('rebalance_date_max') or '未知'}",
        f"- 行情缓存日期范围：{status.get('price_date_min') or '未知'} ~ {status.get('price_date_max') or '未知'}",
        "",
        "> 本报告只是本地历史组合验证，不构成投资建议，不做自动交易，不做实盘下单。",
        "",
        "## 一、组合绩效汇总",
        "",
    ]

    if summary_df.empty:
        lines.extend(["未生成有效组合净值。可能原因：历史截面不足、过滤后无持仓或输入数据缺失。", ""])
    else:
        for return_mode, title in [("raw", "剔除异常前绩效"), ("clean", "剔除异常后绩效")]:
            lines.append(f"### {title}")
            part = summary_df[summary_df["return_mode"] == return_mode].copy() if "return_mode" in summary_df.columns else summary_df.copy()
            if part.empty:
                lines.append("- 无结果。")
                lines.append("")
                continue
            lines.append("| 组合 | 累计收益 | 最大回撤 | 胜率 | 夏普 | 总换手 | 平均持仓 | 低持仓调仓次数 | 主结论可用 |")
            lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
            for _, row in part.iterrows():
                eligible = "是" if bool(row.get("main_conclusion_eligible", False)) else "否"
                lines.append(
                    f"| {row['strategy']} | {float(row['cumulative_return_pct']):.2f}% | "
                    f"{float(row['max_drawdown_pct']):.2f}% | {float(row['win_rate_pct']):.2f}% | "
                    f"{float(row['sharpe']):.2f} | {float(row['total_turnover']):.2f} | "
                    f"{float(row['average_holdings']):.2f} | {int(row.get('low_holdings_rebalance_count', 0))} | {eligible} |"
                )
            lines.append("")

    filter_stats = status.get("filter_stats", {})
    abnormal_rows = audit_df[audit_df["abnormal_return"].fillna(False).astype(bool)].copy() if not audit_df.empty else pd.DataFrame()
    lines.extend(
        [
            "## 二、异常收益审计",
            "",
            f"- 持仓收益审计行数：{status.get('audit_rows', 0)}",
            f"- 异常单票日收益数量：{status.get('abnormal_return_count', 0)}",
            f"- 默认清洗口径：{'保留异常收益' if status.get('keep_abnormal') else '异常单票日收益不参与组合日收益均值'}",
            "",
        ]
    )
    if abnormal_rows.empty:
        lines.extend(["未发现超过阈值的单票日收益异常。", ""])
    else:
        lines.append("| 组合 | 日期 | 股票代码 | 前收 | 后收 | 日收益 |")
        lines.append("| --- | --- | --- | ---: | ---: | ---: |")
        for _, row in abnormal_rows.head(80).iterrows():
            lines.append(
                f"| {row.get('strategy', '')} | {row.get('date', '')} | {row.get('stock_code', '')} | "
                f"{float(row.get('prev_close')):.4f} | {float(row.get('close')):.4f} | "
                f"{float(row.get('daily_return_pct')):.2f}% |"
            )
        if len(abnormal_rows) > 80:
            lines.append(f"| ... | ... | ... | ... | ... | 仅展示前 80 条，共 {len(abnormal_rows)} 条 |")
        lines.append("")

    lines.extend(
        [
            "## 三、交易过滤说明",
            "",
            f"- 截面候选累计输入：{int(filter_stats.get('input', 0))}",
            f"- ST/风险标记过滤：{int(filter_stats.get('st', 0))}",
            f"- 成交额不足过滤：{int(filter_stats.get('low_amount', 0))}",
            f"- 价格异常过滤：{int(filter_stats.get('bad_price', 0))}",
            f"- 近似涨停无法买入过滤：{int(filter_stats.get('limit_up', 0))}",
            f"- 过滤后可选样本累计：{int(filter_stats.get('output', 0))}",
            "",
            "## 四、组合定义",
            "",
            "- `AKQ-A Top10`：每个历史截面选择 AKQ-A 中因子分最高的 10 只。",
            "- `AKQ-A Top20`：每个历史截面选择 AKQ-A 中因子分最高的 20 只。",
            "- `AKQ-A 且 professional A/B`：AKQ-A 与当前 professional A/B 标签交叉后的前 20 只。",
            "- `professional A Top10`：当前 professional A 标签中按 AKQ 因子分排序前 10 只。",
            "- `AKQ-A 但 professional 剔除`：AKQ-A 与当前 professional 剔除标签交叉后的前 20 只。",
            "",
            "## 五、限制说明",
            "",
            "- AKQ 因子分层在每个历史截面上重新计算，只使用该日期及之前行情。",
            "- professional 标签来自当前 `professional_signals.csv` 静态文件，无法代表历史当日可交易 professional 信号；涉及 professional 的组合只能作为静态交叉切片观察。",
            "- 如果某组合某期持仓少于 5 只，报告会标记为低持仓，该组合结果不作为主结论。",
            "- 停牌和缺数据按本地 CSV 的可用日收益近似处理，持仓日缺收益按 0 处理。",
            "- 涨停无法买入用昨收涨幅和收盘贴近最高价做近似识别，并非逐笔成交约束。",
            "- 本地 CSV 回测未完整模拟真实滑点、冲击成本、盘口深度、成交排队、涨跌停开板和真实停复牌细节。",
            "- 这是 AKQuant 因子研究层的独立组合回测，不接入日报主流程，不替代专业信号引擎。",
            "- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。",
            "- 不构成投资建议，不做自动交易，不做实盘下单，不调用真实账户。",
        ]
    )
    content = "\n".join(lines)
    PORTFOLIO_OUT_MD.write_text(content, encoding="utf-8")
    PORTFOLIO_CLEAN_MD.write_text(content, encoding="utf-8")


def write_historical_professional_outputs(
    curve_df: pd.DataFrame,
    summary_df: pd.DataFrame,
    audit_df: pd.DataFrame,
    snapshot_detail_df: pd.DataFrame,
    status: dict[str, Any],
) -> None:
    """写出历史 professional 重算 + AKQ 交叉组合回测报告。"""

    frames: list[pd.DataFrame] = []
    if not curve_df.empty:
        frames.append(curve_df.copy())
    if not audit_df.empty:
        frames.append(audit_df.copy())
    if not snapshot_detail_df.empty:
        snapshot_out = snapshot_detail_df.copy()
        snapshot_out["record_type"] = "snapshot_label"
        frames.append(snapshot_out)
    combined = pd.concat(frames, ignore_index=True, sort=False) if frames else pd.DataFrame()
    combined.to_csv(HISTORICAL_PROF_AKQ_CSV, index=False, encoding="utf-8-sig")
    HISTORICAL_PROF_AKQ_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")

    abnormal_rows = audit_df[audit_df["abnormal_return"].fillna(False).astype(bool)].copy() if not audit_df.empty else pd.DataFrame()
    level_counts = (
        snapshot_detail_df["historical_professional_level"].fillna("").astype(str).value_counts().to_dict()
        if not snapshot_detail_df.empty and "historical_professional_level" in snapshot_detail_df.columns
        else {}
    )
    lines = [
        "# Historical Professional + AKQ 组合回测报告",
        "",
        f"- 生成时间：{status['generated_at']}",
        f"- 输入行情缓存：`{PRICE_CACHE_CSV}`",
        f"- 输出 CSV：`{HISTORICAL_PROF_AKQ_CSV}`",
        f"- 调仓频率：每 {status.get('step', 5)} 个交易日",
        f"- 单边交易成本：{status.get('cost_bps', 10)} bps",
        f"- 成交额过滤阈值：{status.get('min_amount', DEFAULT_MIN_AMOUNT):,.0f}",
        f"- 单票日收益异常阈值：±{float(status.get('max_daily_return', 0.3)) * 100:.2f}%",
        f"- 异常收益处理：{'保留异常收益' if status.get('keep_abnormal') else '默认剔除异常收益'}",
        f"- 回测截面数：{status.get('snapshot_count', 0)}",
        f"- 调仓日期范围：{status.get('rebalance_date_min') or '未知'} ~ {status.get('rebalance_date_max') or '未知'}",
        f"- 行情缓存日期范围：{status.get('price_date_min') or '未知'} ~ {status.get('price_date_max') or '未知'}",
        "",
        "> 本报告只是本地历史组合验证，不构成投资建议，不做自动交易，不做实盘下单。",
        "",
        "## 一、组合绩效汇总",
        "",
    ]

    if summary_df.empty:
        lines.extend(["未生成有效组合净值。可能原因：历史截面不足、过滤后无持仓或输入数据缺失。", ""])
    else:
        for return_mode, title in [("raw", "剔除异常前绩效"), ("clean", "剔除异常后绩效")]:
            lines.append(f"### {title}")
            part = summary_df[summary_df["return_mode"] == return_mode].copy() if "return_mode" in summary_df.columns else summary_df.copy()
            if part.empty:
                lines.append("- 无结果。")
                lines.append("")
                continue
            lines.append("| 组合 | 累计收益 | 最大回撤 | 胜率 | 夏普 | 总换手 | 平均持仓 | 低持仓调仓次数 | 主结论可用 |")
            lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
            for _, row in part.iterrows():
                eligible = "是" if bool(row.get("main_conclusion_eligible", False)) else "否"
                lines.append(
                    f"| {row['strategy']} | {float(row['cumulative_return_pct']):.2f}% | "
                    f"{float(row['max_drawdown_pct']):.2f}% | {float(row['win_rate_pct']):.2f}% | "
                    f"{float(row['sharpe']):.2f} | {float(row['total_turnover']):.2f} | "
                    f"{float(row['average_holdings']):.2f} | {int(row.get('low_holdings_rebalance_count', 0))} | {eligible} |"
                )
            lines.append("")

    lines.extend(
        [
            "## 二、历史 Professional 重算说明",
            "",
            "- 每个历史截面只使用该日期及之前的行情计算 professional A/B/C/剔除标签。",
            "- 本回测不使用当前 `professional_signals.csv` 的静态标签做历史切片。",
            "- historical professional 标签使用本地可复现近似口径：RPS20/RPS60、均线结构、MA20 方向、RSI14、MACD、20/60 日动量、成交额、回撤和波动风险。",
            "- 行业共振和指数市场环境未在本历史回测版中完整复刻，因此该标签是 professional engine 的历史可回放近似版本。",
            f"- 历史标签累计分布：{level_counts}",
            "",
            "## 三、异常收益审计",
            "",
            f"- 持仓收益审计行数：{status.get('audit_rows', 0)}",
            f"- 异常单票日收益数量：{status.get('abnormal_return_count', 0)}",
            f"- 默认清洗口径：{'保留异常收益' if status.get('keep_abnormal') else '异常单票日收益不参与组合日收益均值'}",
            "",
        ]
    )
    if abnormal_rows.empty:
        lines.extend(["未发现超过阈值的单票日收益异常。", ""])
    else:
        lines.append("| 组合 | 日期 | 股票代码 | 前收 | 后收 | 日收益 |")
        lines.append("| --- | --- | --- | ---: | ---: | ---: |")
        for _, row in abnormal_rows.head(80).iterrows():
            lines.append(
                f"| {row.get('strategy', '')} | {row.get('date', '')} | {row.get('stock_code', '')} | "
                f"{float(row.get('prev_close')):.4f} | {float(row.get('close')):.4f} | "
                f"{float(row.get('daily_return_pct')):.2f}% |"
            )
        if len(abnormal_rows) > 80:
            lines.append(f"| ... | ... | ... | ... | ... | 仅展示前 80 条，共 {len(abnormal_rows)} 条 |")
        lines.append("")

    filter_stats = status.get("filter_stats", {})
    lines.extend(
        [
            "## 四、交易过滤说明",
            "",
            f"- 截面候选累计输入：{int(filter_stats.get('input', 0))}",
            f"- ST/风险标记过滤：{int(filter_stats.get('st', 0))}",
            f"- 成交额不足过滤：{int(filter_stats.get('low_amount', 0))}",
            f"- 价格异常过滤：{int(filter_stats.get('bad_price', 0))}",
            f"- 近似涨停无法买入过滤：{int(filter_stats.get('limit_up', 0))}",
            f"- 过滤后可选样本累计：{int(filter_stats.get('output', 0))}",
            "",
            "## 五、组合定义",
            "",
            "- `historical professional A Top10`：每个历史截面重新计算 professional 标签后，选择 historical professional A 中分数最高的 10 只。",
            "- `AKQ-A 且 historical professional A/B`：AKQ-A 与 historical professional A/B 的交叉组合，最多 20 只。",
            "- `AKQ-A 但 historical professional 剔除`：AKQ-A 与 historical professional 剔除标签的分歧组合，最多 20 只。",
            "- `AKQ-A Top20`：纯 AKQ-A 因子组合，对照组。",
            "",
            "## 六、边界声明",
            "",
            "- 本地 CSV 回测未完整模拟真实滑点、冲击成本、盘口深度、成交排队、涨跌停开板和真实停复牌细节。",
            "- 如果某组合某期持仓少于 5 只，报告会标记为低持仓，该组合结果不作为主结论。",
            "- 这是 AKQuant 因子研究层的独立历史验证，不接入日报主流程，不替代专业信号引擎。",
            "- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。",
            "- 不构成投资建议，不做自动交易，不做实盘下单，不调用真实账户。",
        ]
    )
    HISTORICAL_PROF_AKQ_MD.write_text("\n".join(lines), encoding="utf-8")


def write_historical_professional_timing_outputs(
    curve_df: pd.DataFrame,
    summary_df: pd.DataFrame,
    audit_df: pd.DataFrame,
    snapshot_detail_df: pd.DataFrame,
    market_timing_df: pd.DataFrame,
    status: dict[str, Any],
) -> None:
    """写出 historical professional + AKQ 市场择时对比报告。"""

    frames: list[pd.DataFrame] = []
    for frame in [curve_df, audit_df]:
        if not frame.empty:
            frames.append(frame.copy())
    if not snapshot_detail_df.empty:
        snapshot_out = snapshot_detail_df.copy()
        snapshot_out["record_type"] = "snapshot_label"
        frames.append(snapshot_out)
    if not market_timing_df.empty:
        market_out = market_timing_df.copy()
        market_out["record_type"] = "market_timing"
        frames.append(market_out)
    combined = pd.concat(frames, ignore_index=True, sort=False) if frames else pd.DataFrame()
    combined.to_csv(HISTORICAL_PROF_AKQ_TIMING_CSV, index=False, encoding="utf-8-sig")
    HISTORICAL_PROF_AKQ_TIMING_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")

    abnormal_rows = audit_df[audit_df["abnormal_return"].fillna(False).astype(bool)].copy() if not audit_df.empty else pd.DataFrame()
    policy_names = status.get("timing_policies", {})
    lines = [
        "# Historical Professional + AKQ 市场择时回测报告",
        "",
        f"- 生成时间：{status['generated_at']}",
        f"- 输入行情缓存：`{PRICE_CACHE_CSV}`",
        f"- 输出 CSV：`{HISTORICAL_PROF_AKQ_TIMING_CSV}`",
        f"- 调仓频率：每 {status.get('step', 5)} 个交易日",
        f"- 单边交易成本：{status.get('cost_bps', 10)} bps",
        f"- 成交额过滤阈值：{status.get('min_amount', DEFAULT_MIN_AMOUNT):,.0f}",
        f"- 单票日收益异常阈值：±{float(status.get('max_daily_return', 0.3)) * 100:.2f}%",
        f"- 异常收益处理：{'保留异常收益' if status.get('keep_abnormal') else '默认剔除异常收益'}",
        f"- 回测截面数：{status.get('snapshot_count', 0)}",
        f"- 调仓日期范围：{status.get('rebalance_date_min') or '未知'} ~ {status.get('rebalance_date_max') or '未知'}",
        f"- 行情缓存日期范围：{status.get('price_date_min') or '未知'} ~ {status.get('price_date_max') or '未知'}",
        f"- risk_on 天数：{status.get('risk_on_days', 0)}",
        f"- risk_off 天数：{status.get('risk_off_days', 0)}",
        "",
        "> 本报告只是本地历史组合验证，不构成投资建议，不做自动交易，不做实盘下单。",
        "",
        "## 一、市场择时规则",
        "",
        "- 使用全市场股票日收益均值构造等权市场指数。",
        "- `risk_on` 条件：市场等权指数在 MA20 上方、MA20 向上、近 5 日全市场中位数收益为正。",
        "- 对比三种暴露：`no_timing` 不择时原始结果；`risk_on_only` 仅 risk_on 开仓，risk_off 空仓；`risk_off_half` risk_on 满仓，risk_off 半仓。",
        "",
        "## 二、组合绩效汇总",
        "",
    ]

    if summary_df.empty:
        lines.extend(["未生成有效组合净值。可能原因：历史截面不足、过滤后无持仓或输入数据缺失。", ""])
    else:
        for return_mode, title in [("raw", "剔除异常前绩效"), ("clean", "剔除异常后绩效")]:
            lines.append(f"### {title}")
            part = summary_df[summary_df["return_mode"] == return_mode].copy() if "return_mode" in summary_df.columns else summary_df.copy()
            if part.empty:
                lines.append("- 无结果。")
                lines.append("")
                continue
            lines.append("| 择时策略 | 组合 | 累计收益 | 最大回撤 | 胜率 | 夏普 | 空仓天数 | 半仓天数 | 平均暴露 | 低持仓调仓次数 |")
            lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
            for _, row in part.iterrows():
                policy = str(row.get("timing_policy", "no_timing"))
                lines.append(
                    f"| {policy_names.get(policy, policy)} | {row['strategy']} | {float(row['cumulative_return_pct']):.2f}% | "
                    f"{float(row['max_drawdown_pct']):.2f}% | {float(row['win_rate_pct']):.2f}% | "
                    f"{float(row['sharpe']):.2f} | {int(row.get('empty_days', 0))} | "
                    f"{int(row.get('half_exposure_days', 0))} | {float(row.get('average_exposure', 1.0)):.2f} | "
                    f"{int(row.get('low_holdings_rebalance_count', 0))} |"
                )
            lines.append("")

    lines.extend(
        [
            "## 三、异常收益审计",
            "",
            f"- 持仓收益审计行数：{status.get('audit_rows', 0)}",
            f"- 异常单票日收益数量：{status.get('abnormal_return_count', 0)}",
            f"- 默认清洗口径：{'保留异常收益' if status.get('keep_abnormal') else '异常单票日收益不参与组合日收益均值'}",
            "",
        ]
    )
    if abnormal_rows.empty:
        lines.extend(["未发现超过阈值的单票日收益异常。", ""])
    else:
        lines.append("| 择时策略 | 组合 | 日期 | 股票代码 | 前收 | 后收 | 日收益 |")
        lines.append("| --- | --- | --- | --- | ---: | ---: | ---: |")
        for _, row in abnormal_rows.head(80).iterrows():
            policy = str(row.get("timing_policy", ""))
            lines.append(
                f"| {policy_names.get(policy, policy)} | {row.get('strategy', '')} | {row.get('date', '')} | {row.get('stock_code', '')} | "
                f"{float(row.get('prev_close')):.4f} | {float(row.get('close')):.4f} | "
                f"{float(row.get('daily_return_pct')):.2f}% |"
            )
        if len(abnormal_rows) > 80:
            lines.append(f"| ... | ... | ... | ... | ... | ... | 仅展示前 80 条，共 {len(abnormal_rows)} 条 |")
        lines.append("")

    filter_stats = status.get("filter_stats", {})
    lines.extend(
        [
            "## 四、交易过滤说明",
            "",
            f"- 截面候选累计输入：{int(filter_stats.get('input', 0))}",
            f"- ST/风险标记过滤：{int(filter_stats.get('st', 0))}",
            f"- 成交额不足过滤：{int(filter_stats.get('low_amount', 0))}",
            f"- 价格异常过滤：{int(filter_stats.get('bad_price', 0))}",
            f"- 近似涨停无法买入过滤：{int(filter_stats.get('limit_up', 0))}",
            f"- 过滤后可选样本累计：{int(filter_stats.get('output', 0))}",
            "",
            "## 五、重要限制",
            "",
            "- market timing 只基于本地全市场行情缓存构造，不调用外部行情或交易接口。",
            "- risk_on/risk_off 是全市场等权指数的技术环境，不代表真实宏观或指数择时信号。",
            "- historical professional 标签为本地可回放近似口径，未完整复刻行业共振和指数市场环境。",
            "- 本地 CSV 回测未完整模拟真实滑点、冲击成本、盘口深度、成交排队、涨跌停开板和真实停复牌细节。",
            "- 这是 AKQuant 因子研究层的独立历史验证，不接入日报主流程，不替代专业信号引擎。",
            "- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。",
            "- 不构成投资建议，不做自动交易，不做实盘下单，不调用真实账户。",
        ]
    )
    HISTORICAL_PROF_AKQ_TIMING_MD.write_text("\n".join(lines), encoding="utf-8")


def run() -> int:
    """执行 AKQuant 因子未来收益验证。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        factor_df, price_df, professional_df = load_inputs()
        factor_df = ensure_professional_columns(factor_df, professional_df)
        detail_df = calc_forward_returns(factor_df, price_df)
        summary_df = summarize_groups(detail_df)
        best_combo = choose_best_combo(summary_df)
        return_cols = [f"return_{h}d" for h in HORIZONS if f"return_{h}d" in detail_df.columns]
        has_any_future = bool(return_cols and detail_df[return_cols].apply(pd.to_numeric, errors="coerce").notna().any().any())
        status = {
            "generated_at": now_text(),
            "success": True,
            "inputs": {
                "akquant_factor_scores": str(FACTOR_SCORES_CSV),
                "price_cache": str(PRICE_CACHE_CSV),
                "professional_signals": str(PROFESSIONAL_SIGNALS_CSV),
            },
            "outputs": {
                "csv": str(OUT_CSV),
                "markdown": str(OUT_MD),
                "status": str(OUT_STATUS_JSON),
            },
            "factor_rows": int(len(factor_df)),
            "detail_rows": int(len(detail_df)),
            "summary_rows": int(len(summary_df)),
            "signal_date_min": str(detail_df["signal_date"].min()) if not detail_df.empty else "",
            "signal_date_max": str(detail_df["signal_date"].max()) if not detail_df.empty else "",
            "price_date_min": price_df["date"].min().date().isoformat() if not price_df.empty else "",
            "price_date_max": price_df["date"].max().date().isoformat() if not price_df.empty else "",
            "has_any_future_sample": has_any_future,
            "best_combo": best_combo,
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
                "daily_report_integration": False,
            },
        }
        write_outputs(detail_df, summary_df, status)
        print(f"AKQuant 因子未来收益统计 CSV 已生成：{OUT_CSV}")
        print(f"AKQuant 因子未来收益报告已生成：{OUT_MD}")
        print(f"AKQuant 因子未来收益状态已生成：{OUT_STATUS_JSON}")
        return 0
    except Exception as exc:  # noqa: BLE001 - 顶层兜底，避免只给 traceback。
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
        OUT_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        OUT_MD.write_text(
            "\n".join(
                [
                    "# AKQuant 因子未来收益验证报告",
                    "",
                    "本次验证未成功完成。",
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
        print(f"AKQuant 因子未来收益验证失败，已写入报告：{OUT_MD}")
        return 0


def run_rolling_history(step: int = 5, min_history_days: int = 60) -> int:
    """执行 AKQuant 因子历史滚动回放验证。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        _, price_df, professional_df = load_inputs()
        detail_df, summary_df, used_dates = calc_rolling_forward_returns(
            price_df=price_df,
            professional_df=professional_df,
            step=step,
            min_history_days=min_history_days,
        )
        best_combo = choose_best_combo(summary_df) if not summary_df.empty else {
            "available": False,
            "reason": "滚动统计为空，无法判断哪个组合后续表现最好。",
        }
        return_cols = [f"return_{h}d" for h in HORIZONS if f"return_{h}d" in detail_df.columns]
        has_any_future = bool(return_cols and detail_df[return_cols].apply(pd.to_numeric, errors="coerce").notna().any().any())
        status = {
            "generated_at": now_text(),
            "success": True,
            "mode": "rolling_history",
            "inputs": {
                "price_cache": str(PRICE_CACHE_CSV),
                "professional_signals": str(PROFESSIONAL_SIGNALS_CSV),
            },
            "outputs": {
                "csv": str(ROLLING_OUT_CSV),
                "markdown": str(ROLLING_OUT_MD),
                "status": str(ROLLING_STATUS_JSON),
            },
            "step": int(step),
            "min_history_days": int(min_history_days),
            "snapshot_count": int(len(used_dates)),
            "detail_rows": int(len(detail_df)),
            "summary_rows": int(len(summary_df)),
            "snapshot_date_min": min(used_dates) if used_dates else "",
            "snapshot_date_max": max(used_dates) if used_dates else "",
            "price_date_min": price_df["date"].min().date().isoformat() if not price_df.empty else "",
            "price_date_max": price_df["date"].max().date().isoformat() if not price_df.empty else "",
            "has_any_future_sample": has_any_future,
            "best_combo": best_combo,
            "professional_label_mode": "static_current_professional_signals_overlay",
            "no_future_function_note": "AKQ 因子分层只使用截面日及之前行情；professional 标签为当前文件静态切片，不作为历史可交易信号。",
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
                "daily_report_integration": False,
            },
        }
        write_rolling_outputs(detail_df, summary_df, status)
        print(f"AKQuant 因子历史滚动统计 CSV 已生成：{ROLLING_OUT_CSV}")
        print(f"AKQuant 因子历史滚动报告已生成：{ROLLING_OUT_MD}")
        print(f"AKQuant 因子历史滚动状态已生成：{ROLLING_STATUS_JSON}")
        return 0
    except Exception as exc:  # noqa: BLE001 - 顶层兜底，避免只给 traceback。
        status = {
            "generated_at": now_text(),
            "success": False,
            "mode": "rolling_history",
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
        ROLLING_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        ROLLING_OUT_MD.write_text(
            "\n".join(
                [
                    "# AKQuant 因子历史滚动回放验证报告",
                    "",
                    "本次滚动验证未成功完成。",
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
        print(f"AKQuant 因子历史滚动验证失败，已写入报告：{ROLLING_OUT_MD}")
        return 0


def run_portfolio_backtest(
    step: int = 5,
    min_history_days: int = 60,
    cost_bps: float = 10.0,
    min_amount: float = DEFAULT_MIN_AMOUNT,
    max_daily_return: float = 0.3,
    keep_abnormal: bool = False,
) -> int:
    """执行 AKQ 历史截面等权组合回测。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        _, price_df, professional_df = load_inputs()
        curve_df, summary_df, audit_df, meta = calc_portfolio_backtest(
            price_df=price_df,
            professional_df=professional_df,
            step=step,
            min_history_days=min_history_days,
            cost_bps=cost_bps,
            min_amount=min_amount,
            max_daily_return=max_daily_return,
            keep_abnormal=keep_abnormal,
        )
        status = {
            "generated_at": now_text(),
            "success": True,
            "mode": "portfolio_backtest",
            "inputs": {
                "price_cache": str(PRICE_CACHE_CSV),
                "professional_signals": str(PROFESSIONAL_SIGNALS_CSV),
            },
            "outputs": {
                "csv": str(PORTFOLIO_OUT_CSV),
                "audit_csv": str(PORTFOLIO_AUDIT_CSV),
                "markdown": str(PORTFOLIO_CLEAN_MD),
                "status": str(PORTFOLIO_STATUS_JSON),
                "clean_status": str(PORTFOLIO_CLEAN_STATUS_JSON),
            },
            "step": int(step),
            "min_history_days": int(min_history_days),
            "cost_bps": float(cost_bps),
            "min_amount": float(min_amount),
            "max_daily_return": float(meta.get("max_daily_return", max_daily_return)),
            "keep_abnormal": bool(meta.get("keep_abnormal", keep_abnormal)),
            "snapshot_count": int(meta.get("snapshot_count", 0)),
            "strategy_count": int(meta.get("strategy_count", 0)),
            "curve_rows": int(len(curve_df)),
            "audit_rows": int(len(audit_df)),
            "abnormal_return_count": int(meta.get("abnormal_return_count", 0)),
            "summary_rows": int(len(summary_df)),
            "rebalance_date_min": meta.get("rebalance_date_min", ""),
            "rebalance_date_max": meta.get("rebalance_date_max", ""),
            "price_date_min": price_df["date"].min().date().isoformat() if not price_df.empty else "",
            "price_date_max": price_df["date"].max().date().isoformat() if not price_df.empty else "",
            "filter_stats": meta.get("filter_stats", {}),
            "professional_label_mode": "static_current_professional_signals_overlay",
            "professional_label_limit_note": "professional 标签来自当前 professional_signals.csv，不能代表历史当日可交易标签。",
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
                "daily_report_integration": False,
            },
        }
        write_portfolio_outputs(curve_df, summary_df, audit_df, status)
        print(f"AKQuant 组合回测净值 CSV 已生成：{PORTFOLIO_OUT_CSV}")
        print(f"AKQuant 组合回测审计 CSV 已生成：{PORTFOLIO_AUDIT_CSV}")
        print(f"AKQuant 组合回测清洗报告已生成：{PORTFOLIO_CLEAN_MD}")
        print(f"AKQuant 组合回测清洗状态已生成：{PORTFOLIO_CLEAN_STATUS_JSON}")
        return 0
    except Exception as exc:  # noqa: BLE001 - 顶层兜底，避免只给 traceback。
        status = {
            "generated_at": now_text(),
            "success": False,
            "mode": "portfolio_backtest",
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
        PORTFOLIO_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        PORTFOLIO_CLEAN_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        content = "\n".join(
            [
                "# AKQuant 因子组合回测清洗报告",
                "",
                "本次组合回测未成功完成。",
                "",
                f"- 失败原因：{status['error']}",
                "- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。",
                "- 不构成投资建议，不做自动交易，不做实盘下单。",
                "",
                "```text",
                status["traceback"],
                "```",
            ]
        )
        PORTFOLIO_OUT_MD.write_text(content, encoding="utf-8")
        PORTFOLIO_CLEAN_MD.write_text(content, encoding="utf-8")
        print(f"AKQuant 组合回测失败，已写入报告：{PORTFOLIO_CLEAN_MD}")
        return 0


def run_historical_professional_backtest(
    step: int = 5,
    min_history_days: int = 60,
    cost_bps: float = 10.0,
    min_amount: float = DEFAULT_MIN_AMOUNT,
    max_daily_return: float = 0.3,
    keep_abnormal: bool = False,
) -> int:
    """执行历史 professional 标签重算 + AKQ 交叉组合回测。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        _, price_df, _ = load_inputs()
        curve_df, summary_df, audit_df, snapshot_detail_df, meta = calc_historical_professional_akq_backtest(
            price_df=price_df,
            step=step,
            min_history_days=min_history_days,
            cost_bps=cost_bps,
            min_amount=min_amount,
            max_daily_return=max_daily_return,
            keep_abnormal=keep_abnormal,
        )
        status = {
            "generated_at": now_text(),
            "success": True,
            "mode": "historical_professional_akq_backtest",
            "inputs": {
                "price_cache": str(PRICE_CACHE_CSV),
            },
            "outputs": {
                "csv": str(HISTORICAL_PROF_AKQ_CSV),
                "markdown": str(HISTORICAL_PROF_AKQ_MD),
                "status": str(HISTORICAL_PROF_AKQ_STATUS_JSON),
            },
            "step": int(step),
            "min_history_days": int(min_history_days),
            "cost_bps": float(cost_bps),
            "min_amount": float(min_amount),
            "max_daily_return": float(meta.get("max_daily_return", max_daily_return)),
            "keep_abnormal": bool(meta.get("keep_abnormal", keep_abnormal)),
            "snapshot_count": int(meta.get("snapshot_count", 0)),
            "strategy_count": int(meta.get("strategy_count", 0)),
            "curve_rows": int(len(curve_df)),
            "audit_rows": int(len(audit_df)),
            "snapshot_detail_rows": int(len(snapshot_detail_df)),
            "abnormal_return_count": int(meta.get("abnormal_return_count", 0)),
            "summary_rows": int(len(summary_df)),
            "rebalance_date_min": meta.get("rebalance_date_min", ""),
            "rebalance_date_max": meta.get("rebalance_date_max", ""),
            "price_date_min": price_df["date"].min().date().isoformat() if not price_df.empty else "",
            "price_date_max": price_df["date"].max().date().isoformat() if not price_df.empty else "",
            "filter_stats": meta.get("filter_stats", {}),
            "professional_label_mode": "historical_recomputed_from_price_cache",
            "professional_label_note": "每个截面只使用该日期及之前行情重算 historical professional 标签；不使用当前 professional_signals.csv 静态标签。",
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
                "daily_report_integration": False,
            },
        }
        write_historical_professional_outputs(curve_df, summary_df, audit_df, snapshot_detail_df, status)
        print(f"Historical Professional + AKQ 回测 CSV 已生成：{HISTORICAL_PROF_AKQ_CSV}")
        print(f"Historical Professional + AKQ 回测报告已生成：{HISTORICAL_PROF_AKQ_MD}")
        print(f"Historical Professional + AKQ 回测状态已生成：{HISTORICAL_PROF_AKQ_STATUS_JSON}")
        return 0
    except Exception as exc:  # noqa: BLE001 - 顶层兜底，避免只给 traceback。
        status = {
            "generated_at": now_text(),
            "success": False,
            "mode": "historical_professional_akq_backtest",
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
        HISTORICAL_PROF_AKQ_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        HISTORICAL_PROF_AKQ_MD.write_text(
            "\n".join(
                [
                    "# Historical Professional + AKQ 组合回测报告",
                    "",
                    "本次回测未成功完成。",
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
        print(f"Historical Professional + AKQ 回测失败，已写入报告：{HISTORICAL_PROF_AKQ_MD}")
        return 0


def run_historical_professional_timing_backtest(
    step: int = 5,
    min_history_days: int = 60,
    cost_bps: float = 10.0,
    min_amount: float = DEFAULT_MIN_AMOUNT,
    max_daily_return: float = 0.3,
    keep_abnormal: bool = False,
) -> int:
    """执行 historical professional + AKQ 市场择时对比回测。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        _, price_df, _ = load_inputs()
        curve_df, summary_df, audit_df, snapshot_detail_df, market_timing_df, meta = calc_historical_professional_akq_timing_backtest(
            price_df=price_df,
            step=step,
            min_history_days=min_history_days,
            cost_bps=cost_bps,
            min_amount=min_amount,
            max_daily_return=max_daily_return,
            keep_abnormal=keep_abnormal,
        )
        status = {
            "generated_at": now_text(),
            "success": True,
            "mode": "historical_professional_akq_timing_backtest",
            "inputs": {
                "price_cache": str(PRICE_CACHE_CSV),
            },
            "outputs": {
                "csv": str(HISTORICAL_PROF_AKQ_TIMING_CSV),
                "markdown": str(HISTORICAL_PROF_AKQ_TIMING_MD),
                "status": str(HISTORICAL_PROF_AKQ_TIMING_STATUS_JSON),
            },
            "step": int(step),
            "min_history_days": int(min_history_days),
            "cost_bps": float(cost_bps),
            "min_amount": float(min_amount),
            "max_daily_return": float(meta.get("max_daily_return", max_daily_return)),
            "keep_abnormal": bool(meta.get("keep_abnormal", keep_abnormal)),
            "snapshot_count": int(meta.get("snapshot_count", 0)),
            "strategy_count": int(meta.get("strategy_count", 0)),
            "curve_rows": int(len(curve_df)),
            "audit_rows": int(len(audit_df)),
            "snapshot_detail_rows": int(len(snapshot_detail_df)),
            "market_timing_rows": int(len(market_timing_df)),
            "risk_on_days": int(meta.get("risk_on_days", 0)),
            "risk_off_days": int(meta.get("risk_off_days", 0)),
            "abnormal_return_count": int(meta.get("abnormal_return_count", 0)),
            "summary_rows": int(len(summary_df)),
            "rebalance_date_min": meta.get("rebalance_date_min", ""),
            "rebalance_date_max": meta.get("rebalance_date_max", ""),
            "price_date_min": price_df["date"].min().date().isoformat() if not price_df.empty else "",
            "price_date_max": price_df["date"].max().date().isoformat() if not price_df.empty else "",
            "filter_stats": meta.get("filter_stats", {}),
            "timing_policies": meta.get("timing_policies", {}),
            "market_timing_rule": "risk_on = 全市场等权指数站上 MA20 且 MA20 向上且近5日全市场中位数收益为正",
            "professional_label_mode": "historical_recomputed_from_price_cache",
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
                "daily_report_integration": False,
            },
        }
        write_historical_professional_timing_outputs(curve_df, summary_df, audit_df, snapshot_detail_df, market_timing_df, status)
        print(f"Historical Professional + AKQ 市场择时回测 CSV 已生成：{HISTORICAL_PROF_AKQ_TIMING_CSV}")
        print(f"Historical Professional + AKQ 市场择时回测报告已生成：{HISTORICAL_PROF_AKQ_TIMING_MD}")
        print(f"Historical Professional + AKQ 市场择时回测状态已生成：{HISTORICAL_PROF_AKQ_TIMING_STATUS_JSON}")
        return 0
    except Exception as exc:  # noqa: BLE001 - 顶层兜底，避免只给 traceback。
        status = {
            "generated_at": now_text(),
            "success": False,
            "mode": "historical_professional_akq_timing_backtest",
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
        HISTORICAL_PROF_AKQ_TIMING_STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        HISTORICAL_PROF_AKQ_TIMING_MD.write_text(
            "\n".join(
                [
                    "# Historical Professional + AKQ 市场择时回测报告",
                    "",
                    "本次回测未成功完成。",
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
        print(f"Historical Professional + AKQ 市场择时回测失败，已写入报告：{HISTORICAL_PROF_AKQ_TIMING_MD}")
        return 0


if __name__ == "__main__":
    cli_args = parse_args()
    if cli_args.market_timing:
        raise SystemExit(
            run_historical_professional_timing_backtest(
                step=cli_args.step,
                min_history_days=cli_args.min_history_days,
                cost_bps=cli_args.cost_bps,
                min_amount=cli_args.min_amount,
                max_daily_return=cli_args.max_daily_return,
                keep_abnormal=cli_args.keep_abnormal,
            )
        )
    if cli_args.historical_professional_backtest:
        raise SystemExit(
            run_historical_professional_backtest(
                step=cli_args.step,
                min_history_days=cli_args.min_history_days,
                cost_bps=cli_args.cost_bps,
                min_amount=cli_args.min_amount,
                max_daily_return=cli_args.max_daily_return,
                keep_abnormal=cli_args.keep_abnormal,
            )
        )
    if cli_args.portfolio_backtest:
        raise SystemExit(
            run_portfolio_backtest(
                step=cli_args.step,
                min_history_days=cli_args.min_history_days,
                cost_bps=cli_args.cost_bps,
                min_amount=cli_args.min_amount,
                max_daily_return=cli_args.max_daily_return,
                keep_abnormal=cli_args.keep_abnormal,
            )
        )
    if cli_args.rolling_history:
        raise SystemExit(run_rolling_history(step=cli_args.step, min_history_days=cli_args.min_history_days))
    raise SystemExit(run())
