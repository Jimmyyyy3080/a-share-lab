#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日策略观察与 paper trading 跟踪。

本脚本只读取本地 CSV，生成模型观察池和模拟跟踪记录。
不修改 Sequoia-X 核心代码，不写数据库，不接自动交易，不做实盘下单。
所有内容仅用于研究观察，不构成投资建议。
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
PRICE_CACHE_CSV = OUTPUT_DIR / "full_market_recent_price_cache.csv"
AKQ_FACTOR_CSV = OUTPUT_DIR / "akquant_factor_scores.csv"
PROFESSIONAL_SIGNALS_CSV = OUTPUT_DIR / "professional_signals.csv"
SEQUOIA_ENRICHED_CSV = OUTPUT_DIR / "sequoia_result_enriched.csv"

OBSERVATION_MD = OUTPUT_DIR / "daily_strategy_observation.md"
OBSERVATION_JSON = OUTPUT_DIR / "daily_strategy_observation.json"
PAPER_SIGNALS_CSV = OUTPUT_DIR / "paper_trading_signals.csv"
PAPER_REPORT_MD = OUTPUT_DIR / "paper_trading_report.md"
UNIFIED_WATCHLIST_CSV = OUTPUT_DIR / "unified_watchlist.csv"
UNIFIED_WATCHLIST_MD = OUTPUT_DIR / "unified_watchlist.md"

HORIZONS = [1, 3, 5, 10]
PROFESSIONAL_AB_LEVELS = {"A 级重点观察", "B 级普通观察"}
MAX_FORWARD_RETURN_PCT = 30.0


def now_text() -> str:
    """返回当前时间文本。"""

    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def normalize_code(value: Any) -> str:
    """统一股票代码为 6 位数字。"""

    if pd.isna(value):
        return ""
    text = str(value).strip()
    if "." in text:
        text = text.split(".")[-1]
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits.zfill(6) if digits else ""


def load_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """读取行情、AKQ 因子、professional 信号和 Sequoia-X 命中结果。"""

    missing = [str(path) for path in [PRICE_CACHE_CSV, AKQ_FACTOR_CSV, PROFESSIONAL_SIGNALS_CSV] if not path.exists()]
    if missing:
        raise FileNotFoundError(f"缺少输入文件：{missing}")

    price_df = pd.read_csv(PRICE_CACHE_CSV, dtype={"stock_code": str})
    akq_df = pd.read_csv(AKQ_FACTOR_CSV, dtype={"stock_code": str})
    professional_df = pd.read_csv(PROFESSIONAL_SIGNALS_CSV, dtype={"stock_code": str})
    sequoia_df = pd.read_csv(SEQUOIA_ENRICHED_CSV, dtype={"stock_code": str}).fillna("") if SEQUOIA_ENRICHED_CSV.exists() else pd.DataFrame()

    required_price = {"stock_code", "date", "open", "high", "low", "close", "amount"}
    required_akq = {"stock_code", "akquant_factor_level", "akquant_factor_score"}
    required_prof = {"stock_code", "professional_level", "professional_score"}
    for name, df, required in [
        ("行情缓存", price_df, required_price),
        ("AKQuant 因子", akq_df, required_akq),
        ("专业信号", professional_df, required_prof),
    ]:
        missing_cols = sorted(required - set(df.columns))
        if missing_cols:
            raise RuntimeError(f"{name}缺少字段：{missing_cols}")

    for df in [price_df, akq_df, professional_df, sequoia_df]:
        if df.empty or "stock_code" not in df.columns:
            continue
        df["stock_code"] = df["stock_code"].map(normalize_code)
    price_df["date"] = pd.to_datetime(price_df["date"], errors="coerce")
    for col in ["open", "high", "low", "close", "volume", "amount"]:
        if col in price_df.columns:
            price_df[col] = pd.to_numeric(price_df[col], errors="coerce")
    price_df = price_df.dropna(subset=["stock_code", "date", "close"]).sort_values(["stock_code", "date"])
    return price_df, akq_df, professional_df, sequoia_df


def latest_valid_market_date(price_df: pd.DataFrame) -> dict[str, Any]:
    """按全市场覆盖率寻找最新有效交易日，避免少量股票日期污染观察池。"""

    stock_count = int(price_df["stock_code"].nunique())
    coverage = price_df.groupby("date")["stock_code"].nunique().sort_index()
    threshold = int(min(4500, math.ceil(stock_count * 0.85))) if stock_count else 4500
    valid = coverage[coverage >= threshold]
    if valid.empty:
        latest = coverage.index.max()
        latest_count = int(coverage.loc[latest]) if pd.notna(latest) else 0
        return {
            "latest_valid_date": pd.Timestamp(latest).date().isoformat() if pd.notna(latest) else "",
            "coverage_count": latest_count,
            "coverage_threshold": threshold,
            "stock_universe_count": stock_count,
            "is_valid_full_market_date": False,
            "warning": "未找到满足全市场覆盖阈值的日期，后续结果仅作降级观察。",
        }
    latest = valid.index.max()
    return {
        "latest_valid_date": pd.Timestamp(latest).date().isoformat(),
        "coverage_count": int(valid.loc[latest]),
        "coverage_threshold": threshold,
        "stock_universe_count": stock_count,
        "is_valid_full_market_date": True,
        "warning": "",
    }


def build_market_timing(price_df: pd.DataFrame) -> dict[str, Any]:
    """沿用 timing 回测规则构造 risk_on/risk_off。"""

    work = price_df.copy().sort_values(["stock_code", "date"])
    work["daily_return"] = work.groupby("stock_code")["close"].pct_change()
    work["return_5d"] = work.groupby("stock_code")["close"].pct_change(5)
    daily = work.groupby("date").agg(
        market_equal_return=("daily_return", "mean"),
        market_median_return_5d=("return_5d", "median"),
        stock_count=("stock_code", "nunique"),
    )
    daily["market_equal_return"] = daily["market_equal_return"].fillna(0.0)
    daily["market_index"] = (1.0 + daily["market_equal_return"]).cumprod()
    daily["market_ma20"] = daily["market_index"].rolling(20, min_periods=20).mean()
    daily["market_ma20_prev5"] = daily["market_ma20"].shift(5)
    latest = daily.dropna(subset=["market_index"]).tail(1)
    if latest.empty:
        return {
            "market_regime": "risk_off",
            "reason": "行情缓存不足，按 risk_off 空仓观察。",
            "latest_date": "",
            "market_index": None,
            "market_ma20": None,
            "ma20_up": False,
            "median_5d_return": None,
            "stock_count": 0,
        }
    row = latest.iloc[-1]
    above_ma20 = bool(row["market_index"] > row["market_ma20"]) if pd.notna(row["market_ma20"]) else False
    ma20_up = bool(row["market_ma20"] > row["market_ma20_prev5"]) if pd.notna(row["market_ma20_prev5"]) else False
    median_positive = bool(row["market_median_return_5d"] > 0) if pd.notna(row["market_median_return_5d"]) else False
    risk_on = above_ma20 and ma20_up and median_positive
    reason = (
        "全市场等权指数站上 MA20、MA20 向上、近5日全市场中位数收益为正。"
        if risk_on
        else "未同时满足等权指数站上 MA20、MA20 向上、近5日全市场中位数收益为正，按 risk_off 空仓观察。"
    )
    return {
        "market_regime": "risk_on" if risk_on else "risk_off",
        "reason": reason,
        "latest_date": pd.Timestamp(row.name).date().isoformat(),
        "market_index": round(float(row["market_index"]), 6),
        "market_ma20": round(float(row["market_ma20"]), 6) if pd.notna(row["market_ma20"]) else None,
        "ma20_up": ma20_up,
        "above_ma20": above_ma20,
        "median_5d_return": round(float(row["market_median_return_5d"]), 6) if pd.notna(row["market_median_return_5d"]) else None,
        "stock_count": int(row["stock_count"]),
    }


def latest_price_features(price_df: pd.DataFrame) -> pd.DataFrame:
    """计算最新交易日的 MA10、MA20、涨停和距离 MA20 指标。"""

    work = price_df.copy().sort_values(["stock_code", "date"])
    group = work.groupby("stock_code", group_keys=False)
    work["prev_close"] = group["close"].shift(1)
    work["ma10"] = group["close"].rolling(10, min_periods=10).mean().reset_index(level=0, drop=True)
    work["ma20"] = group["close"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    latest = work.groupby("stock_code").tail(1).copy()
    latest["distance_ma20"] = latest["close"] / latest["ma20"].replace(0, pd.NA) - 1
    latest["near_limit_up"] = (latest["prev_close"] > 0) & ((latest["close"] / latest["prev_close"] - 1) >= 0.095) & (
        latest["high"] <= latest["close"] * 1.002
    )
    return latest[["stock_code", "date", "close", "amount", "prev_close", "ma10", "ma20", "distance_ma20", "near_limit_up"]]


def calc_buy_point_quality(row: pd.Series) -> tuple[float, str]:
    """根据触发信号和均线距离估算买点质量分。"""

    score = 50.0
    notes: list[str] = []
    signal = str(row.get("signal_types", ""))
    distance = pd.to_numeric(row.get("distance_ma20"), errors="coerce")
    near_limit_up = bool(row.get("near_limit_up", False))
    if "Pullback" in signal or "回踩" in signal:
        score += 25
        notes.append("强势回踩")
    if "Breakout" in signal or "突破" in signal:
        score += 15
        notes.append("突破确认")
    if "Trend Momentum" in signal:
        score += 10
        notes.append("趋势动量")
    if pd.notna(distance):
        if -0.03 <= float(distance) <= 0.08:
            score += 15
            notes.append("靠近MA20")
        elif float(distance) > 0.18:
            score -= 25
            notes.append("距离MA20过远")
    if near_limit_up:
        score -= 30
        notes.append("接近涨停不追")
    score = max(0.0, min(100.0, score))
    return score, "、".join(notes) if notes else "等待确认"


def calc_risk_control_score(row: pd.Series) -> tuple[float, str]:
    """根据风险标记和追高风险估算风控分。"""

    score = 100.0
    notes: list[str] = []
    risk_flags = str(row.get("risk_flags", "") or "")
    distance = pd.to_numeric(row.get("distance_ma20"), errors="coerce")
    near_limit_up = bool(row.get("near_limit_up", False))
    if risk_flags and risk_flags not in {"无", "nan"}:
        score -= 35
        notes.append(risk_flags)
    if pd.notna(distance) and float(distance) > 0.18:
        score -= 25
        notes.append("价格远离MA20")
    if near_limit_up:
        score -= 20
        notes.append("涨停附近不追")
    score = max(0.0, min(100.0, score))
    return score, "、".join(notes) if notes else "风险标记较少"


def build_observation_pool(
    price_df: pd.DataFrame,
    akq_df: pd.DataFrame,
    professional_df: pd.DataFrame,
    sequoia_df: pd.DataFrame,
    market: dict[str, Any],
) -> pd.DataFrame:
    """生成唯一的综合严选观察池 Top10。"""

    price_latest = latest_price_features(price_df)
    akq_keep = [
        col
        for col in ["stock_code", "akquant_factor_score", "akquant_factor_level", "rps20", "rps60", "stock_name", "industry", "sector"]
        if col in akq_df.columns
    ]
    prof_keep = [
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
            "trigger_conditions",
            "next_day_watch_point",
            "ma20_up",
        ]
        if col in professional_df.columns
    ]
    merged = professional_df[prof_keep].merge(akq_df[akq_keep], on="stock_code", how="left", suffixes=("", "_akq"))
    merged = merged.merge(price_latest, on="stock_code", how="left")
    if not sequoia_df.empty and "stock_code" in sequoia_df.columns:
        sequoia_hit = sequoia_df[sequoia_df["stock_code"].astype(str).str.fullmatch(r"\d{6}", na=False)].copy()
        sequoia_keep = [col for col in ["stock_code", "strategy_chinese_name", "strategy", "signal_interpretation"] if col in sequoia_hit.columns]
        sequoia_hit = sequoia_hit[sequoia_keep].drop_duplicates("stock_code")
        sequoia_hit["sequoia_hit"] = True
        merged = merged.merge(sequoia_hit, on="stock_code", how="left")
    else:
        merged["sequoia_hit"] = False
    merged["akquant_factor_score"] = pd.to_numeric(merged["akquant_factor_score"], errors="coerce")
    merged["professional_score"] = pd.to_numeric(merged["professional_score"], errors="coerce")
    merged["distance_ma20"] = pd.to_numeric(merged["distance_ma20"], errors="coerce")
    merged["sequoia_hit"] = merged.get("sequoia_hit", False).fillna(False).astype(bool)

    pool = merged[
        merged["professional_level"].fillna("").astype(str).isin({"A 级重点观察", "B 级普通观察", "C 级备选观察"})
        | (merged["akquant_factor_level"].fillna("").astype(str) == "AKQ-A")
        | merged["sequoia_hit"]
    ].copy()
    if pool.empty:
        return pool

    buy_quality = pool.apply(calc_buy_point_quality, axis=1)
    risk_control = pool.apply(calc_risk_control_score, axis=1)
    pool["buy_point_quality_score"] = [item[0] for item in buy_quality]
    pool["buy_point_status"] = [item[1] for item in buy_quality]
    pool["risk_control_score"] = [item[0] for item in risk_control]
    pool["risk_control_note"] = [item[1] for item in risk_control]
    pool["sequoia_bonus_score"] = pool["sequoia_hit"].astype(float) * 100
    pool["unified_watchlist_score"] = (
        pool["professional_score"].fillna(0).clip(0, 100) * 0.40
        + pool["akquant_factor_score"].fillna(0).clip(0, 100) * 0.30
        + pool["buy_point_quality_score"].clip(0, 100) * 0.15
        + pool["risk_control_score"].clip(0, 100) * 0.10
        + pool["sequoia_bonus_score"] * 0.05
    ).round(3)
    pool["selection_reason"] = pool.apply(
        lambda row: (
            f"professional {row.get('professional_level', '')}/{row.get('professional_score', '')}；"
            f"AKQ {row.get('akquant_factor_level', '')}/{row.get('akquant_factor_score', '')}；"
            f"信号 {row.get('signal_types', '') or '未触发'}；"
            f"买点 {row.get('buy_point_status', '')}；"
            f"风险 {row.get('risk_flags', '') or '无'}；"
            f"Sequoia-X {'命中' if row.get('sequoia_hit') else '未命中'}"
        ),
        axis=1,
    )
    pool["ma20_distance_too_far"] = pool["distance_ma20"].fillna(999) > 0.18
    pool["not_chase_limit_up"] = ~pool["near_limit_up"].fillna(False).astype(bool)
    pool = pool.sort_values(
        ["unified_watchlist_score", "professional_score", "akquant_factor_score"],
        ascending=False,
    ).head(10).reset_index(drop=True)
    pool["position_rank"] = range(1, len(pool) + 1)
    risk_on = market.get("market_regime") == "risk_on"
    pool["strategy_name"] = "unified_professional_akq_sequoia_observation"
    pool["signal_date"] = market.get("latest_date") or price_df["date"].max().date().isoformat()
    pool["market_regime"] = market.get("market_regime", "risk_off")
    pool["observation_days"] = 5
    pool["max_positions"] = 5
    pool["simulated_weight"] = [0.2 if risk_on and idx <= 5 else 0.0 for idx in pool["position_rank"]]
    pool["paper_status"] = ["simulated_tracking" if weight > 0 else ("空仓观察" if not risk_on else "watch_only") for weight in pool["simulated_weight"]]
    return pool


def calc_forward_returns_for_signals(signals: pd.DataFrame, price_df: pd.DataFrame) -> pd.DataFrame:
    """回填 paper trading 历史观察池未来收益。

    收益按同一只股票的 signal_date 收盘价到未来第 N 个交易日收盘价计算。
    CSV 中的 return_Nd 使用百分数点单位，例如 2.34 表示 2.34%。
    单票未来收益超过 ±30% 会标记 abnormal_return，默认不进入报告均值。
    """

    if signals.empty:
        return signals
    result = signals.copy()
    for horizon in HORIZONS:
        result[f"future_date_{horizon}d"] = result.get(f"future_date_{horizon}d", "")
        result[f"return_{horizon}d"] = result.get(f"return_{horizon}d", pd.NA)
        result[f"abnormal_return_{horizon}d"] = False
        result[f"return_valid_{horizon}d"] = False

    price_groups = {code: g.reset_index(drop=True) for code, g in price_df.groupby("stock_code")}
    for idx, row in result.iterrows():
        code = normalize_code(row.get("stock_code", ""))
        signal_date = pd.to_datetime(row.get("signal_date"), errors="coerce")
        if not code or code not in price_groups or pd.isna(signal_date):
            continue
        one = price_groups[code]
        matches = one.index[one["date"] == signal_date].tolist()
        if not matches:
            continue
        entry_idx = matches[-1]
        entry_close = pd.to_numeric(one.loc[entry_idx, "close"], errors="coerce")
        if pd.isna(entry_close) or entry_close <= 0:
            continue
        result.at[idx, "entry_close"] = round(float(entry_close), 4)
        for horizon in HORIZONS:
            future_idx = entry_idx + horizon
            if future_idx >= len(one):
                continue
            future_close = pd.to_numeric(one.loc[future_idx, "close"], errors="coerce")
            if pd.isna(future_close) or future_close <= 0:
                continue
            result.at[idx, f"future_date_{horizon}d"] = one.loc[future_idx, "date"].date().isoformat()
            return_pct = (float(future_close) / float(entry_close) - 1) * 100
            is_abnormal = abs(return_pct) > MAX_FORWARD_RETURN_PCT
            result.at[idx, f"return_{horizon}d"] = round(return_pct, 4)
            result.at[idx, f"abnormal_return_{horizon}d"] = bool(is_abnormal)
            result.at[idx, f"return_valid_{horizon}d"] = not is_abnormal
    return result


def update_paper_trading(pool: pd.DataFrame, price_df: pd.DataFrame, valid_dates: set[str]) -> pd.DataFrame:
    """追加并回填 paper trading 信号。"""

    columns = [
        "signal_date",
        "strategy_name",
        "stock_code",
        "stock_name",
        "industry",
        "sector",
        "market_regime",
        "position_rank",
        "close",
        "entry_close",
        "ma10",
        "ma20",
        "distance_ma20",
        "akquant_factor_score",
        "akquant_factor_level",
        "professional_score",
        "professional_level",
        "unified_watchlist_score",
        "buy_point_quality_score",
        "buy_point_status",
        "risk_control_score",
        "risk_control_note",
        "sequoia_hit",
        "selection_reason",
        "signal_types",
        "risk_flags",
        "paper_status",
        "simulated_weight",
        "observation_days",
        "max_positions",
    ]
    if PAPER_SIGNALS_CSV.exists():
        existing = pd.read_csv(PAPER_SIGNALS_CSV, dtype={"stock_code": str}).fillna("")
        existing["stock_code"] = existing["stock_code"].map(normalize_code)
        if "signal_date" in existing.columns and valid_dates:
            # 清理此前由部分覆盖日期产生的无效观察记录，避免 paper 账本被 partial-date 污染。
            existing = existing[existing["signal_date"].astype(str).isin(valid_dates)].copy()
    else:
        existing = pd.DataFrame(columns=columns)

    new_rows = pool.copy()
    if new_rows.empty:
        combined = existing.copy()
    else:
        for col in columns:
            if col not in new_rows.columns:
                new_rows[col] = ""
        combined = pd.concat([existing, new_rows[columns]], ignore_index=True, sort=False)
    if not combined.empty:
        combined["stock_code"] = combined["stock_code"].map(normalize_code)
        # 同一天同一股票只保留最后一次观察记录；避免策略名变更导致重复进入 paper 账本。
        combined = combined.drop_duplicates(["signal_date", "stock_code"], keep="last")
        combined = calc_forward_returns_for_signals(combined, price_df)
        combined = combined.sort_values(["signal_date", "position_rank", "stock_code"], ascending=[False, True, True])
    combined.to_csv(PAPER_SIGNALS_CSV, index=False, encoding="utf-8-sig")
    return combined


def summarize_paper_returns(paper_df: pd.DataFrame) -> pd.DataFrame:
    """统计 paper trading 模拟持仓收益，默认排除 risk_off 空仓和异常收益。"""

    rows: list[dict[str, Any]] = []
    if paper_df.empty:
        return pd.DataFrame()
    weights = pd.to_numeric(paper_df.get("simulated_weight", pd.Series(0, index=paper_df.index)), errors="coerce").fillna(0)
    status = paper_df.get("paper_status", pd.Series("", index=paper_df.index)).astype(str)
    tradable_mask = (weights > 0) & (~status.str.contains("空仓观察|risk_off", na=False))
    for horizon in HORIZONS:
        ret_col = f"return_{horizon}d"
        abnormal_col = f"abnormal_return_{horizon}d"
        returns = pd.to_numeric(paper_df.get(ret_col, pd.Series(pd.NA, index=paper_df.index)), errors="coerce")
        abnormal = paper_df.get(abnormal_col, pd.Series(False, index=paper_df.index)).astype(str).str.lower().isin({"true", "1", "yes"})
        has_return = returns.notna()
        sample_mask = tradable_mask & has_return
        valid_mask = sample_mask & (~abnormal) & (returns.abs() <= MAX_FORWARD_RETURN_PCT)
        abnormal_mask = sample_mask & (abnormal | (returns.abs() > MAX_FORWARD_RETURN_PCT))
        rows.append(
            {
                "horizon": f"{horizon}d",
                "total_sample_count": int(sample_mask.sum()),
                "valid_sample_count": int(valid_mask.sum()),
                "abnormal_sample_count": int(abnormal_mask.sum()),
                "excluded_risk_off_count": int((~tradable_mask & has_return).sum()),
                "avg_return_after_clean_pct": round(float(returns[valid_mask].mean()), 4) if valid_mask.any() else "",
            }
        )
    return pd.DataFrame(rows)


def format_report_value(value: Any) -> str:
    """格式化报告表格值，避免 nan 直接暴露给用户。"""

    if pd.isna(value):
        return ""
    text = str(value)
    return "" if text.lower() in {"nan", "none", "<na>"} else text


def write_unified_watchlist(pool: pd.DataFrame, market: dict[str, Any], status: dict[str, Any]) -> None:
    """写出综合严选观察池 CSV 和 Markdown。"""

    output_cols = [
        "signal_date",
        "position_rank",
        "stock_code",
        "stock_name",
        "industry",
        "sector",
        "close",
        "unified_watchlist_score",
        "professional_level",
        "professional_score",
        "akquant_factor_level",
        "akquant_factor_score",
        "signal_types",
        "buy_point_status",
        "buy_point_quality_score",
        "risk_flags",
        "risk_control_score",
        "sequoia_hit",
        "strategy_chinese_name",
        "simulated_weight",
        "paper_status",
        "selection_reason",
    ]
    write_df = pool.copy()
    for col in output_cols:
        if col not in write_df.columns:
            write_df[col] = ""
    write_df[output_cols].to_csv(UNIFIED_WATCHLIST_CSV, index=False, encoding="utf-8-sig")

    lines = [
        "# 综合严选观察池 Top10",
        "",
        f"- 生成时间：{status['generated_at']}",
        f"- 市场状态：{market.get('market_regime', '未知')}",
        f"- 市场判断：{market.get('reason', '')}",
        "- 评分权重：professional 40% / AKQ 30% / 买点质量 15% / 风险控制 10% / Sequoia-X 命中 5%。",
        "- 本观察池仅用于研究和 paper trading，不构成投资建议，不做自动交易，不做实盘下单。",
        "",
    ]
    if market.get("market_regime") != "risk_on":
        lines.extend(["- 当前为 risk_off：所有模拟权重为 0%，状态为“空仓观察”。", ""])
    if write_df.empty:
        lines.extend(["暂无综合严选观察标的。", ""])
    else:
        lines.append("| 排名 | 代码 | 名称 | 统一分 | Pro | AKQ | 买点状态 | 风险 | Sequoia-X | 模拟权重 |")
        lines.append("| ---: | --- | --- | ---: | --- | --- | --- | --- | --- | ---: |")
        for _, row in write_df.iterrows():
            lines.append(
                f"| {int(pd.to_numeric(row.get('position_rank', 0), errors='coerce') or 0)} | {row.get('stock_code', '')} | "
                f"{row.get('stock_name', '')} | {float(pd.to_numeric(row.get('unified_watchlist_score', 0), errors='coerce') or 0):.2f} | "
                f"{row.get('professional_level', '')}/{float(pd.to_numeric(row.get('professional_score', 0), errors='coerce') or 0):.1f} | "
                f"{row.get('akquant_factor_level', '')}/{float(pd.to_numeric(row.get('akquant_factor_score', 0), errors='coerce') or 0):.1f} | "
                f"{row.get('buy_point_status', '')} | {row.get('risk_flags', '') or '无'} | "
                f"{'是' if bool(row.get('sequoia_hit')) else '否'} | "
                f"{float(pd.to_numeric(row.get('simulated_weight', 0), errors='coerce') or 0) * 100:.0f}% |"
            )
        lines.extend(["", "## 入选依据", ""])
        for _, row in write_df.iterrows():
            lines.append(f"- {row.get('stock_name', '')}（{row.get('stock_code', '')}）：{row.get('selection_reason', '')}")
    lines.extend(
        [
            "",
            "## 完整列表路径",
            "",
            f"- 综合严选观察池：`{UNIFIED_WATCHLIST_CSV}`",
            "- professional 完整列表：`outputs/professional_signals.csv`",
            "- AKQ 完整列表：`outputs/akquant_factor_scores.csv`",
            "- Sequoia-X 命中结果：`outputs/sequoia_result_enriched.csv`",
        ]
    )
    UNIFIED_WATCHLIST_MD.write_text("\n".join(lines), encoding="utf-8")


def render_observation_report(pool: pd.DataFrame, paper_df: pd.DataFrame, market: dict[str, Any], status: dict[str, Any]) -> None:
    """写出每日观察报告和 paper trading 报告。"""

    lines = [
        "# 每日策略观察与模拟跟踪",
        "",
        f"- 生成时间：{status['generated_at']}",
        f"- 可用行情日期：{market.get('latest_date') or '未知'}",
        f"- 市场状态：{market.get('market_regime')}",
        f"- 市场判断：{market.get('reason')}",
        f"- 全市场覆盖股票数：{market.get('stock_count')}",
        "",
        "> 本章节只用于模型观察和模拟跟踪，不构成投资建议，不做自动交易，不做实盘下单。",
        "",
        "## 一、综合严选观察池 Top10",
        "",
    ]
    if market.get("market_regime") != "risk_on":
        lines.extend(
            [
                "- 当前为 risk_off：按规则空仓观察，所有模拟权重为 0%。",
                "- 仍列出综合严选观察池，用于后续模型跟踪，不输出交易指令。",
                "",
            ]
        )
    if pool.empty:
        lines.extend(["今日没有满足综合严选观察池的标的。", ""])
    else:
        lines.append("| 排名 | 代码 | 名称 | 统一分 | Pro | AKQ | 买点状态 | 风险 | Sequoia-X | 权重 |")
        lines.append("| ---: | --- | --- | ---: | --- | --- | --- | --- | --- | ---: |")
        for _, row in pool.iterrows():
            stock_name = row.get("stock_name") or row.get("stock_name_akq") or ""
            lines.append(
                f"| {int(row['position_rank'])} | {row['stock_code']} | {stock_name} | "
                f"{float(row.get('unified_watchlist_score', 0)):.2f} | "
                f"{row.get('professional_level', '')}/{float(row.get('professional_score', 0)):.1f} | "
                f"{row.get('akquant_factor_level', '')}/{float(row.get('akquant_factor_score', 0)):.1f} | "
                f"{row.get('buy_point_status', '')} | {row.get('risk_flags', '') or '无'} | "
                f"{'是' if bool(row.get('sequoia_hit')) else '否'} | "
                f"{float(row.get('simulated_weight', 0)) * 100:.0f}% |"
            )
        lines.append("")

    lines.extend(
        [
            "## 二、买点观察规则",
            "",
            "- risk_on 才进入模拟跟踪；risk_off 只做空仓观察。",
            "- 不追涨停，不把涨停无法买入样本作为模拟开仓对象。",
            "- 不观察距离 MA20 过远的高位追涨形态，优先等待回踩确认。",
            "- 优先强势回踩、缩量企稳、突破后回踩。",
            "- 默认观察 5 个交易日。",
            "- 最多模拟跟踪 5 只，每只模拟权重 20%。",
            "",
            "## 三、卖出与降级规则",
            "",
            "- 跌破 MA10：观察等级降级，暂停新增模拟仓位。",
            "- 相对观察价回撤达到 -5%：风险退出模拟跟踪。",
            "- 市场转为 risk_off：空仓观察，不新增模拟仓位。",
            "- 超过 5 个交易日仍未延续强势：退出本轮观察，等待新信号。",
            "",
            "## 四、模拟跟踪说明",
            "",
            f"- paper trading 账本：`{PAPER_SIGNALS_CSV}`",
            f"- 当前累计观察记录：{len(paper_df)}",
            "- 本账本仅用于模型跟踪，不代表真实持仓，不连接券商账户。",
        ]
    )
    OBSERVATION_MD.write_text("\n".join(lines), encoding="utf-8")

    report_lines = [
        "# Paper Trading 模拟跟踪报告",
        "",
        f"- 生成时间：{status['generated_at']}",
        f"- 账本路径：`{PAPER_SIGNALS_CSV}`",
        f"- 记录数：{len(paper_df)}",
        "",
        "> 模拟跟踪不构成投资建议，不做自动交易，不做实盘下单。",
        "",
    ]
    if paper_df.empty:
        report_lines.append("暂无模拟跟踪记录。")
    else:
        summary_df = summarize_paper_returns(paper_df)
        report_lines.extend(
            [
                "## 收益统计（剔除异常与空仓观察）",
                "",
                f"- 异常收益阈值：单票未来收益超过 ±{MAX_FORWARD_RETURN_PCT:.0f}% 标记为 abnormal_return，不纳入平均值。",
                "- risk_off 空仓观察、模拟权重为 0 的记录不计入模拟持仓收益。",
                "- return_Nd 字段单位为百分数点，例如 2.34 表示 2.34%。",
                "",
            ]
        )
        if summary_df.empty:
            report_lines.append("- 暂无可统计样本。")
        else:
            report_lines.append("| 周期 | 总样本 | 有效样本 | 异常样本 | 空仓排除 | 清洗后平均收益 |")
            report_lines.append("| --- | ---: | ---: | ---: | ---: | ---: |")
            for _, item in summary_df.iterrows():
                avg = item.get("avg_return_after_clean_pct", "")
                avg_text = "暂无" if avg == "" else f"{float(avg):.2f}%"
                report_lines.append(
                    f"| {item['horizon']} | {item['total_sample_count']} | {item['valid_sample_count']} | "
                    f"{item['abnormal_sample_count']} | {item['excluded_risk_off_count']} | {avg_text} |"
                )
        report_lines.extend(["", "## 最近记录", ""])
        recent = paper_df.head(20).copy()
        report_lines.append("| 日期 | 代码 | 名称 | 状态 | 权重 | 1日 | 1日异常 | 3日 | 5日 | 10日 |")
        report_lines.append("| --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: | ---: |")
        for _, row in recent.iterrows():
            abnormal_1d = str(row.get("abnormal_return_1d", "")).lower() in {"true", "1", "yes"}
            r1 = format_report_value(row.get("return_1d", ""))
            r3 = format_report_value(row.get("return_3d", ""))
            r5 = format_report_value(row.get("return_5d", ""))
            r10 = format_report_value(row.get("return_10d", ""))
            report_lines.append(
                f"| {row.get('signal_date', '')} | {row.get('stock_code', '')} | {row.get('stock_name', '')} | "
                f"{row.get('paper_status', '')} | {float(pd.to_numeric(row.get('simulated_weight', 0), errors='coerce') or 0) * 100:.0f}% | "
                f"{r1} | {'是' if abnormal_1d else '否'} | {r3} | {r5} | {r10} |"
            )
    PAPER_REPORT_MD.write_text("\n".join(report_lines), encoding="utf-8")


def main() -> int:
    """主入口。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        price_df, akq_df, professional_df, sequoia_df = load_inputs()
        valid_info = latest_valid_market_date(price_df)
        latest_valid_date = pd.to_datetime(valid_info["latest_valid_date"], errors="coerce")
        if pd.notna(latest_valid_date):
            price_df = price_df[price_df["date"] <= latest_valid_date].copy()
        valid_dates = set(price_df.groupby("date")["stock_code"].nunique().loc[lambda s: s >= valid_info["coverage_threshold"]].index.strftime("%Y-%m-%d"))
        market = build_market_timing(price_df)
        market.update(valid_info)
        pool = build_observation_pool(price_df, akq_df, professional_df, sequoia_df, market)
        paper_df = update_paper_trading(pool, price_df, valid_dates=valid_dates)
        status = {
            "generated_at": now_text(),
            "success": True,
            "inputs": {
                "price_cache": str(PRICE_CACHE_CSV),
                "akquant_factor_scores": str(AKQ_FACTOR_CSV),
                "professional_signals": str(PROFESSIONAL_SIGNALS_CSV),
                "sequoia_result_enriched": str(SEQUOIA_ENRICHED_CSV),
            },
            "outputs": {
                "daily_strategy_observation_md": str(OBSERVATION_MD),
                "daily_strategy_observation_json": str(OBSERVATION_JSON),
                "paper_trading_report_md": str(PAPER_REPORT_MD),
                "paper_trading_signals_csv": str(PAPER_SIGNALS_CSV),
                "unified_watchlist_csv": str(UNIFIED_WATCHLIST_CSV),
                "unified_watchlist_md": str(UNIFIED_WATCHLIST_MD),
            },
            "market": market,
            "observation_count": int(len(pool)),
            "simulated_position_count": int((pool.get("simulated_weight", pd.Series(dtype=float)).astype(float) > 0).sum()) if not pool.empty else 0,
            "paper_trading_rows": int(len(paper_df)),
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
                "daily_report_integration": True,
            },
        }
        OBSERVATION_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        write_unified_watchlist(pool, market, status)
        render_observation_report(pool, paper_df, market, status)
        print(f"每日策略观察报告已生成：{OBSERVATION_MD}")
        print(f"综合严选观察池 CSV 已生成：{UNIFIED_WATCHLIST_CSV}")
        print(f"综合严选观察池 Markdown 已生成：{UNIFIED_WATCHLIST_MD}")
        print(f"Paper trading 账本已更新：{PAPER_SIGNALS_CSV}")
        print(f"Paper trading 报告已生成：{PAPER_REPORT_MD}")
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
            },
        }
        OBSERVATION_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        OBSERVATION_MD.write_text(
            "\n".join(
                [
                    "# 每日策略观察与模拟跟踪",
                    "",
                    "本次生成失败。",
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
        print(f"每日策略观察生成失败，已写入报告：{OBSERVATION_MD}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
