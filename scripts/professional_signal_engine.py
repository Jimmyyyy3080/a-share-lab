"""专业量化触发信号引擎。

本脚本只读取独立行情缓存和观察池输出，不修改 Sequoia-X 核心代码，
不写入 Sequoia-X SQLite 数据库，不接入自动交易，不做实盘下单。

输入：
- outputs/full_market_recent_price_cache.csv
- outputs/cache_based_candidates.csv
- outputs/final_watchlist.csv
- outputs/index_recent_price_cache.csv

输出：
- outputs/professional_signals.csv
- outputs/professional_signals.md

所有信号仅用于研究复盘和观察池，不构成投资建议。
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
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


OUTPUT_DIR = PROJECT_ROOT / "outputs"
FULL_MARKET_CACHE = OUTPUT_DIR / "full_market_recent_price_cache.csv"
CACHE_CANDIDATES_CSV = OUTPUT_DIR / "cache_based_candidates.csv"
FINAL_WATCHLIST_CSV = OUTPUT_DIR / "final_watchlist.csv"
INDEX_CACHE_CSV = OUTPUT_DIR / "index_recent_price_cache.csv"
OUTPUT_CSV = OUTPUT_DIR / "professional_signals.csv"
OUTPUT_MD = OUTPUT_DIR / "professional_signals.md"

# 最低成交额阈值沿用缓存扫描模块，避免低流动性股票进入专业观察层。
MIN_AVG_AMOUNT_20D = 50_000_000
MIN_AMOUNT = 50_000_000
MIN_TRADING_DAYS = 120
MIN_DEGRADED_TRADING_DAYS = 60


@dataclass
class MarketIndexState:
    """记录单个指数的市场环境指标。"""

    index_name: str
    close: float
    ma20: float
    ma60: float
    above_ma20: bool
    ma20_up: bool
    pct_20d: float


@dataclass
class MarketRegime:
    """记录市场环境判断结果。"""

    regime: str
    score: float
    reason: str
    states: list[MarketIndexState]


def safe_float(value: Any, default: float = 0.0) -> float:
    """安全转换浮点数，空值和异常值返回默认值。"""
    try:
        if value == "" or pd.isna(value):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def bool_text(flag: bool) -> str:
    """把布尔值转换成中文。"""
    return "是" if flag else "否"


def join_flags(flags: list[str]) -> str:
    """把风险或触发条件列表转成可读文本。"""
    return "、".join(flags) if flags else "无"


def pct_change(close: pd.Series, period: int) -> float | None:
    """按交易日数量计算涨跌幅百分比。"""
    if len(close) <= period:
        return None
    base = safe_float(close.iloc[-period - 1])
    if base == 0:
        return None
    return (safe_float(close.iloc[-1]) / base - 1) * 100


def ema(series: pd.Series, span: int) -> pd.Series:
    """计算 EMA。"""
    return series.ewm(span=span, adjust=False).mean()


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """计算 RSI 指标。"""
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.replace(0, pd.NA)
    return 100 - 100 / (1 + rs)


def macd_status(close: pd.Series) -> tuple[str, float, float, float, float]:
    """计算 MACD 状态，并返回当前和上一根柱体用于判断转弱程度。"""
    dif = ema(close, 12) - ema(close, 26)
    dea = ema(dif, 9)
    bar = 2 * (dif - dea)
    status = "多头" if dif.iloc[-1] > dea.iloc[-1] else "空头"
    if len(dif) >= 2 and dif.iloc[-2] <= dea.iloc[-2] and dif.iloc[-1] > dea.iloc[-1]:
        status = "金叉"
    elif len(dif) >= 2 and dif.iloc[-2] >= dea.iloc[-2] and dif.iloc[-1] < dea.iloc[-1]:
        status = "死叉"
    prev_bar = safe_float(bar.iloc[-2]) if len(bar) >= 2 else safe_float(bar.iloc[-1])
    return status, safe_float(dif.iloc[-1]), safe_float(dea.iloc[-1]), safe_float(bar.iloc[-1]), prev_bar


def ensure_price_cache_valid(price_df: pd.DataFrame | None = None) -> None:
    """正式计算前校验全市场缓存价格口径。"""
    if price_df is not None:
        required = {"stock_code", "date", "open", "high", "low", "close", "volume", "amount"}
        if required - set(price_df.columns):
            raise RuntimeError("行情缓存价格校验失败：字段不完整。")
        if price_df.duplicated(["stock_code", "date"]).any():
            raise RuntimeError("行情缓存价格校验失败：存在重复键。")
        invalid = (
            (price_df["close"] <= 0)
            | (price_df["low"] > price_df["high"])
            | (price_df["open"] < price_df["low"])
            | (price_df["open"] > price_df["high"])
            | (price_df["close"] < price_df["low"])
            | (price_df["close"] > price_df["high"])
        )
        if bool(invalid.fillna(True).any()):
            raise RuntimeError("行情缓存价格校验失败：价格结构异常。")
        return
    payload = validate_cache(FULL_MARKET_CACHE, write_outputs=True)
    if not payload.get("is_valid"):
        raise RuntimeError("行情缓存价格校验失败，请先修复 outputs/full_market_recent_price_cache.csv。")


def select_calculation_price_basis(
    *,
    router: PriceBasisRouter | None = None,
    expected_latest_date: str = "",
) -> PriceBasisSelection:
    selected_router = router or create_price_basis_router()
    expected = expected_latest_date or expected_raw_latest_date(DATA_FRESHNESS_PATH)
    return selected_router.for_calculation(expected_latest_date=expected)


def load_price_cache(path: Path, *, max_trade_dates: int = 260, chunksize: int = 250_000) -> pd.DataFrame:
    """读取全市场未复权行情缓存。"""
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
    frames: list[pd.DataFrame] = []
    usecols = ["stock_code", "date", "open", "high", "low", "close", "volume", "amount"]
    for chunk in pd.read_csv(
        path,
        usecols=usecols,
        dtype={"stock_code": str},
        chunksize=max(1, int(chunksize)),
    ):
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


def load_index_cache(path: Path) -> pd.DataFrame:
    """读取指数行情缓存。"""
    if not path.exists():
        raise FileNotFoundError(f"未找到指数行情缓存：{path}")
    df = pd.read_csv(path, dtype={"index_code": str}).fillna("")
    required = {"index_code", "index_name", "date", "close"}
    missing = required - set(df.columns)
    if missing:
        raise RuntimeError(f"指数行情缓存缺少字段：{sorted(missing)}")
    for col in ["open", "high", "low", "close", "volume", "amount"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.dropna(subset=["close"]).sort_values(["index_code", "date"]).reset_index(drop=True)


def read_csv_if_exists(path: Path) -> pd.DataFrame:
    """读取 CSV 文件；不存在时返回空表。"""
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path, dtype=str).fillna("")


def candidate_universe() -> pd.DataFrame:
    """从缓存候选和最终观察池合并专业信号计算范围。"""
    frames: list[pd.DataFrame] = []
    for path in [CACHE_CANDIDATES_CSV, FINAL_WATCHLIST_CSV]:
        df = read_csv_if_exists(path)
        if not df.empty and "stock_code" in df.columns:
            frames.append(df)
    if not frames:
        raise FileNotFoundError("未找到 cache_based_candidates.csv 或 final_watchlist.csv，无法构建专业信号股票池。")

    # 优先保留 final_watchlist 的分层字段，同时补齐 cache_based_candidates 的触发字段。
    merged = pd.concat(frames, ignore_index=True, sort=False).fillna("")
    merged["stock_code"] = merged["stock_code"].astype(str).str.zfill(6)
    sort_key = merged.get("watchlist_level", pd.Series([""] * len(merged))).astype(str).map(lambda x: 0 if x else 1)
    merged["_sort_key"] = sort_key
    merged = merged.sort_values(["stock_code", "_sort_key"]).drop_duplicates("stock_code", keep="first")
    return merged.drop(columns=["_sort_key"], errors="ignore").reset_index(drop=True)


def compute_rps_maps(price_df: pd.DataFrame, periods: tuple[int, ...] = (20, 60, 120)) -> dict[int, dict[str, float | None]]:
    """基于全市场未复权缓存计算 RPS 横截面排名。"""
    result: dict[int, dict[str, float | None]] = {}
    base = price_df[["stock_code", "date", "close"]].copy().sort_values(["stock_code", "date"])
    for period in periods:
        work = base.copy()
        work[f"pct_{period}"] = work.groupby("stock_code")["close"].pct_change(periods=period)
        latest_all = work.groupby("stock_code").tail(1)
        latest = latest_all.dropna(subset=[f"pct_{period}"]).copy()
        latest[f"rps_{period}"] = latest[f"pct_{period}"].rank(pct=True) * 100
        period_map: dict[str, float | None] = {
            str(row["stock_code"]).zfill(6): safe_float(row[f"rps_{period}"]) for _, row in latest.iterrows()
        }
        for code in latest_all["stock_code"].astype(str).str.zfill(6).tolist():
            period_map.setdefault(code, None)
        result[period] = period_map
    return result


def market_regime(index_df: pd.DataFrame) -> MarketRegime:
    """根据三大指数判断市场环境。"""
    states: list[MarketIndexState] = []
    for _, group in index_df.groupby("index_code"):
        g = group.sort_values("date").reset_index(drop=True)
        if len(g) < 60:
            continue
        close = g["close"].astype(float)
        ma20_series = close.rolling(20).mean()
        ma60_series = close.rolling(60).mean()
        ma20 = safe_float(ma20_series.iloc[-1])
        ma60 = safe_float(ma60_series.iloc[-1])
        close_now = safe_float(close.iloc[-1])
        # 用 5 个交易日前的 MA20 判断趋势方向，减少单日噪声。
        ma20_up = ma20 > safe_float(ma20_series.iloc[-6], ma20) if len(g) >= 25 else ma20 > safe_float(ma20_series.iloc[-2], ma20)
        pct20 = pct_change(close, 20) or 0.0
        states.append(
            MarketIndexState(
                index_name=str(g.iloc[-1].get("index_name") or g.iloc[-1].get("index_code")),
                close=close_now,
                ma20=ma20,
                ma60=ma60,
                above_ma20=close_now > ma20,
                ma20_up=ma20_up,
                pct_20d=pct20,
            )
        )

    if not states:
        return MarketRegime(regime="neutral", score=5, reason="指数缓存不足，市场环境按 neutral 处理。", states=states)

    risk_on_count = sum(1 for item in states if item.above_ma20 and item.ma20_up)
    risk_off_count = sum(1 for item in states if (not item.above_ma20) and (not item.ma20_up))
    threshold = 2 if len(states) >= 3 else max(1, len(states))
    if risk_off_count >= threshold:
        return MarketRegime(regime="risk_off", score=0, reason="主要指数低于 MA20 且 MA20 下行。", states=states)
    if risk_on_count >= threshold:
        return MarketRegime(regime="risk_on", score=10, reason="主要指数站上 MA20 且 MA20 上行。", states=states)
    return MarketRegime(regime="neutral", score=5, reason="指数状态分化，市场环境按 neutral 处理。", states=states)


def is_st_name(stock_name: str) -> bool:
    """判断股票名称是否包含 ST 或 *ST。"""
    return "ST" in stock_name.upper()


def analyze_stock(
    code: str,
    group: pd.DataFrame,
    meta: dict[str, Any],
    rps_maps: dict[int, dict[str, float | None]],
) -> dict[str, Any]:
    """计算单只股票的专业触发信号。"""
    g = group.sort_values("date").reset_index(drop=True)
    close = g["close"].astype(float)
    high = g["high"].astype(float)
    volume = g["volume"].astype(float)
    amount_series = g["amount"].astype(float)
    latest = g.iloc[-1]

    trading_days = len(g)
    # 120 个交易日及以上使用完整评分；60-119 个交易日进入降级评分；少于 60 天才硬剔除。
    if trading_days >= MIN_TRADING_DAYS:
        data_window_mode = "full_window"
        scoring_mode = "full_scoring"
        rps120_enabled = True
        score_cap_reason = ""
    elif trading_days >= MIN_DEGRADED_TRADING_DAYS:
        data_window_mode = "degraded_window"
        scoring_mode = "degraded_scoring"
        rps120_enabled = False
        score_cap_reason = "数据窗口不足，信号等级降级，professional_level 不能高于 B。"
    else:
        data_window_mode = "insufficient_window"
        scoring_mode = "insufficient_scoring"
        rps120_enabled = False
        score_cap_reason = "交易日少于 60 天，无法形成稳定专业信号。"
    close_now = safe_float(latest["close"])
    amount = safe_float(latest["amount"])
    avg_amount_20d = safe_float(amount_series.tail(20).mean())
    avg_volume_20d = safe_float(volume.tail(20).mean())
    volume_now = safe_float(latest["volume"])
    volume_ratio = volume_now / avg_volume_20d if avg_volume_20d else 0.0

    ma5 = safe_float(close.rolling(5).mean().iloc[-1])
    ma10 = safe_float(close.rolling(10).mean().iloc[-1])
    ma20_series = close.rolling(20).mean()
    ma60_series = close.rolling(60).mean()
    ma20 = safe_float(ma20_series.iloc[-1])
    ma60 = safe_float(ma60_series.iloc[-1])
    ma20_up = ma20 > safe_float(ma20_series.iloc[-6], ma20) if len(g) >= 25 else False
    high20 = safe_float(high.tail(20).max())
    pct20 = pct_change(close, 20)
    pct60 = pct_change(close, 60)
    rsi14 = safe_float(rsi(close, 14).iloc[-1])
    macd, dif, dea, macd_bar, prev_macd_bar = macd_status(close)

    rps20 = rps_maps.get(20, {}).get(code)
    rps60 = rps_maps.get(60, {}).get(code)
    rps120 = rps_maps.get(120, {}).get(code) if rps120_enabled else None
    rps20_value = safe_float(rps20, 0)
    rps60_value = safe_float(rps60, 0)
    rps120_value = safe_float(rps120, 0)

    stock_name = str(meta.get("stock_name") or code)
    industry = str(meta.get("industry") or "待补充")
    sector = str(meta.get("sector") or "待人工确认")
    risk_flags: list[str] = []
    trigger_conditions: list[str] = []
    signal_types: list[str] = []

    ma_bullish = ma5 > ma10 > ma20
    ma_full_bullish = ma5 > ma10 > ma20 > ma60
    close_above_ma20 = close_now > ma20
    macd_bullish = macd in {"多头", "金叉"}
    macd_not_obvious_bearish = macd != "死叉" and (macd_bullish or macd_bar >= prev_macd_bar)
    pct20_value = pct20 if pct20 is not None else 0.0

    # 股票池基础过滤：重大风险不删除行，而是进入剔除等级，方便审计。
    if is_st_name(stock_name):
        risk_flags.append("ST或*ST")
    if trading_days < MIN_DEGRADED_TRADING_DAYS:
        risk_flags.append(f"交易日不足{MIN_DEGRADED_TRADING_DAYS}天")
    elif data_window_mode == "degraded_window":
        trigger_conditions.append("数据窗口不足，启用 degraded_window 降级评分；不计算 RPS120，最高等级限制为 B。")
    if avg_amount_20d < MIN_AVG_AMOUNT_20D:
        risk_flags.append("近20日平均成交额过低")
    if close_now < 3:
        risk_flags.append("收盘价低于3元")
    if close_now < ma60 and macd == "死叉":
        risk_flags.append("跌破MA60且MACD死叉")
    if rsi14 > 85 and pct20_value > 45:
        risk_flags.append("RSI>85且20日涨幅>45%")

    trend_momentum = (
        (rps20_value > 90 or rps60_value > 90)
        and close_above_ma20
        and ma_bullish
        and macd_bullish
        and 50 <= rsi14 <= 78
        and pct20_value < 45
    )
    if trend_momentum:
        signal_types.append("Trend Momentum")
        trigger_conditions.append("RPS20/RPS60 强势、收盘价站上 MA20、MA5>MA10>MA20、MACD 多头或金叉、RSI14 位于 50-78。")

    breakout_confirmation = (
        close_now >= high20 * 0.97
        and volume_now > avg_volume_20d * 1.3
        and amount > MIN_AMOUNT
        and macd_bullish
        and ma20 > 0
        and close_now / ma20 < 1.25
        and rsi14 < 78
    )
    if breakout_confirmation:
        signal_types.append("Breakout Confirmation")
        trigger_conditions.append("收盘价接近近20日高点、成交量超过20日均量1.3倍、成交额达标、MACD 多头且未显著远离 MA20。")

    close_ma20_ratio = close_now / ma20 if ma20 else 0.0
    pullback_continuation = (
        rps60_value > 85
        and 0.97 <= close_ma20_ratio <= 1.06
        and ma20_up
        and volume_now <= avg_volume_20d * 1.5
        and 45 <= rsi14 <= 70
        and macd_not_obvious_bearish
    )
    if pullback_continuation:
        signal_types.append("Pullback Continuation")
        trigger_conditions.append("RPS60 强势、价格回踩 MA20 附近、MA20 上行、回踩量能未异常放大、RSI14 位于 45-70。")

    if not signal_types:
        trigger_conditions.append("未触发趋势动量、放量突破或强势回踩的完整专业条件。")

    ma_structure = "多头排列" if ma_full_bullish else ("短中期多头" if ma_bullish else "非完整多头")
    return {
        "stock_code": code,
        "stock_name": stock_name,
        "industry": industry,
        "sector": sector,
        "close": round(close_now, 3),
        "amount": round(amount, 3),
        "avg_amount_20d": round(avg_amount_20d, 3),
        "trading_days": trading_days,
        "data_window_mode": data_window_mode,
        "scoring_mode": scoring_mode,
        "rps120_enabled": rps120_enabled,
        "score_cap_reason": score_cap_reason,
        "rps20": "" if rps20 is None else round(rps20_value, 3),
        "rps60": "" if rps60 is None else round(rps60_value, 3),
        "rps120": "" if rps120 is None else round(rps120_value, 3),
        "ma5": round(ma5, 3),
        "ma10": round(ma10, 3),
        "ma20": round(ma20, 3),
        "ma60": round(ma60, 3),
        "ma20_up": ma20_up,
        "ma_structure": ma_structure,
        "macd_status": macd,
        "macd_dif": round(dif, 4),
        "macd_dea": round(dea, 4),
        "macd_bar": round(macd_bar, 4),
        "rsi14": round(rsi14, 3),
        "pct_20d": "" if pct20 is None else round(pct20_value, 3),
        "pct_60d": "" if pct60 is None else round(pct60, 3),
        "volume_ratio_20d": round(volume_ratio, 3),
        "signal_types": "、".join(signal_types) if signal_types else "未触发",
        "risk_flags": join_flags(risk_flags),
        "trigger_conditions": "；".join(trigger_conditions),
        "trend_momentum": trend_momentum,
        "breakout_confirmation": breakout_confirmation,
        "pullback_continuation": pullback_continuation,
        "close_above_ma20": close_above_ma20,
        "ma_bullish": ma_bullish,
    }


def compute_sector_stats(rows: list[dict[str, Any]]) -> tuple[pd.DataFrame, dict[str, int]]:
    """按行业或板块计算共振强度。"""
    df = pd.DataFrame(rows)
    if df.empty:
        return df, {}
    df["sector_key"] = df["industry"].where(df["industry"].astype(str).str.len() > 0, df["sector"])
    df["sector_key"] = df["sector_key"].replace("", "待补充")
    stats = []
    for key, group in df.groupby("sector_key"):
        count = len(group)
        rps60_gt80 = int((pd.to_numeric(group["rps60"], errors="coerce").fillna(0) > 80).sum())
        close_gt_ma20_ratio = float(group["close_above_ma20"].mean()) if count else 0.0
        ma_bullish_count = int(group["ma_bullish"].sum())
        avg_pct20 = float(pd.to_numeric(group["pct_20d"], errors="coerce").fillna(0).mean())
        # 行业强度分强调强势股数量、站上 MA20 比例、均线多头数量和温和涨幅。
        count_score = min(rps60_gt80, 10) / 10 * 25
        above_score = close_gt_ma20_ratio * 35
        ma_score = min(ma_bullish_count, 10) / 10 * 25
        pct_score = max(0.0, min((avg_pct20 + 10) / 40, 1.0)) * 15
        sector_strength_score = round(count_score + above_score + ma_score + pct_score, 3)
        stats.append(
            {
                "sector_key": key,
                "sector_stock_count": count,
                "sector_rps60_gt80_count": rps60_gt80,
                "sector_close_gt_ma20_ratio": round(close_gt_ma20_ratio, 3),
                "sector_ma_bullish_count": ma_bullish_count,
                "sector_avg_pct_20d": round(avg_pct20, 3),
                "sector_strength_score": sector_strength_score,
            }
        )
    stats_df = pd.DataFrame(stats).sort_values("sector_strength_score", ascending=False).reset_index(drop=True)
    stats_df["sector_rank"] = range(1, len(stats_df) + 1)
    rank_map = dict(zip(stats_df["sector_key"], stats_df["sector_rank"]))
    return stats_df, rank_map


def score_one(row: pd.Series, market: MarketRegime) -> tuple[float, str, str, str]:
    """计算专业综合评分、等级、风险标记和次日观察点。

    本版根据第一次 forward return 验证做了保守优化：
    - risk_off 环境下降低纯趋势追涨和纯突破的评级；
    - 提高 Pullback Continuation 的权重；
    - 过热、远离 MA20、RSI 偏高、有风险标记时强制降级；
    - A 级必须更严格，避免把高位强势股误判为最高优先级。
    """
    risk_flags = [] if row["risk_flags"] == "无" else str(row["risk_flags"]).split("、")

    rps20 = safe_float(row["rps20"])
    rps60 = safe_float(row["rps60"])
    rps120 = safe_float(row["rps120"]) if bool(row.get("rps120_enabled")) else 0.0
    pct20 = safe_float(row["pct_20d"])
    pct60 = safe_float(row["pct_60d"])
    rsi14 = safe_float(row["rsi14"])
    amount = safe_float(row["amount"])
    volume_ratio = safe_float(row["volume_ratio_20d"])
    sector_strength = safe_float(row["sector_strength_score"])
    close = safe_float(row.get("close"))
    ma20 = safe_float(row.get("ma20"))
    close_ma20_ratio = close / ma20 if ma20 else 999.0

    trend = bool(row.get("trend_momentum"))
    breakout = bool(row.get("breakout_confirmation"))
    pullback = bool(row.get("pullback_continuation"))
    sector_confirm = bool(row.get("sector_confirmation"))

    market_score = market.score

    # 1. 趋势结构分：更重视健康趋势，而不是单纯强势。
    trend_score = 0.0
    if row["close_above_ma20"]:
        trend_score += 5
    if row["ma_bullish"]:
        trend_score += 7
    if row["ma20_up"]:
        trend_score += 4
    if row["macd_status"] in {"多头", "金叉"}:
        trend_score += 4

    # 2. RPS 分：使用 20/60/120 综合，不让单一短期强势完全主导。
    rps_candidates = [rps20, rps60]
    if rps120:
        rps_candidates.append(rps120)
    rps_score = min(max(rps_candidates) / 100 * 20, 20)

    # 3. 信号触发分：
    #    forward return 初步验证显示 risk_off 中 pullback 更稳，
    #    因此 Pullback 的基础分高于 Trend；Breakout 保留但不过度奖励。
    signal_score = 0.0
    if pullback:
        signal_score = max(signal_score, 16)
    if breakout:
        signal_score = max(signal_score, 12)
    if trend:
        signal_score = max(signal_score, 8)
    if pullback and breakout:
        signal_score += 3
    if pullback and trend:
        signal_score += 2
    signal_score = min(signal_score, 18)

    # 4. 板块共振分。
    sector_score = min(sector_strength / 100 * 15, 15)

    # 5. 量价健康分。
    volume_score = 0.0
    if amount >= MIN_AMOUNT:
        volume_score += 4
    if 0.8 <= volume_ratio <= 2.2:
        volume_score += 3
    elif 0.5 <= volume_ratio < 0.8 or 2.2 < volume_ratio <= 3.5:
        volume_score += 1.5
    if pct20 < 30 and rsi14 < 75:
        volume_score += 3
    elif pct20 < 45 and rsi14 < 78:
        volume_score += 1.5

    # 6. 风险分：从 10 分开始扣。
    risk_component = 10.0
    major_risk_tokens = {
        "ST或*ST",
        f"交易日不足{MIN_DEGRADED_TRADING_DAYS}天",
        "近20日平均成交额过低",
        "收盘价低于3元",
        "跌破MA60且MACD死叉",
        "RSI>85且20日涨幅>45%",
    }
    for flag in risk_flags:
        risk_component -= 4 if flag in major_risk_tokens else 2
    if market.regime == "risk_off":
        risk_component -= 2
    risk_component = max(risk_component, 0)

    score = market_score + trend_score + rps_score + signal_score + sector_score + volume_score + risk_component

    # === 根据 forward return 验证加入的保守再评分 ===
    # risk_off 下：纯趋势追涨和纯突破容易次日回撤，回踩确认相对更稳。
    if market.regime == "risk_off":
        if trend and not pullback:
            score -= 12
        if breakout and not pullback:
            score -= 8
        if pullback:
            score += 8

    # 过热/远离均线/RSI高位统一扣分。
    if pct20 > 45:
        score -= 18
        if "20日涨幅过热" not in risk_flags:
            risk_flags.append("20日涨幅过热")
    elif pct20 > 30:
        score -= 6

    if rsi14 > 80:
        score -= 15
        if "RSI高位过热" not in risk_flags:
            risk_flags.append("RSI高位过热")
    elif rsi14 > 75:
        score -= 7

    if close_ma20_ratio > 1.25:
        score -= 15
        if "价格明显远离MA20" not in risk_flags:
            risk_flags.append("价格明显远离MA20")
    elif close_ma20_ratio > 1.18:
        score -= 10
    elif close_ma20_ratio > 1.12:
        score -= 4

    score = round(max(min(score, 100), 0), 3)

    major_risk = any(flag in major_risk_tokens for flag in risk_flags)

    # === 优化后的分层规则 ===
    if score < 50 or major_risk:
        level = "剔除"
    elif score >= 75:
        level = "A 级重点观察"
    elif score >= 60:
        level = "B 级普通观察"
    else:
        level = "C 级备选观察"

    # degraded_window 最高只能 B。
    if row.get("data_window_mode") == "degraded_window" and level == "A 级重点观察":
        level = "B 级普通观察"

    # risk_off 下强制降级：A 级必须更像“强势回踩/不过热/风险干净”。
    if market.regime == "risk_off":
        if level == "A 级重点观察":
            # 有风险标记不能 A。
            if risk_flags:
                level = "B 级普通观察"

            # 纯趋势追涨不能 A。
            elif trend and not pullback:
                level = "B 级普通观察"

            # 纯突破不能 A。
            elif breakout and not pullback:
                level = "B 级普通观察"

            # 没有回踩确认，除非板块共振和 RPS 都非常强且不过热，否则降级。
            elif not pullback:
                strong_rps = rps60 > 88 and (rps120 > 80 if rps120 else True)
                healthy_position = close_ma20_ratio <= 1.12 and 50 <= rsi14 <= 72 and pct20 <= 30
                if not (sector_confirm and strong_rps and healthy_position):
                    level = "B 级普通观察"

        # risk_off 下，B 级如果也明显追高或过热，则降为 C。
        if level == "B 级普通观察":
            if (trend and not pullback and pct20 > 35) or rsi14 > 78 or close_ma20_ratio > 1.20:
                level = "C 级备选观察"

    # 没有任何专业信号，则不应进入 A/B。
    if not (trend or breakout or pullback) and level in {"A 级重点观察", "B 级普通观察"}:
        level = "C 级备选观察"

    # 次日观察点按新逻辑输出。
    if level.startswith("A"):
        watch = "优先观察回踩确认后的承接质量：能否站稳 MA20/回踩区间，量能不过热，并继续保持板块共振和 RPS 强势。"
    elif level.startswith("B"):
        if pullback:
            watch = "观察回踩后是否继续缩量企稳或温和放量上行；若跌破 MA20 或板块转弱则降级。"
        elif breakout:
            watch = "突破信号需等待次日确认，重点看是否放量不滞涨，避免高位追涨。"
        elif trend:
            watch = "趋势信号在 risk_off 环境下只作普通观察，需等待回踩确认或板块继续增强。"
        elif row.get("data_window_mode") == "degraded_window":
            watch = "数据窗口不足，信号等级已降级；等待缓存扩展后复核 RPS120。"
        else:
            watch = "观察趋势、量能和板块强度是否继续共振，若信号缺一项则降低优先级。"
    elif level.startswith("C"):
        watch = "等待补量、回踩确认或板块强度改善，暂按备选跟踪。"
    else:
        watch = "触发风险过滤或评分不足，暂不纳入专业观察层，后续只做风险复核。"

    return score, level, "、".join(risk_flags) if risk_flags else "无", watch


def attach_data_date(signals: pd.DataFrame, price_df: pd.DataFrame) -> pd.DataFrame:
    """Attach the explicit latest price date used by the signal calculation."""
    result = signals.copy()
    if "date" not in price_df.columns or price_df.empty:
        result["data_date"] = ""
        return result
    dates = price_df["date"].dropna().astype(str).str[:10]
    result["data_date"] = str(dates.max()) if not dates.empty else ""
    return result


def build_professional_signals() -> tuple[pd.DataFrame, MarketRegime, pd.DataFrame]:
    """构建专业信号表、市场环境和板块统计表。"""
    max_trade_dates = int(os.environ.get("PROFESSIONAL_SIGNAL_MAX_TRADE_DATES", "260") or "260")
    price_selection = select_calculation_price_basis()
    price_df = load_price_cache(price_selection.path, max_trade_dates=max_trade_dates)
    price_df.attrs["price_basis"] = price_selection.basis
    price_df.attrs["adjust_status"] = price_selection.status
    price_df.attrs["adjustment_source"] = price_selection.source
    ensure_price_cache_valid(price_df)
    index_df = load_index_cache(INDEX_CACHE_CSV)
    universe = candidate_universe()
    market = market_regime(index_df)
    rps_maps = compute_rps_maps(price_df)
    meta_map = {row["stock_code"]: row for _, row in universe.iterrows()}

    rows: list[dict[str, Any]] = []
    wanted_codes = set(meta_map)
    for code, group in price_df[price_df["stock_code"].isin(wanted_codes)].groupby("stock_code"):
        rows.append(analyze_stock(str(code), group, meta_map[str(code)], rps_maps))

    stats_df, rank_map = compute_sector_stats(rows)
    signals = pd.DataFrame(rows)
    if signals.empty:
        return signals, market, stats_df

    stats_cols = [
        "sector_key",
        "sector_rps60_gt80_count",
        "sector_close_gt_ma20_ratio",
        "sector_ma_bullish_count",
        "sector_avg_pct_20d",
        "sector_strength_score",
        "sector_rank",
    ]
    signals["sector_key"] = signals["industry"].where(signals["industry"].astype(str).str.len() > 0, signals["sector"]).replace("", "待补充")
    signals = signals.merge(stats_df[stats_cols], on="sector_key", how="left")
    signals["sector_rank"] = signals["sector_key"].map(rank_map).fillna(999).astype(int)
    signals["sector_confirmation"] = signals["sector_strength_score"].fillna(0) >= 60
    signals["market_regime"] = market.regime

    scored = signals.apply(lambda row: score_one(row, market), axis=1, result_type="expand")
    signals["professional_score"] = scored[0]
    signals["professional_level"] = scored[1]
    signals["risk_flags"] = scored[2]
    signals["next_day_watch_point"] = scored[3]
    signals["sector_confirmation"] = signals["sector_confirmation"].map(bool_text)
    signals["ma20_up"] = signals["ma20_up"].map(bool_text)
    signals["close_above_ma20"] = signals["close_above_ma20"].map(bool_text)
    signals["ma_bullish"] = signals["ma_bullish"].map(bool_text)
    signals["rps120_enabled"] = signals["rps120_enabled"].map(bool_text)
    signals = attach_data_date(signals, price_df)

    output_columns = [
        "stock_code",
        "stock_name",
        "data_date",
        "industry",
        "sector",
        "close",
        "amount",
        "rps20",
        "rps60",
        "rps120",
        "ma_structure",
        "macd_status",
        "rsi14",
        "pct_20d",
        "pct_60d",
        "signal_types",
        "market_regime",
        "sector_strength_score",
        "sector_rank",
        "sector_confirmation",
        "professional_score",
        "professional_level",
        "risk_flags",
        "trigger_conditions",
        "next_day_watch_point",
        "avg_amount_20d",
        "trading_days",
        "data_window_mode",
        "scoring_mode",
        "rps120_enabled",
        "score_cap_reason",
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "ma20_up",
        "volume_ratio_20d",
        "sector_rps60_gt80_count",
        "sector_close_gt_ma20_ratio",
        "sector_ma_bullish_count",
        "sector_avg_pct_20d",
    ]
    order_map = {"A 级重点观察": 0, "B 级普通观察": 1, "C 级备选观察": 2, "剔除": 3}
    signals["_order"] = signals["professional_level"].map(order_map).fillna(9)
    signals = signals.sort_values(["_order", "professional_score", "sector_strength_score"], ascending=[True, False, False])
    return signals[output_columns], market, stats_df


def render_market_lines(market: MarketRegime) -> list[str]:
    """渲染市场环境 Markdown。"""
    lines = [
        "## 市场环境判断",
        "",
        f"- 市场状态：`{market.regime}`",
        f"- 判断理由：{market.reason}",
        "",
    ]
    if not market.states:
        lines.append("- 指数缓存不足，无法展开指数细节。")
        return lines
    lines.extend(["| 指数 | 收盘 | MA20 | MA60 | 站上MA20 | MA20向上 | 20日涨跌幅 |", "|---|---:|---:|---:|---|---|---:|"])
    for item in market.states:
        lines.append(
            f"| {item.index_name} | {item.close:.3f} | {item.ma20:.3f} | {item.ma60:.3f} | {bool_text(item.above_ma20)} | {bool_text(item.ma20_up)} | {item.pct_20d:.3f}% |"
        )
    return lines


def render_level_section(df: pd.DataFrame, title: str, limit: int) -> list[str]:
    """渲染某一观察等级的 Markdown 片段。"""
    lines = [f"## {title}", ""]
    if df.empty:
        lines.append("- 暂无。")
        return lines
    for _, row in df.head(limit).iterrows():
        lines.extend(
            [
                f"### {row['stock_name']}（{row['stock_code']}）",
                "",
                f"- 行业/板块：{row['industry']} / {row['sector']}",
                f"- 专业评分/等级：{row['professional_score']} / {row['professional_level']}",
                f"- 收盘价/成交额：{row['close']} / {row['amount']}",
                f"- RPS20/RPS60/RPS120：{row['rps20']} / {row['rps60']} / {row['rps120']}",
                f"- 均线/MACD/RSI：{row['ma_structure']} / {row['macd_status']} / {row['rsi14']}",
                f"- 20日/60日涨跌幅：{row['pct_20d']}% / {row['pct_60d']}%",
                f"- 触发信号：{row['signal_types']}",
                f"- 数据窗口/评分模式：{row.get('data_window_mode', '')} / {row.get('scoring_mode', '')}",
                f"- 板块共振：强度 {row['sector_strength_score']}，排名 {row['sector_rank']}，确认 {row['sector_confirmation']}",
                f"- 风险标记：{row['risk_flags']}",
                f"- 触发条件：{row['trigger_conditions']}",
                f"- 次日观察点：{row['next_day_watch_point']}",
                "",
            ]
        )
    return lines


def write_outputs(signals: pd.DataFrame, market: MarketRegime, sector_stats: pd.DataFrame) -> None:
    """写出专业信号 CSV 和 Markdown。"""
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    signals.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")

    lines = [
        "# 专业量化触发信号",
        "",
        "本文件基于未复权全市场缓存、缓存候选池、最终观察池和指数缓存生成。",
        "所有内容仅用于研究复盘和观察池，不构成投资建议，不做自动交易，不做实盘下单。",
        "",
        f"- 完整 CSV：`{OUTPUT_CSV.relative_to(PROJECT_ROOT)}`",
        f"- 当前主行情源：`{FULL_MARKET_CACHE.relative_to(PROJECT_ROOT)}`",
        f"- 当前价格口径：未复权",
        "",
    ]
    lines.extend(render_market_lines(market))
    lines.append("")

    if signals.empty:
        lines.extend(["## 专业信号统计", "", "- 当前未生成任何专业信号。"])
    else:
        counts = signals["professional_level"].value_counts().to_dict()
        trade_days = pd.to_numeric(signals["trading_days"], errors="coerce").fillna(0)
        median_trade_days = round(float(trade_days.median()), 3) if not trade_days.empty else 0
        min_trade_days = int(trade_days.min()) if not trade_days.empty else 0
        max_trade_days = int(trade_days.max()) if not trade_days.empty else 0
        full_window_count = int((signals["data_window_mode"] == "full_window").sum())
        degraded_window_count = int((signals["data_window_mode"] == "degraded_window").sum())
        insufficient_window_count = int((signals["data_window_mode"] == "insufficient_window").sum())
        all_excluded = len(signals) > 0 and counts.get("剔除", 0) == len(signals)
        lines.extend(
            [
                "## 专业信号统计",
                "",
                f"- A 级重点观察：{counts.get('A 级重点观察', 0)} 只",
                f"- B 级普通观察：{counts.get('B 级普通观察', 0)} 只",
                f"- C 级备选观察：{counts.get('C 级备选观察', 0)} 只",
                f"- 剔除：{counts.get('剔除', 0)} 只",
                f"- 当前缓存交易日中位数：{median_trade_days}",
                f"- 当前缓存交易日最小值/最大值：{min_trade_days} / {max_trade_days}",
                f"- 启用完整评分股票数：{full_window_count}",
                f"- 启用 degraded_window 降级评分股票数：{degraded_window_count}",
                f"- 交易日少于 {MIN_DEGRADED_TRADING_DAYS} 天并剔除股票数：{insufficient_window_count}",
                "",
            ]
        )
        if degraded_window_count:
            lines.extend(
                [
                    "## 数据窗口提示",
                    "",
                    f"- 当前有 {degraded_window_count} 只股票交易日不足 {MIN_TRADING_DAYS} 天但不少于 {MIN_DEGRADED_TRADING_DAYS} 天，已启用 degraded_window 降级评分。",
                    "- degraded_window 模式不计算 RPS120，只使用 RPS20/RPS60，且 professional_level 不能高于 B。",
                    "- 报告中的相关信号必须按“数据窗口不足，信号等级降级”理解。",
                    "",
                ]
            )
        if all_excluded:
            top_reasons = signals["risk_flags"].astype(str).value_counts().head(5).to_dict()
            lines.extend(["## 全部剔除原因说明", ""])
            for reason, count in top_reasons.items():
                lines.append(f"- {reason}：{count} 只")
            lines.extend(
                [
                    "- 如果主要原因是交易日少于 60 天，需要先扩大缓存窗口；如果主要原因是 ST、低成交额、破位或过热，则说明风险过滤生效。",
                    "",
                ]
            )
        lines.extend(render_level_section(signals[signals["professional_level"] == "A 级重点观察"], "A 级重点观察股", 10))
        lines.extend(render_level_section(signals[signals["professional_level"] == "B 级普通观察"], "B 级普通观察股", 20))
        lines.extend(render_level_section(signals[signals["professional_level"] == "C 级备选观察"], "C 级备选观察股", 20))

    lines.extend(
        [
            "## 触发条件解释",
            "",
            "- Trend Momentum：RPS20 或 RPS60 大于 90，价格站上 MA20，MA5 > MA10 > MA20，MACD 多头或金叉，RSI14 位于 50 到 78，且 20 日涨幅小于 45%。",
            "- Breakout Confirmation：收盘价接近近20日高点，成交量超过20日均量 1.3 倍，成交额达标，MACD 多头，价格未显著远离 MA20，且 RSI14 小于 78。",
            "- Pullback Continuation：RPS60 大于 85，价格回踩 MA20 附近，MA20 向上，回踩量能未异常放大，RSI14 位于 45 到 70，且 MACD 不明显空头。",
            "",
            "## 风险过滤说明",
            "",
            f"- 剔除 ST 或 *ST、交易日不足 {MIN_DEGRADED_TRADING_DAYS} 天、近20日平均成交额低于 {MIN_AVG_AMOUNT_20D:.0f}、收盘价低于 3 元、跌破 MA60 且 MACD 死叉、RSI>85 且20日涨幅>45%的股票。",
            f"- 交易日达到 {MIN_DEGRADED_TRADING_DAYS} 天但不足 {MIN_TRADING_DAYS} 天时，不直接剔除，启用 degraded_window 降级评分。",
            "- 风险过滤用于降低观察池噪声，不代表风险完全消失，仍需人工复核公告、流动性、题材持续性和盘口承接。",
            "- 本模块输出的是研究观察信号，不是买入建议，不构成投资建议，不做自动交易，不做实盘下单。",
            "",
            "## 板块共振说明",
            "",
            "- sector_strength_score 结合行业内 RPS60>80 数量、站上 MA20 比例、MA 多头数量和行业平均20日涨跌幅。",
            "- sector_rank 为当前候选宇宙内的行业强度排名，排名越靠前表示候选池内共振越强。",
        ]
    )
    if not sector_stats.empty:
        top_stats = sector_stats.head(10)
        lines.extend(["", "| 行业/板块 | 强度分 | 排名 | RPS60>80数量 | 站上MA20比例 | MA多头数量 | 平均20日涨跌幅 |", "|---|---:|---:|---:|---:|---:|---:|"])
        for _, row in top_stats.iterrows():
            lines.append(
                f"| {row['sector_key']} | {row['sector_strength_score']} | {row['sector_rank']} | {row['sector_rps60_gt80_count']} | {row['sector_close_gt_ma20_ratio']} | {row['sector_ma_bullish_count']} | {row['sector_avg_pct_20d']}% |"
            )
    OUTPUT_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    """命令行入口。"""
    if "--check-imports" in sys.argv[1:]:
        print("imports ok")
        return 0
    signals, market, sector_stats = build_professional_signals()
    write_outputs(signals, market, sector_stats)
    print(f"专业量化触发信号 CSV 已生成：{OUTPUT_CSV}")
    print(f"专业量化触发信号 Markdown 已生成：{OUTPUT_MD}")
    print("本模块仅生成研究观察信号，不构成投资建议，不做自动交易，不做实盘下单。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
