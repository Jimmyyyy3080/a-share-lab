"""基于全市场行情缓存的补充观察池扫描器。

本模块读取 outputs/full_market_recent_price_cache.csv，扫描 Sequoia-X 原生策略之外的补充观察池。
它不修改 Sequoia-X 源码，不写入数据库，不做自动交易，不做实盘下单。
"""

from __future__ import annotations

import argparse
import csv
import os
from pathlib import Path
import sys
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from qq_bot.adjusted_prices import PriceBasisRouter, PriceBasisSelection, create_price_basis_router, expected_raw_latest_date
from qq_bot.config import DATA_FRESHNESS_PATH
from validate_price_cache import validate_cache


FULL_MARKET_CACHE = PROJECT_ROOT / "outputs" / "full_market_recent_price_cache.csv"
STOCK_BASIC_CACHE = PROJECT_ROOT / "data" / "stock_basic_cache.csv"
SEQUOIA_ENRICHED_CSV = PROJECT_ROOT / "outputs" / "sequoia_result_enriched.csv"
OUTPUT_CSV = PROJECT_ROOT / "outputs" / "cache_based_candidates.csv"
OUTPUT_MD = PROJECT_ROOT / "outputs" / "cache_based_candidates.md"
FINAL_WATCHLIST_CSV = PROJECT_ROOT / "outputs" / "final_watchlist.csv"
FINAL_WATCHLIST_MD = PROJECT_ROOT / "outputs" / "final_watchlist.md"
CHAN_STRUCTURE_CSV = PROJECT_ROOT / "outputs" / "chan_structure_scores.csv"

MIN_AMOUNT = 50_000_000
TOP_OUTPUT_LIMIT = 300
CORE_LIMIT = 10
SECONDARY_LIMIT = 20
BACKUP_LIMIT = 20
EXCLUDED_LIMIT = 10


def ensure_price_cache_valid(path: Path, frame: pd.DataFrame | None = None) -> None:
    """扫描缓存前先校验价格口径；失败时停止生成观察池。"""
    if frame is not None:
        if frame.duplicated(["stock_code", "date"]).any():
            raise RuntimeError("行情缓存价格校验失败：存在重复键。")
        invalid = (
            (frame["close"] <= 0)
            | (frame["low"] > frame["high"])
            | (frame["open"] < frame["low"])
            | (frame["open"] > frame["high"])
            | (frame["close"] < frame["low"])
            | (frame["close"] > frame["high"])
        )
        if bool(invalid.fillna(True).any()):
            raise RuntimeError("行情缓存价格校验失败：价格结构异常。")
        return
    payload = validate_cache(path, write_outputs=True)
    if not payload.get("is_valid"):
        raise RuntimeError("行情缓存价格校验失败，请先修复价格口径。")


def select_calculation_price_basis(
    *,
    router: PriceBasisRouter | None = None,
    expected_latest_date: str = "",
) -> PriceBasisSelection:
    selected_router = router or create_price_basis_router()
    expected = expected_latest_date or expected_raw_latest_date(DATA_FRESHNESS_PATH)
    return selected_router.for_calculation(expected_latest_date=expected)


def read_stock_basic() -> dict[str, dict[str, str]]:
    """读取股票名称、行业、板块缓存。"""
    if not STOCK_BASIC_CACHE.exists():
        return {}
    with STOCK_BASIC_CACHE.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return {(row.get("stock_code") or "").zfill(6): row for row in reader if row.get("stock_code")}


def read_sequoia_codes() -> set[str]:
    """读取 Sequoia-X 原始策略命中股票，用于区分来源。"""
    if not SEQUOIA_ENRICHED_CSV.exists():
        return set()
    df = pd.read_csv(SEQUOIA_ENRICHED_CSV, dtype=str).fillna("")
    if "stock_code" not in df.columns:
        return set()
    return {str(code).zfill(6) for code in df["stock_code"].tolist() if str(code).strip()}


def read_chan_summary() -> dict[str, str]:
    """读取 Sequoia-X 原始候选的缠论近似结构摘要。"""
    if not CHAN_STRUCTURE_CSV.exists():
        return {}
    df = pd.read_csv(CHAN_STRUCTURE_CSV, dtype=str).fillna("")
    if "stock_code" not in df.columns:
        return {}
    result: dict[str, str] = {}
    for _, row in df.iterrows():
        code = str(row.get("stock_code", "")).zfill(6)
        summary = row.get("chan_structure_summary") or row.get("breakout_interpretation") or "缠论近似结构待补充"
        if code:
            result[code] = summary
    return result


def load_cache(path: Path, *, max_trade_dates: int = 260, chunksize: int = 250_000) -> pd.DataFrame:
    """读取全市场行情缓存。"""
    if not path.exists():
        raise FileNotFoundError(f"未找到全市场行情缓存：{path}")
    required = {"stock_code", "date", "open", "high", "low", "close", "volume", "amount"}
    header = pd.read_csv(path, nrows=0)
    missing = required - set(header.columns)
    if missing:
        raise RuntimeError(f"全市场行情缓存缺少字段：{sorted(missing)}")
    dates: set[str] = set()
    for chunk in pd.read_csv(path, usecols=["date"], chunksize=max(1, int(chunksize))):
        dates.update(chunk["date"].dropna().astype(str).str[:10].tolist())
    selected_dates = set(sorted(dates)[-max(1, int(max_trade_dates)) :])
    usecols = ["stock_code", "date", "open", "high", "low", "close", "volume", "amount"]
    frames: list[pd.DataFrame] = []
    for chunk in pd.read_csv(path, usecols=usecols, dtype={"stock_code": str}, chunksize=max(1, int(chunksize))):
        work = chunk[chunk["date"].astype(str).str[:10].isin(selected_dates)].copy()
        if not work.empty:
            frames.append(work)
    df = pd.concat(frames, ignore_index=True).fillna("") if frames else pd.DataFrame(columns=usecols)
    df["stock_code"] = df["stock_code"].astype(str).str.zfill(6)
    for col in ["open", "high", "low", "close", "volume", "amount"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["close"]).sort_values(["stock_code", "date"]).reset_index(drop=True)
    df.attrs["loaded_trade_date_count"] = len(selected_dates)
    return df


def ema(series: pd.Series, span: int) -> pd.Series:
    """计算 EMA。"""
    return series.ewm(span=span, adjust=False).mean()


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """计算 RSI。"""
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.mask(loss == 0)
    result = 100 - 100 / (1 + rs)
    result = result.mask((loss == 0) & (gain > 0), 100.0)
    result = result.mask((loss == 0) & (gain == 0), 50.0)
    return result


def pct_change(close: pd.Series, period: int) -> float | None:
    """按交易日数量计算涨跌幅。"""
    if len(close) <= period or close.iloc[-period - 1] == 0:
        return None
    return (float(close.iloc[-1]) / float(close.iloc[-period - 1]) - 1) * 100


def compute_rps_maps(df: pd.DataFrame, periods: tuple[int, ...] = (20, 60, 120)) -> dict[int, dict[str, float | None]]:
    """基于全市场缓存计算 RPS 横截面排名。"""
    result: dict[int, dict[str, float | None]] = {}
    base = df[["stock_code", "date", "close"]].copy()
    for period in periods:
        work = base.copy()
        work[f"pct_{period}"] = work.groupby("stock_code")["close"].pct_change(periods=period)
        latest_all = work.sort_values(["stock_code", "date"]).groupby("stock_code").tail(1)
        latest = latest_all.dropna(subset=[f"pct_{period}"]).copy()
        latest[f"rps_{period}"] = latest[f"pct_{period}"].rank(pct=True) * 100
        period_map = {str(row["stock_code"]): float(row[f"rps_{period}"]) for _, row in latest.iterrows()}
        for code in latest_all["stock_code"].astype(str).tolist():
            period_map.setdefault(code, None)
        result[period] = period_map
    return result


def macd_status(close: pd.Series) -> tuple[str, float, float, float]:
    """计算 MACD 状态。"""
    dif = ema(close, 12) - ema(close, 26)
    dea = ema(dif, 9)
    bar = 2 * (dif - dea)
    status = "多头" if dif.iloc[-1] > dea.iloc[-1] else "空头"
    if len(dif) >= 2 and dif.iloc[-2] <= dea.iloc[-2] and dif.iloc[-1] > dea.iloc[-1]:
        status = "金叉"
    elif len(dif) >= 2 and dif.iloc[-2] >= dea.iloc[-2] and dif.iloc[-1] < dea.iloc[-1]:
        status = "死叉"
    return status, float(dif.iloc[-1]), float(dea.iloc[-1]), float(bar.iloc[-1])


def candidate_level(score: float, risk_flags: list[str]) -> str:
    """根据评分和风险标记给出观察层级。"""
    if any(flag in risk_flags for flag in ["ST风险", "跌破MA60", "成交额过低"]):
        return "剔除池"
    if score >= 60:
        return "重点观察池"
    if score >= 50:
        return "普通观察池"
    return "备选观察"


def analyze_one(code: str, g: pd.DataFrame, basic: dict[str, dict[str, str]], rps_maps: dict[int, dict[str, float | None]], sequoia_codes: set[str]) -> dict[str, Any] | None:
    """分析单只股票是否进入缓存补充观察池。"""
    if len(g) < 60:
        return None
    g = g.sort_values("date").reset_index(drop=True)
    close = g["close"]
    volume = g["volume"]
    latest = g.iloc[-1]
    stock_name = basic.get(code, {}).get("stock_name", code)
    industry = basic.get(code, {}).get("industry", "待补充")
    sector = basic.get(code, {}).get("sector", "待人工确认")

    ma5 = close.rolling(5).mean().iloc[-1]
    ma10 = close.rolling(10).mean().iloc[-1]
    ma20 = close.rolling(20).mean().iloc[-1]
    ma60 = close.rolling(60).mean().iloc[-1]
    high20 = g["high"].tail(20).max()
    vol20 = volume.tail(20).mean()
    close_now = float(latest["close"])
    amount = float(latest.get("amount", 0) or 0)
    pct20 = pct_change(close, 20)
    pct60 = pct_change(close, 60)
    rps20 = rps_maps[20].get(code)
    rps60 = rps_maps[60].get(code)
    rps120 = rps_maps[120].get(code)
    rsi14 = float(rsi(close, 14).iloc[-1])
    macd, _, _, _ = macd_status(close)
    distance_high20 = (close_now / float(high20) - 1) * 100 if high20 else -999
    vol_ratio = float(latest["volume"] / vol20) if vol20 else 0
    close_above_ma20 = bool(close_now > ma20)
    close_below_ma60 = bool(close_now < ma60)
    ma_full_bullish = bool(ma5 > ma10 > ma20 > ma60)
    near_high20 = bool(distance_high20 >= -8)
    volume_breakout = bool(close_now >= float(high20) * 0.995 and vol_ratio > 1.3)
    pullback_ma20_holding = bool(abs(close_now / float(ma20) - 1) <= 0.04 and close_now >= ma20 * 0.98) if ma20 else False

    candidate_types: list[str] = []
    reasons: list[str] = []
    score = 0.0

    if ((rps20 is not None and rps20 > 90) or (rps60 is not None and rps60 > 90)) and distance_high20 >= -8 and amount >= MIN_AMOUNT:
        candidate_types.append("RPS强势突破候选")
        reasons.append("RPS20 或 RPS60 位于全市场前 10%，且距离20日高点不超过8%。")
        score += 28

    if ma5 > ma10 > ma20 > ma60 and close_now > ma20 and macd in {"多头", "金叉"}:
        candidate_types.append("均线多头候选")
        reasons.append("MA5 > MA10 > MA20 > MA60，收盘价位于 MA20 上方，MACD 为多头。")
        score += 24

    if close_now >= float(high20) * 0.995 and vol_ratio > 1.3:
        candidate_types.append("放量突破候选")
        reasons.append("收盘价突破或接近近20日高点，且成交量超过20日均量的1.3倍。")
        score += 24

    near_ma20 = abs(close_now / float(ma20) - 1) <= 0.04 if ma20 else False
    if rps60 is not None and rps60 > 80 and near_ma20 and rsi14 <= 75:
        candidate_types.append("回调观察候选")
        reasons.append("RPS60 强势，价格回踩 MA20 附近，RSI 未超过75。")
        score += 20

    risk_flags: list[str] = []
    if "ST" in stock_name.upper():
        risk_flags.append("ST风险")
    if pct20 is not None and pct20 > 45:
        risk_flags.append("20日涨幅过热")
    if pct20 is not None and pct20 > 45 and vol_ratio > 2.5:
        risk_flags.append("20日涨幅过高且放量异常")
        score -= 12
    if rsi14 > 85:
        risk_flags.append("RSI>85")
        score -= 10
    elif pct20 is not None and pct20 > 40 and rsi14 > 80:
        risk_flags.append("20日涨幅过高且RSI>80")
        score -= 12
    if amount < MIN_AMOUNT:
        risk_flags.append("成交额过低")
        score -= 10
    if close_now < ma60:
        risk_flags.append("跌破MA60")
        score -= 10
    rps20_falling = False
    if len(g) > 25:
        recent20 = close.iloc[-1] / close.iloc[-21] - 1 if close.iloc[-21] else 0
        prev20 = close.iloc[-6] / close.iloc[-26] - 1 if close.iloc[-26] else recent20
        rps20_falling = recent20 < prev20
    if macd == "死叉" and rps20_falling:
        risk_flags.append("MACD死叉且RPS20转弱")
        score -= 8
    if macd == "死叉":
        risk_flags.append("MACD死叉")
    if not close_above_ma20:
        risk_flags.append("收盘价低于MA20")
    if not ma_full_bullish and score < 60:
        risk_flags.append("结构不完整")
    if vol_ratio < 0.75 and "放量突破候选" not in candidate_types:
        risk_flags.append("量能不足")

    if not candidate_types:
        return None

    score = max(min(score, 100), 0)
    source_relation = "Sequoia-X原始策略与缓存扫描重合" if code in sequoia_codes else "仅缓存扫描命中"
    return {
        "stock_code": code,
        "stock_name": stock_name,
        "industry": industry,
        "sector": sector,
        "candidate_type": "、".join(candidate_types),
        "close": round(close_now, 3),
        "amount": round(amount, 3),
        "pct_20d": "" if pct20 is None else round(float(pct20), 3),
        "pct_60d": "" if pct60 is None else round(float(pct60), 3),
        "rps20": "" if rps20 is None else round(float(rps20), 3),
        "rps60": "" if rps60 is None else round(float(rps60), 3),
        "rps120": "" if rps120 is None else round(float(rps120), 3),
        "ma_structure": "多头排列" if ma5 > ma10 > ma20 > ma60 else "非完整多头",
        "macd_status": macd,
        "rsi14": round(rsi14, 3),
        "volume_status": f"量比20日均量 {vol_ratio:.2f}x",
        "risk_flags": "、".join(risk_flags) if risk_flags else "暂未触发主要风险剔除项",
        "candidate_score": round(score, 2),
        "candidate_level": candidate_level(score, risk_flags),
        "reason": "；".join(reasons),
        "source_relation": source_relation,
        "close_above_ma20": close_above_ma20,
        "close_below_ma60": close_below_ma60,
        "ma_full_bullish": ma_full_bullish,
        "near_high20": near_high20,
        "volume_breakout": volume_breakout,
        "pullback_ma20_holding": pullback_ma20_holding,
        "macd_bearish_dead_cross": bool(macd == "死叉"),
        "rps20_falling": bool(rps20_falling),
    }


def split_risk_flags(value: Any) -> list[str]:
    """把风险标记字符串拆成列表。"""
    text = str(value or "")
    if not text or text == "暂未触发主要风险剔除项":
        return []
    return [item for item in text.split("、") if item]


def has_st_risk(row: pd.Series) -> bool:
    """判断是否为 ST 或 *ST。"""
    return "ST" in str(row.get("stock_name", "")).upper() or "ST风险" in split_risk_flags(row.get("risk_flags"))


def as_float(value: Any, default: float = 0.0) -> float:
    """安全转换浮点数。"""
    try:
        if value == "" or pd.isna(value):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def as_bool(value: Any) -> bool:
    """把 CSV/布尔值转换为 bool。"""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "是", "yes"}


def classify_watchlist(row: pd.Series) -> str:
    """按二次筛选规则划分最终观察池层级。"""
    score = as_float(row.get("candidate_score"))
    amount = as_float(row.get("amount"))
    pct20 = as_float(row.get("pct_20d"))
    rsi14 = as_float(row.get("rsi14"))
    rps20 = as_float(row.get("rps20"))
    rps60 = as_float(row.get("rps60"))
    risk_flags = split_risk_flags(row.get("risk_flags"))
    macd = str(row.get("macd_status", ""))
    close_above_ma20 = as_bool(row.get("close_above_ma20"))
    close_below_ma60 = as_bool(row.get("close_below_ma60"))
    ma_full_bullish = as_bool(row.get("ma_full_bullish"))
    volume_breakout = as_bool(row.get("volume_breakout"))
    pullback_ma20_holding = as_bool(row.get("pullback_ma20_holding"))
    rps20_falling = as_bool(row.get("rps20_falling"))

    # 剔除池优先判断，避免明显风险股票进入观察列表。
    if (
        has_st_risk(row)
        or amount < MIN_AMOUNT
        or close_below_ma60
        or (macd == "死叉" and rps20_falling)
        or rsi14 > 85
        or (pct20 > 45 and "20日涨幅过高且放量异常" in risk_flags)
    ):
        return "excluded_pool"

    strong_signal = (
        rps20 > 90
        or rps60 > 90
        or ma_full_bullish
        or volume_breakout
        or pullback_ma20_holding
    )
    if (
        score >= 60
        and amount >= MIN_AMOUNT
        and close_above_ma20
        and macd != "死叉"
        and rsi14 < 78
        and pct20 < 45
        and strong_signal
    ):
        return "core_watchlist"

    if (
        score >= 50
        and not has_st_risk(row)
        and not close_below_ma60
        and len(risk_flags) <= 2
        and "收盘价低于MA20" not in risk_flags
    ):
        return "secondary_watchlist"

    if score >= 40:
        return "backup_watchlist"
    return "excluded_pool"


def next_day_watch_point(row: pd.Series) -> str:
    """生成下一交易日观察要点。"""
    level = row.get("watchlist_level")
    if level == "core_watchlist":
        return "重点观察量能是否延续、能否站稳 MA20/近20日高位，以及是否出现高位放量回落。"
    if level == "secondary_watchlist":
        return "观察是否补量、均线结构是否继续改善，并核实风险标记是否消退。"
    if level == "backup_watchlist":
        return "等待结构修复或回踩确认，暂不把单日强势视为稳定信号。"
    return "剔除或暂缓观察，重点复核 ST、破位、过热、低流动性或 MACD 转弱风险。"


def write_final_watchlist(rows: list[dict[str, Any]], chan_summary: dict[str, str]) -> None:
    """写出最终精选观察池 CSV 和 Markdown。"""
    source = pd.DataFrame(rows)
    FINAL_WATCHLIST_CSV.parent.mkdir(parents=True, exist_ok=True)
    if source.empty:
        final = pd.DataFrame(
            columns=[
                "stock_code",
                "stock_name",
                "industry",
                "sector",
                "watchlist_level",
                "candidate_score",
                "close",
                "amount",
                "pct_20d",
                "pct_60d",
                "rps20",
                "rps60",
                "rps120",
                "ma_structure",
                "macd_status",
                "rsi14",
                "volume_status",
                "chan_structure",
                "risk_flags",
                "reason",
                "next_day_watch_point",
            ]
        )
    else:
        source["watchlist_level"] = source.apply(classify_watchlist, axis=1)
        source["chan_structure"] = source["stock_code"].map(chan_summary).fillna("缓存扫描股票未进入 Sequoia-X 原始候选，缠论近似结构待人工复核。")
        source["next_day_watch_point"] = source.apply(next_day_watch_point, axis=1)
        final_columns = [
            "stock_code",
            "stock_name",
            "industry",
            "sector",
            "watchlist_level",
            "candidate_score",
            "close",
            "amount",
            "pct_20d",
            "pct_60d",
            "rps20",
            "rps60",
            "rps120",
            "ma_structure",
            "macd_status",
            "rsi14",
            "volume_status",
            "chan_structure",
            "risk_flags",
            "reason",
            "next_day_watch_point",
            "source_relation",
        ]
        order = {
            "core_watchlist": 0,
            "secondary_watchlist": 1,
            "backup_watchlist": 2,
            "excluded_pool": 3,
        }
        source["_order"] = source["watchlist_level"].map(order).fillna(9)
        final = source.sort_values(["_order", "candidate_score"], ascending=[True, False])[final_columns]
    final.to_csv(FINAL_WATCHLIST_CSV, index=False, encoding="utf-8-sig")

    level_titles = {
        "core_watchlist": ("重点观察池", CORE_LIMIT),
        "secondary_watchlist": ("普通观察池", SECONDARY_LIMIT),
        "backup_watchlist": ("备选观察池", BACKUP_LIMIT),
        "excluded_pool": ("剔除池", EXCLUDED_LIMIT),
    }
    lines = [
        "# 最终综合观察池",
        "",
        "本文件是基于 Sequoia-X 原生策略、full_market_recent_price_cache.csv 缓存补充扫描、技术结构和风险标记的二次筛选结果。",
        "Sequoia-X 原生策略命中是原始量化信号；缓存扫描补充观察池是基于 full_market_recent_price_cache.csv 的二次扫描；final_watchlist 是综合筛选后的观察池。",
        "本文件只用于研究复盘和观察池，不构成投资建议，不做自动交易，不做实盘下单。",
        "",
        "- 完整列表：`outputs/final_watchlist.csv`",
        f"- 重点观察池上限：{CORE_LIMIT} 只",
        f"- 普通观察池上限：{SECONDARY_LIMIT} 只",
        f"- 备选观察池上限：{BACKUP_LIMIT} 只",
        f"- 剔除池展示典型风险案例：{EXCLUDED_LIMIT} 只",
        "",
    ]
    if final.empty:
        lines.extend(["## 重点观察池", "", "- 当前无满足二次筛选条件的股票。"])
    else:
        counts = final["watchlist_level"].value_counts().to_dict()
        lines.extend(
            [
                "## 分层统计",
                "",
                f"- 重点观察池：{counts.get('core_watchlist', 0)} 只",
                f"- 普通观察池：{counts.get('secondary_watchlist', 0)} 只",
                f"- 备选观察池：{counts.get('backup_watchlist', 0)} 只",
                f"- 剔除池：{counts.get('excluded_pool', 0)} 只",
                "",
            ]
        )
        for level, (title, limit) in level_titles.items():
            level_df = final[final["watchlist_level"] == level].head(limit)
            lines.extend([f"## {title}", ""])
            if level_df.empty:
                lines.append("- 暂无。")
            else:
                if level == "excluded_pool":
                    lines.append("以下仅展示典型风险案例，完整剔除列表见 CSV。")
                    lines.append("")
                for _, row in level_df.iterrows():
                    lines.extend(
                        [
                            f"### {row['stock_name']}（{row['stock_code']}）",
                            "",
                            f"- 行业/板块：{row['industry']} / {row['sector']}",
                            f"- 评分/收盘价/成交额：{row['candidate_score']} / {row['close']} / {row['amount']}",
                            f"- 20日/60日涨跌幅：{row['pct_20d']}% / {row['pct_60d']}%",
                            f"- RPS20/RPS60/RPS120：{row['rps20']} / {row['rps60']} / {row['rps120']}",
                            f"- 均线/MACD/RSI：{row['ma_structure']} / {row['macd_status']} / {row['rsi14']}",
                            f"- 量能状态：{row['volume_status']}",
                            f"- 缠论结构：{row['chan_structure']}",
                            f"- 风险标记：{row['risk_flags']}",
                            f"- 入选或剔除原因：{row['reason']}",
                            f"- 次日观察点：{row['next_day_watch_point']}",
                            "",
                        ]
                    )
    FINAL_WATCHLIST_MD.write_text("\n".join(lines), encoding="utf-8")


def write_outputs(rows: list[dict[str, Any]], sequoia_codes: set[str]) -> None:
    """写出 CSV 和 Markdown。"""
    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values(["candidate_level", "candidate_score"], ascending=[True, False])
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")

    lines = [
        "# 缓存行情补充观察池",
        "",
        "以下为基于全市场行情缓存的补充观察池，不属于 Sequoia-X 原生策略输出。",
        "本模块只做研究筛选，不做自动交易，不做实盘下单，不构成投资建议。",
        "",
        f"- Sequoia-X 原始策略命中股票数：{len(sequoia_codes)}",
        f"- 缓存扫描命中股票数：{len(rows)}",
        "",
    ]
    if out.empty:
        lines.extend(["## 无补充候选", "", "当前缓存行情扫描未发现满足条件的补充候选。"])
    else:
        overlap = out[out["source_relation"] == "Sequoia-X原始策略与缓存扫描重合"]
        cache_only = out[out["source_relation"] == "仅缓存扫描命中"]
        lines.extend(
            [
                "## Sequoia-X 原始策略命中",
                "",
                "Sequoia-X 原始策略结果见 `outputs/sequoia_result_enriched.csv`，缓存扫描不会替代原生策略。",
                "",
                "## 两者重合的股票",
                "",
            ]
        )
        if overlap.empty:
            lines.append("- 暂无重合股票。")
        else:
            for _, row in overlap.head(50).iterrows():
                lines.append(f"- {row['stock_name']}（{row['stock_code']}）：{row['candidate_type']}，评分 {row['candidate_score']}，{row['reason']}")
        lines.extend(["", "## 只由缓存扫描选出的股票", ""])
        for _, row in cache_only.head(TOP_OUTPUT_LIMIT).iterrows():
            lines.extend(
                [
                    f"### {row['stock_name']}（{row['stock_code']}）",
                    "",
                    f"- 行业/板块：{row['industry']} / {row['sector']}",
                    f"- 候选类型：{row['candidate_type']}",
                    f"- 收盘价/成交额：{row['close']} / {row['amount']}",
                    f"- 20日/60日涨跌幅：{row['pct_20d']}% / {row['pct_60d']}%",
                    f"- RPS20/RPS60/RPS120：{row['rps20']} / {row['rps60']} / {row['rps120']}",
                    f"- 均线/MACD/RSI：{row['ma_structure']} / {row['macd_status']} / {row['rsi14']}",
                    f"- 量能状态：{row['volume_status']}",
                    f"- 风险标记：{row['risk_flags']}",
                    f"- 观察层级：{row['candidate_level']}，评分：{row['candidate_score']}",
                    f"- 入选原因：{row['reason']}",
                    "",
                ]
            )
    OUTPUT_MD.write_text("\n".join(lines), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="基于全市场缓存扫描补充观察池")
    parser.add_argument("--input", default=str(FULL_MARKET_CACHE), help="全市场行情缓存 CSV")
    return parser.parse_args()


def main() -> int:
    """主入口。"""
    args = parse_args()
    max_trade_dates = int(os.environ.get("PROFESSIONAL_SIGNAL_MAX_TRADE_DATES", "260") or "260")
    if Path(args.input).resolve() == FULL_MARKET_CACHE.resolve():
        price_selection = select_calculation_price_basis()
    else:
        price_selection = PriceBasisSelection(
            path=Path(args.input),
            basis="custom",
            status="degraded",
            source="manual_input",
            reason="Explicit diagnostic input path.",
        )
    df = load_cache(price_selection.path, max_trade_dates=max_trade_dates)
    df.attrs["price_basis"] = price_selection.basis
    df.attrs["adjust_status"] = price_selection.status
    df.attrs["adjustment_source"] = price_selection.source
    ensure_price_cache_valid(price_selection.path, df)
    basic = read_stock_basic()
    sequoia_codes = read_sequoia_codes()
    chan_summary = read_chan_summary()
    rps_maps = compute_rps_maps(df)
    rows = []
    for code, group in df.groupby("stock_code"):
        row = analyze_one(str(code), group, basic, rps_maps, sequoia_codes)
        if row:
            rows.append(row)
    write_outputs(rows, sequoia_codes)
    write_final_watchlist(rows, chan_summary)
    print(f"缓存补充观察池 CSV 已生成：{OUTPUT_CSV}")
    print(f"缓存补充观察池 Markdown 已生成：{OUTPUT_MD}")
    print(f"最终综合观察池 CSV 已生成：{FINAL_WATCHLIST_CSV}")
    print(f"最终综合观察池 Markdown 已生成：{FINAL_WATCHLIST_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
