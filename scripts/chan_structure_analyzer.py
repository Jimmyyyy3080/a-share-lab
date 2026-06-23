"""候选股票缠论标准化结构分析模块。

本脚本只读取 Sequoia-X 本地 SQLite、候选池和技术因子输出，不修改 Sequoia-X 源码。
这里的“缠论”采用工程化标准流程：包含处理、确认分型、笔、线段、中枢扩展与信号解释。
分钟线缺失时，多周期模块会明确标注“待接入分钟线”，不会伪造 60m/30m 共振。

输出：
- outputs/chan_structure_scores.csv
- outputs/chan_structure_scores.md
- outputs/chan_signal_backtest.csv
- outputs/chan_signal_backtest.md

所有结论仅用于研究复盘和观察池，不做自动交易，不做实盘下单。
"""

from __future__ import annotations

import argparse
import math
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from validate_price_cache import validate_cache


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "Sequoia-X" / "data" / "sequoia_v2.db"
INPUT_CSV = PROJECT_ROOT / "outputs" / "sequoia_result_enriched.csv"
TECHNICAL_CSV = PROJECT_ROOT / "outputs" / "technical_factor_scores.csv"
OUTPUT_CSV = PROJECT_ROOT / "outputs" / "chan_structure_scores.csv"
OUTPUT_MD = PROJECT_ROOT / "outputs" / "chan_structure_scores.md"
BACKTEST_CSV = PROJECT_ROOT / "outputs" / "chan_signal_backtest.csv"
BACKTEST_MD = PROJECT_ROOT / "outputs" / "chan_signal_backtest.md"
FULL_MARKET_CACHE = PROJECT_ROOT / "outputs" / "full_market_recent_price_cache.csv"
PRICE_CACHE_DF: pd.DataFrame | None = None


def ensure_price_cache_valid() -> None:
    """如果存在全市场缓存，先校验价格口径；失败时停止缠论计算。"""
    if not FULL_MARKET_CACHE.exists():
        return
    payload = validate_cache(FULL_MARKET_CACHE, write_outputs=True)
    if not payload.get("is_valid"):
        raise RuntimeError("行情缓存价格校验失败，请先修复价格口径。")


@dataclass
class DbLayout:
    """记录自动检测到的数据库结构。"""

    table: str
    columns: list[str]


def detect_db_layout(db_path: Path) -> DbLayout:
    """自动检测日线表和必要字段，避免数据库结构变化时静默失败。"""
    if not db_path.exists():
        raise FileNotFoundError(f"未找到 Sequoia-X SQLite 数据库：{db_path}")
    with sqlite3.connect(db_path) as conn:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        if "stock_daily" not in tables:
            raise RuntimeError(f"未找到 stock_daily 表，当前表：{tables}")
        columns = [row[1] for row in conn.execute("PRAGMA table_info(stock_daily)")]
    required = {"symbol", "date", "open", "high", "low", "close", "volume"}
    missing = required - set(columns)
    if missing:
        raise RuntimeError(f"stock_daily 缺少必要字段：{sorted(missing)}")
    return DbLayout(table="stock_daily", columns=columns)


def read_candidates(path: Path) -> pd.DataFrame:
    """读取候选池并按股票代码聚合，保留日报需要展示的基础字段。"""
    if not path.exists():
        raise FileNotFoundError(f"未找到候选池 CSV：{path}")
    df = pd.read_csv(path, dtype=str).fillna("")
    if "stock_code" not in df.columns:
        raise RuntimeError(f"候选池缺少 stock_code 字段：{path}")
    df = df[df["stock_code"].astype(str).str.len() > 0].copy()
    if df.empty:
        return df

    def join_unique(series: pd.Series) -> str:
        """把多个策略或说明合并成不重复文本。"""
        values = [str(x).strip() for x in series.tolist() if str(x).strip()]
        return "、".join(sorted(set(values)))

    return (
        df.groupby("stock_code", as_index=False)
        .agg(
            stock_name=("stock_name", "first"),
            industry=("industry", "first"),
            sector=("sector", "first"),
            concept=("concept", "first"),
            strategies=("strategy_chinese_name", join_unique),
            raw_strategies=("strategy", join_unique),
            sequoia_reason=("reason", "first"),
            risk_note=("risk_note", "first"),
        )
        .fillna("")
    )


def load_full_market_cache() -> pd.DataFrame:
    """读取独立全市场行情缓存；失败时返回空表。"""
    if not FULL_MARKET_CACHE.exists():
        return pd.DataFrame()
    try:
        df = pd.read_csv(FULL_MARKET_CACHE, dtype={"stock_code": str}).fillna("")
        required = {"stock_code", "date", "open", "high", "low", "close", "volume", "amount"}
        if required - set(df.columns):
            return pd.DataFrame()
        df = df.rename(columns={"stock_code": "symbol", "amount": "turnover"})
        df["symbol"] = df["symbol"].astype(str).str.zfill(6)
        for col in ["open", "high", "low", "close", "volume", "turnover"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df = df.dropna(subset=["open", "high", "low", "close"])
        return df[["symbol", "date", "open", "high", "low", "close", "volume", "turnover"]].sort_values(["symbol", "date"])
    except Exception:
        return pd.DataFrame()


def latest_db_date(symbol: str) -> str:
    """读取单只股票在 SQLite 中的最新日期。"""
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT MAX(date) FROM stock_daily WHERE symbol = ?", (symbol,)).fetchone()
    return str(row[0] or "") if row else ""


def read_db_ohlcv(symbol: str, limit: int = 180) -> pd.DataFrame:
    """从 SQLite 读取单只股票最近 N 根日线。"""
    with sqlite3.connect(DB_PATH) as conn:
        df = pd.read_sql(
            """
            SELECT symbol, date, open, high, low, close, volume, turnover
            FROM stock_daily
            WHERE symbol = ?
            ORDER BY date DESC
            LIMIT ?
            """,
            conn,
            params=(symbol, limit),
        )
    df = df.sort_values("date").reset_index(drop=True)
    for col in ["open", "high", "low", "close", "volume", "turnover"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"])
    df.attrs["price_data_source"] = "sequoia_x_sqlite"
    df.attrs["price_data_file"] = str(DB_PATH)
    return df


def read_ohlcv(symbol: str, limit: int = 180) -> pd.DataFrame:
    """读取单只股票最近 N 根日线；缓存比数据库新时优先用缓存。"""
    global PRICE_CACHE_DF
    if PRICE_CACHE_DF is not None and not PRICE_CACHE_DF.empty:
        cached = PRICE_CACHE_DF[PRICE_CACHE_DF["symbol"] == symbol].copy()
        if not cached.empty:
            cached = cached.sort_values("date").tail(limit).reset_index(drop=True)
            cache_latest = str(cached["date"].max() or "")
            db_latest = latest_db_date(symbol)
            if cache_latest > db_latest:
                cached.attrs["price_data_source"] = "full_market_recent_price_cache"
                cached.attrs["price_data_file"] = str(FULL_MARKET_CACHE)
                return cached
    return read_db_ohlcv(symbol, limit)


def read_technical_scores(path: Path) -> pd.DataFrame:
    """读取技术因子分，后续用于综合评分。"""
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path, dtype={"stock_code": str}).fillna("")
    if "stock_code" not in df.columns:
        return pd.DataFrame()
    return df


def normalize_inclusion_bars(df: pd.DataFrame) -> pd.DataFrame:
    """按缠论包含关系合并 K 线，保留原始起止日期和聚合量能。"""
    if df.empty:
        return df.copy()
    source = df.sort_values("date").reset_index(drop=True).copy()
    for col in ["open", "high", "low", "close", "volume", "turnover"]:
        if col in source.columns:
            source[col] = pd.to_numeric(source[col], errors="coerce").fillna(0.0)

    rows: list[dict[str, float | str | int]] = []
    direction = 0
    for _, row in source.iterrows():
        item = {
            "date": str(row["date"]),
            "start_date": str(row["date"]),
            "end_date": str(row["date"]),
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row.get("volume", 0.0)),
            "turnover": float(row.get("turnover", 0.0)),
            "source_count": 1,
        }
        if not rows:
            rows.append(item)
            continue

        prev = rows[-1]
        contains = (prev["high"] >= item["high"] and prev["low"] <= item["low"]) or (
            item["high"] >= prev["high"] and item["low"] <= prev["low"]
        )
        if contains:
            if direction >= 0:
                merged_high = max(float(prev["high"]), float(item["high"]))
                merged_low = max(float(prev["low"]), float(item["low"]))
            else:
                merged_high = min(float(prev["high"]), float(item["high"]))
                merged_low = min(float(prev["low"]), float(item["low"]))
            if merged_high < merged_low:
                merged_high, merged_low = max(merged_high, merged_low), min(merged_high, merged_low)
            prev.update(
                {
                    "date": item["date"],
                    "end_date": item["end_date"],
                    "high": merged_high,
                    "low": merged_low,
                    "close": item["close"],
                    "volume": float(prev.get("volume", 0.0)) + float(item.get("volume", 0.0)),
                    "turnover": float(prev.get("turnover", 0.0)) + float(item.get("turnover", 0.0)),
                    "source_count": int(prev.get("source_count", 1)) + 1,
                }
            )
            continue

        if item["high"] > prev["high"] and item["low"] > prev["low"]:
            direction = 1
        elif item["high"] < prev["high"] and item["low"] < prev["low"]:
            direction = -1
        rows.append(item)

    out = pd.DataFrame(rows)
    out["norm_idx"] = range(len(out))
    return out


def find_fractals(df: pd.DataFrame) -> tuple[list[dict[str, float | str | int]], list[dict[str, float | str | int]]]:
    """在包含处理后的 K 线上识别已确认顶/底分型。"""
    tops: list[dict[str, float | str | int]] = []
    bottoms: list[dict[str, float | str | int]] = []
    for i in range(1, len(df) - 1):
        prev_row = df.iloc[i - 1]
        row = df.iloc[i]
        next_row = df.iloc[i + 1]
        top = row["high"] > prev_row["high"] and row["high"] > next_row["high"] and row["low"] > prev_row["low"] and row["low"] > next_row["low"]
        bottom = row["low"] < prev_row["low"] and row["low"] < next_row["low"] and row["high"] < prev_row["high"] and row["high"] < next_row["high"]
        if top:
            tops.append(
                {
                    "type": "top",
                    "date": str(row["end_date"]),
                    "confirm_date": str(next_row["end_date"]),
                    "price": float(row["high"]),
                    "idx": int(row["norm_idx"]),
                }
            )
        if bottom:
            bottoms.append(
                {
                    "type": "bottom",
                    "date": str(row["end_date"]),
                    "confirm_date": str(next_row["end_date"]),
                    "price": float(row["low"]),
                    "idx": int(row["norm_idx"]),
                }
            )
    return tops, bottoms


def latest_fractal(fractals: list[dict[str, float | str]], fallback_date: str, fallback_price: float) -> dict[str, float | str]:
    """取最近分型，若不存在则使用最近价格作为降级值。"""
    if fractals:
        return fractals[-1]
    return {"date": fallback_date, "price": fallback_price, "idx": -1}


def safe_float(value: object, default: float = 0.0) -> float:
    """把 CSV 中的字符串安全转成浮点数。"""
    try:
        if value == "":
            return default
        return float(value)
    except Exception:
        return default


def bool_text(flag: bool) -> str:
    """把布尔值转成中文。"""
    return "是" if flag else "否"


def yes_flag(value: str | bool | object) -> bool:
    """兼容中文布尔和 Python 布尔。"""
    return value is True or str(value) == "是"


def pct_change(start: float, end: float) -> float:
    """安全计算涨跌幅百分比。"""
    return (end / start - 1) * 100 if start else 0.0


def build_strokes(
    norm_df: pd.DataFrame,
    tops: list[dict[str, float | str | int]],
    bottoms: list[dict[str, float | str | int]],
    min_gap: int = 4,
    min_move_pct: float = 1.2,
) -> list[dict[str, float | str | int]]:
    """用交替确认分型构造笔，过滤过近和过弱的分型。"""
    fractals = sorted([*tops, *bottoms], key=lambda item: int(item["idx"]))
    pivots: list[dict[str, float | str | int]] = []
    for item in fractals:
        if not pivots:
            pivots.append(item)
            continue
        last = pivots[-1]
        if item["type"] == last["type"]:
            more_extreme = (item["type"] == "top" and float(item["price"]) > float(last["price"])) or (
                item["type"] == "bottom" and float(item["price"]) < float(last["price"])
            )
            if more_extreme:
                pivots[-1] = item
            continue
        gap = int(item["idx"]) - int(last["idx"])
        move = abs(pct_change(float(last["price"]), float(item["price"])))
        if gap >= min_gap and move >= min_move_pct:
            pivots.append(item)

    strokes: list[dict[str, float | str | int]] = []
    for start, end in zip(pivots, pivots[1:]):
        start_idx = int(start["idx"])
        end_idx = int(end["idx"])
        slice_df = norm_df[(norm_df["norm_idx"] >= start_idx) & (norm_df["norm_idx"] <= end_idx)]
        start_price = float(start["price"])
        end_price = float(end["price"])
        direction = "向上" if start["type"] == "bottom" and end["type"] == "top" else "向下"
        volume_sum = float(slice_df["volume"].sum()) if not slice_df.empty and "volume" in slice_df.columns else 0.0
        amplitude_pct = abs(pct_change(start_price, end_price))
        strokes.append(
            {
                "start_date": str(start["date"]),
                "end_date": str(end["date"]),
                "start_type": str(start["type"]),
                "end_type": str(end["type"]),
                "start_idx": start_idx,
                "end_idx": end_idx,
                "start_price": round(start_price, 4),
                "end_price": round(end_price, 4),
                "low": round(min(start_price, end_price), 4),
                "high": round(max(start_price, end_price), 4),
                "bars": max(end_idx - start_idx, 1),
                "direction": direction,
                "amplitude_pct": round(amplitude_pct, 4),
                "volume_sum": round(volume_sum, 2),
                "energy": round(amplitude_pct * math.log1p(max(volume_sum, 0.0)), 4),
            }
        )
    return strokes


def build_segments(strokes: list[dict[str, float | str | int]]) -> list[dict[str, float | str | int]]:
    """用连续三笔重叠关系构造线段级别结构。"""
    segments: list[dict[str, float | str | int]] = []
    i = 0
    while i <= len(strokes) - 3:
        window = strokes[i : i + 3]
        lower = max(float(item["low"]) for item in window)
        upper = min(float(item["high"]) for item in window)
        if lower > upper:
            i += 1
            continue
        j = i + 3
        while j < len(strokes):
            next_lower = max(lower, float(strokes[j]["low"]))
            next_upper = min(upper, float(strokes[j]["high"]))
            if next_lower <= next_upper:
                lower, upper = next_lower, next_upper
                j += 1
            else:
                break
        segment_strokes = strokes[i:j]
        segments.append(
            {
                "start_date": str(segment_strokes[0]["start_date"]),
                "end_date": str(segment_strokes[-1]["end_date"]),
                "direction": str(segment_strokes[-1]["direction"]),
                "lower": round(lower, 4),
                "upper": round(upper, 4),
                "stroke_count": len(segment_strokes),
            }
        )
        i = max(i + 1, j - 2)
    return segments


def build_centers(strokes: list[dict[str, float | str | int]]) -> list[dict[str, float | str | int]]:
    """从三笔重叠开始构造中枢，并对相邻重叠中枢做递归合并。"""
    raw_centers: list[dict[str, float | str | int]] = []
    for i in range(max(len(strokes) - 2, 0)):
        window = strokes[i : i + 3]
        lower = max(float(item["low"]) for item in window)
        upper = min(float(item["high"]) for item in window)
        if lower <= upper:
            raw_centers.append(
                {
                    "start_date": str(window[0]["start_date"]),
                    "end_date": str(window[-1]["end_date"]),
                    "lower": round(lower, 4),
                    "upper": round(upper, 4),
                    "stroke_count": 3,
                    "recursive_depth": 1,
                    "source_windows": 1,
                }
            )

    centers: list[dict[str, float | str | int]] = []
    for center in raw_centers:
        if not centers:
            centers.append(center)
            continue
        last = centers[-1]
        overlap_lower = max(float(last["lower"]), float(center["lower"]))
        overlap_upper = min(float(last["upper"]), float(center["upper"]))
        if overlap_lower <= overlap_upper:
            last.update(
                {
                    "end_date": center["end_date"],
                    "lower": round(overlap_lower, 4),
                    "upper": round(overlap_upper, 4),
                    "stroke_count": int(last["stroke_count"]) + 1,
                    "recursive_depth": int(last["recursive_depth"]) + 1,
                    "source_windows": int(last["source_windows"]) + 1,
                }
            )
        else:
            centers.append(center)
    return centers


def detect_divergence(strokes: list[dict[str, float | str | int]]) -> tuple[bool, str, str]:
    """比较同向笔能量，识别顶背驰风险或下跌衰竭线索。"""
    if len(strokes) < 3:
        return False, "无", "笔数量不足，暂不判断背驰。"
    last = strokes[-1]
    prev_same = next((item for item in reversed(strokes[:-1]) if item["direction"] == last["direction"]), None)
    if not prev_same:
        return False, "无", "缺少上一段同向笔，暂不判断背驰。"
    last_energy = float(last.get("energy", 0.0))
    prev_energy = float(prev_same.get("energy", 0.0))
    if last["direction"] == "向上" and float(last["end_price"]) >= float(prev_same["end_price"]) and last_energy < prev_energy * 0.86:
        return True, "顶背驰风险", f"最新向上笔创新高或接近新高，但能量 {last_energy:.2f} 低于上一向上笔 {prev_energy:.2f}，需警惕上攻衰竭。"
    if last["direction"] == "向下" and float(last["end_price"]) <= float(prev_same["end_price"]) and last_energy < prev_energy * 0.86:
        return False, "底背驰线索", f"最新向下笔继续探低但能量 {last_energy:.2f} 弱于上一向下笔 {prev_energy:.2f}，更像下跌衰竭线索而非上行风险。"
    return False, "无", f"最新同向笔能量 {last_energy:.2f}，上一同向笔能量 {prev_energy:.2f}，暂未形成明确背驰风险。"


def compute_chan_score(
    last_stroke_direction: str,
    is_range_bound: bool,
    breakout_center_upper: bool,
    pullback_holding: bool,
    standard_second_buy: bool,
    standard_third_buy: bool,
    divergence_risk: bool,
    center_count: int = 0,
    multi_period_ready: bool = False,
) -> float:
    """计算缠论结构分，满分 20。"""
    score = 0.0
    if last_stroke_direction == "向上":
        score += 4
    elif last_stroke_direction == "震荡":
        score += 2
    if breakout_center_upper:
        score += 4
    if pullback_holding:
        score += 4
    if standard_second_buy:
        score += 3
    if standard_third_buy:
        score += 4
    if is_range_bound:
        score += 1
    if center_count > 0:
        score += 1
    if multi_period_ready:
        score += 1
    if not divergence_risk:
        score += 2
    return round(min(score, 20), 2)


def classify_pool(total_score: float, divergence_risk: bool) -> str:
    """根据综合分和背离风险给出观察池分类，不输出买入建议。"""
    if total_score >= 75 and not divergence_risk:
        return "重点观察池"
    if total_score >= 55:
        return "普通观察池"
    return "剔除池"


def analyze_standard_chan_core(df: pd.DataFrame, period_label: str = "日线") -> dict[str, float | str | int | bool]:
    """运行单周期标准化缠论流水线，并返回可解释字段。"""
    if len(df) < 40:
        latest_date = str(df["date"].iloc[-1]) if not df.empty and "date" in df.columns else ""
        return {
            "period_label": period_label,
            "data_date": latest_date,
            "period_status": "历史数据不足",
            "chan_standard_level": "insufficient",
            "chan_structure_score_20": 0.0,
            "chan_structure_summary": f"{period_label}历史数据不足 40 根，无法稳定构造笔和中枢。",
        }

    latest = df.iloc[-1]
    close_now = float(latest["close"])
    norm_df = normalize_inclusion_bars(df)
    tops, bottoms = find_fractals(norm_df)
    strokes = build_strokes(norm_df, tops, bottoms)
    segments = build_segments(strokes)
    centers = build_centers(strokes)
    last20 = df.tail(20)
    range_high = float(last20["high"].max())
    range_low = float(last20["low"].min())
    range_pct = pct_change(range_low, range_high)
    is_range_bound = range_pct <= 18

    recent_top = latest_fractal(tops, str(latest["date"]), float(latest["high"]))
    recent_bottom = latest_fractal(bottoms, str(latest["date"]), float(latest["low"]))
    last_stroke_direction = str(strokes[-1]["direction"]) if strokes else "震荡"
    active_center = centers[-1] if centers else {}
    center_source = "三笔重叠中枢" if active_center else "20日分位降级中枢"
    center_upper = float(active_center.get("upper", last20["high"].quantile(0.75)))
    center_lower = float(active_center.get("lower", last20["low"].quantile(0.25)))

    vol20 = float(df["volume"].tail(20).mean()) if "volume" in df.columns else 0.0
    latest_volume = float(latest.get("volume", 0.0))
    price_breakout_pivot_upper = close_now > center_upper
    volume_confirmed_breakout = price_breakout_pivot_upper and vol20 > 0 and latest_volume >= vol20 * 1.15
    breakout_center_upper = price_breakout_pivot_upper and bool(active_center)
    if breakout_center_upper and volume_confirmed_breakout:
        breakout_interpretation = "价格突破有效中枢上沿，量能同步放大。"
    elif breakout_center_upper:
        breakout_interpretation = "价格突破有效中枢上沿，但量能确认不足。"
    elif price_breakout_pivot_upper:
        breakout_interpretation = "价格突破降级中枢上沿，需等待标准中枢确认。"
    else:
        breakout_interpretation = "价格尚未突破当前中枢上沿。"

    ma20 = float(df["close"].rolling(20).mean().iloc[-1])
    recent_low10 = float(df["low"].tail(10).min())
    pullback_holding = bool(active_center) and recent_low10 >= center_upper * 0.97 and close_now >= center_upper
    latest_bottom_idx = int(recent_bottom.get("idx", -1))
    latest_top_idx = int(recent_top.get("idx", -1))
    recent_bottom_age = len(norm_df) - 1 - latest_bottom_idx if latest_bottom_idx >= 0 else 999
    standard_second_buy = (
        bool(active_center)
        and recent_bottom_age <= 12
        and latest_bottom_idx > latest_top_idx
        and close_now > float(recent_bottom["price"]) * 1.025
        and close_now >= ma20 * 0.98
        and last_stroke_direction in {"向上", "震荡"}
    )
    standard_third_buy = bool(active_center) and breakout_center_upper and pullback_holding and close_now > center_upper
    divergence_risk, divergence_type, divergence_explanation = detect_divergence(strokes)

    if standard_second_buy:
        why_second_buy = (
            f"成立：已形成有效中枢 {center_lower:.2f}-{center_upper:.2f}，最近底分型距今 {recent_bottom_age} 根规范K线，"
            f"收盘较底分型反弹 {pct_change(float(recent_bottom['price']), close_now):.2f}%，且价格守住 MA20 附近。"
        )
    else:
        why_second_buy = (
            "不成立：需要同时满足有效中枢、近期确认底分型、底部反弹、价格修复到 MA20 附近；"
            f"当前中枢={'有' if active_center else '无'}，底分型距今 {recent_bottom_age} 根，最近笔 {last_stroke_direction}。"
        )
    if standard_third_buy:
        why_not_third_buy = "三买成立：价格突破有效中枢上沿后，最近回踩未有效跌回中枢，并重新站上上沿。"
    else:
        why_not_third_buy = (
            "三买不成立：标准三买要求先突破有效中枢，再回踩不破中枢上沿；"
            f"当前突破={bool_text(breakout_center_upper)}，回踩不破={bool_text(pullback_holding)}，中枢来源={center_source}。"
        )

    chan_standard_level = "standard" if active_center and len(strokes) >= 5 else ("developing" if len(strokes) >= 3 else "insufficient")
    chan_score = compute_chan_score(
        last_stroke_direction=last_stroke_direction,
        is_range_bound=is_range_bound,
        breakout_center_upper=breakout_center_upper,
        pullback_holding=pullback_holding,
        standard_second_buy=standard_second_buy,
        standard_third_buy=standard_third_buy,
        divergence_risk=divergence_risk,
        center_count=len(centers),
    )
    summary = (
        f"{period_label}标准化缠论：包含处理后 {len(norm_df)} 根K线，确认分型 {len(tops) + len(bottoms)} 个，"
        f"笔 {len(strokes)} 段，线段 {len(segments)} 段，中枢 {len(centers)} 个；最近一笔 {last_stroke_direction}。"
        f"{breakout_interpretation}{divergence_explanation}"
    )
    return {
        "period_label": period_label,
        "period_status": "ok",
        "data_date": str(latest["date"]),
        "chan_standard_level": chan_standard_level,
        "inclusion_bar_count": int(len(norm_df)),
        "fractal_count": int(len(tops) + len(bottoms)),
        "top_fractal_count": int(len(tops)),
        "bottom_fractal_count": int(len(bottoms)),
        "stroke_count": int(len(strokes)),
        "segment_count": int(len(segments)),
        "center_count": int(len(centers)),
        "active_center_start": str(active_center.get("start_date", "")),
        "active_center_end": str(active_center.get("end_date", "")),
        "active_center_stroke_count": int(active_center.get("stroke_count", 0) or 0),
        "center_recursive_depth": int(active_center.get("recursive_depth", 0) or 0),
        "center_source": center_source,
        "recent_top_date": str(recent_top["date"]),
        "recent_top_price": round(float(recent_top["price"]), 3),
        "recent_bottom_date": str(recent_bottom["date"]),
        "recent_bottom_price": round(float(recent_bottom["price"]), 3),
        "last_stroke_direction": last_stroke_direction,
        "is_range_bound": bool_text(is_range_bound),
        "range_20d_pct": round(range_pct, 3),
        "center_upper": round(center_upper, 3),
        "center_lower": round(center_lower, 3),
        "breakout_center_upper": bool_text(breakout_center_upper),
        "price_breakout_pivot_upper": bool_text(price_breakout_pivot_upper),
        "volume_confirmed_breakout": bool_text(volume_confirmed_breakout),
        "breakout_interpretation": breakout_interpretation,
        "pullback_holding": bool_text(pullback_holding),
        "approx_second_buy": bool_text(standard_second_buy),
        "approx_third_buy": bool_text(standard_third_buy),
        "standard_second_buy": bool_text(standard_second_buy),
        "standard_third_buy": bool_text(standard_third_buy),
        "divergence_risk": bool_text(divergence_risk),
        "chan_divergence_type": divergence_type,
        "chan_divergence_explanation": divergence_explanation,
        "why_second_buy": why_second_buy,
        "why_not_third_buy": why_not_third_buy,
        "chan_structure_summary": summary,
        "chan_structure_score_20": chan_score,
    }


def read_intraday_ohlcv(symbol: str, period: str) -> pd.DataFrame:
    """读取未来可接入的分钟线文件；当前没有文件时返回空表并由前端诚实展示。"""
    candidates = [
        PROJECT_ROOT / "outputs" / "intraday" / f"{symbol}_{period}.csv",
        PROJECT_ROOT / "outputs" / "minute" / f"{symbol}_{period}.csv",
        PROJECT_ROOT / "data" / "intraday" / f"{symbol}_{period}.csv",
        PROJECT_ROOT / "data" / "minute" / f"{symbol}_{period}.csv",
        PROJECT_ROOT / "web" / "assets" / "kline" / f"{symbol}_{period}.csv",
    ]
    for path in candidates:
        if not path.exists():
            continue
        try:
            df = pd.read_csv(path, dtype={"stock_code": str, "symbol": str}).fillna("")
            if "datetime" in df.columns and "date" not in df.columns:
                df = df.rename(columns={"datetime": "date"})
            required = {"date", "open", "high", "low", "close", "volume"}
            if required - set(df.columns):
                continue
            for col in ["open", "high", "low", "close", "volume", "turnover"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")
            df = df.dropna(subset=["open", "high", "low", "close"]).sort_values("date").tail(260).reset_index(drop=True)
            df.attrs["price_data_source"] = f"intraday_{period}"
            df.attrs["price_data_file"] = str(path)
            return df
        except Exception:
            continue
    return pd.DataFrame()


def analyze_multi_period(symbol: str, daily_core: dict[str, float | str | int | bool]) -> dict[str, float | str]:
    """日线 + 60m + 30m 共振框架；分钟线缺失时只标注待接入。"""
    period_results: dict[str, dict[str, float | str | int | bool]] = {"日线": daily_core}
    missing: list[str] = []
    for period, label in [("60m", "60分钟"), ("30m", "30分钟")]:
        frame = read_intraday_ohlcv(symbol, period)
        if frame.empty:
            missing.append(label)
            period_results[label] = {"period_status": "待接入分钟线", "chan_structure_score_20": 0.0}
        else:
            period_results[label] = analyze_standard_chan_core(frame, label)

    def period_signal(result: dict[str, float | str | int | bool]) -> str:
        if result.get("period_status") != "ok":
            return str(result.get("period_status", "缺失"))
        tags = []
        if yes_flag(result.get("standard_second_buy")):
            tags.append("二买")
        if yes_flag(result.get("standard_third_buy")):
            tags.append("三买")
        if yes_flag(result.get("breakout_center_upper")):
            tags.append("突破")
        if yes_flag(result.get("divergence_risk")):
            tags.append("背驰风险")
        return "、".join(tags) or str(result.get("last_stroke_direction", "震荡"))

    ready_results = [item for item in period_results.values() if item.get("period_status") == "ok"]
    bullish_count = sum(
        1
        for item in ready_results
        if (yes_flag(item.get("standard_second_buy")) or yes_flag(item.get("standard_third_buy")) or yes_flag(item.get("breakout_center_upper")))
        and not yes_flag(item.get("divergence_risk"))
    )
    ready = len(ready_results) == 3
    alignment = "三周期共振" if ready and bullish_count >= 2 else ("日线单周期有效，60m/30m待接入" if missing else "多周期未共振")
    return {
        "period_daily_signal": period_signal(period_results["日线"]),
        "period_60m_signal": period_signal(period_results["60分钟"]),
        "period_30m_signal": period_signal(period_results["30分钟"]),
        "multi_period_ready": bool_text(ready),
        "multi_period_score_15": round(15 * bullish_count / max(len(ready_results), 1), 2) if ready_results else 0.0,
        "multi_period_alignment": alignment,
        "multi_period_summary": (
            f"日线={period_signal(period_results['日线'])}；60分钟={period_signal(period_results['60分钟'])}；"
            f"30分钟={period_signal(period_results['30分钟'])}。"
            + ("当前本地未发现真实分钟线文件，已预留读取接口，接入后会自动纳入共振评分。" if missing else "")
        ),
    }


def signal_backtest(symbol: str, df: pd.DataFrame) -> list[dict[str, float | str | int]]:
    """逐日回放四类缠论信号，统计 10 日收益胜率和 20 日最大回撤。"""
    rows: list[dict[str, float | str | int]] = []
    if len(df) < 110:
        return rows
    signal_defs = [
        ("二买", "standard_second_buy", "return_positive"),
        ("三买", "standard_third_buy", "return_positive"),
        ("突破中枢", "breakout_center_upper", "return_positive"),
        ("背驰风险", "divergence_risk", "risk_hit"),
    ]
    events: dict[str, list[dict[str, float | str]]] = {name: [] for name, _, _ in signal_defs}
    for i in range(80, len(df) - 21):
        core = analyze_standard_chan_core(df.iloc[: i + 1].copy(), "日线")
        entry = float(df["close"].iloc[i])
        future_10 = float(df["close"].iloc[i + 10])
        future_low_20 = float(df["low"].iloc[i + 1 : i + 21].min())
        ret10 = pct_change(entry, future_10)
        max_dd20 = pct_change(entry, future_low_20)
        for name, key, mode in signal_defs:
            if not yes_flag(core.get(key)):
                continue
            win = ret10 > 0 if mode == "return_positive" else (ret10 <= 0 or max_dd20 <= -5)
            events[name].append({"return_10d": ret10, "max_drawdown_20d": max_dd20, "win": win})

    for name, items in events.items():
        count = len(items)
        win_count = sum(1 for item in items if item["win"])
        rows.append(
            {
                "stock_code": symbol,
                "signal_type": name,
                "sample_count": count,
                "win_rate": round(win_count / count * 100, 2) if count else 0.0,
                "avg_return_10d": round(sum(float(item["return_10d"]) for item in items) / count, 3) if count else 0.0,
                "max_drawdown_20d": round(min(float(item["max_drawdown_20d"]) for item in items), 3) if count else 0.0,
                "metric_note": "背驰风险胜率表示后续走弱/回撤被验证的比例。" if name == "背驰风险" else "胜率表示信号后 10 日收益为正的比例。",
            }
        )
    return rows


def analyze_one(symbol: str) -> tuple[dict[str, float | str], list[dict[str, float | str | int]]]:
    """对单只股票做标准化缠论结构分析和回测。"""
    df = read_ohlcv(symbol)
    if len(df) < 40:
        row = {
            "stock_code": symbol,
            "chan_error": "历史数据不足 40 日，无法进行缠论标准化结构分析。",
            "chan_structure_summary": "缠论标准化结构需要人工复核；当前历史数据不足。",
            "chan_structure_score_20": 0.0,
        }
        return row, []

    core = analyze_standard_chan_core(df, "日线")
    multi = analyze_multi_period(symbol, core)
    core["chan_structure_score_20"] = compute_chan_score(
        last_stroke_direction=str(core.get("last_stroke_direction", "震荡")),
        is_range_bound=yes_flag(core.get("is_range_bound")),
        breakout_center_upper=yes_flag(core.get("breakout_center_upper")),
        pullback_holding=yes_flag(core.get("pullback_holding")),
        standard_second_buy=yes_flag(core.get("standard_second_buy")),
        standard_third_buy=yes_flag(core.get("standard_third_buy")),
        divergence_risk=yes_flag(core.get("divergence_risk")),
        center_count=int(core.get("center_count", 0) or 0),
        multi_period_ready=yes_flag(multi.get("multi_period_ready")),
    )
    core["stock_code"] = symbol
    core["price_data_source"] = str(df.attrs.get("price_data_source", "unknown"))
    core["price_data_file"] = str(df.attrs.get("price_data_file", ""))
    core.update(multi)
    backtest_rows = signal_backtest(symbol, df)
    return core, backtest_rows


def enrich_scores(chan_df: pd.DataFrame, technical_df: pd.DataFrame) -> pd.DataFrame:
    """合并技术因子评分，计算 100 分综合观察分。"""
    if chan_df.empty:
        return chan_df

    score_cols = [
        "stock_code",
        "sequoia_signal_score_25",
        "technical_structure_score_25",
        "rps_strength_score_15",
        "risk_penalty_15",
        "ma_bullish",
        "macd_state",
        "rsi14",
        "kdj_state",
        "rps20",
        "rps60",
        "rps120",
    ]
    if not technical_df.empty:
        keep_cols = [col for col in score_cols if col in technical_df.columns]
        chan_df = chan_df.merge(technical_df[keep_cols], on="stock_code", how="left")

    for col in ["sequoia_signal_score_25", "technical_structure_score_25", "rps_strength_score_15", "risk_penalty_15"]:
        if col not in chan_df.columns:
            chan_df[col] = 0.0
        chan_df[col] = chan_df[col].map(safe_float)
    chan_df["chan_structure_score_20"] = chan_df["chan_structure_score_20"].map(safe_float)

    chan_df["total_score_100"] = (
        chan_df["sequoia_signal_score_25"]
        + chan_df["technical_structure_score_25"]
        + chan_df["rps_strength_score_15"]
        + chan_df["chan_structure_score_20"]
        - chan_df["risk_penalty_15"]
    ).clip(lower=0, upper=100)
    chan_df["total_score_100"] = chan_df["total_score_100"].round(2)
    chan_df["pool_level"] = chan_df.apply(
        lambda row: classify_pool(float(row["total_score_100"]), str(row.get("divergence_risk", "")) == "是"),
        axis=1,
    )
    return chan_df


def write_outputs(out: pd.DataFrame) -> None:
    """写出 CSV 和 Markdown 报告片段。"""
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")

    lines = [
        "# 缠论结构观察",
        "",
        "说明：本文件为标准化缠论工程实现，包含包含处理、确认分型、笔、线段、中枢递归、信号解释；仍需人工复核。",
        "分钟线缺失时，多周期字段会显示待接入，不会伪造 60m/30m 共振。",
        "仅用于研究复盘和观察池，不做自动交易，不做实盘下单。",
        "如果 `outputs/full_market_recent_price_cache.csv` 比数据库更新，候选股会优先使用该独立缓存分析；报告中会标注行情来源。",
        "",
        "## 综合评分规则",
        "",
        "- 总分 100 分 = Sequoia-X 策略信号 25 分 + 技术指标结构 25 分 + 相对强度 RPS 15 分 + 缠论结构 20 分 - 风险扣分 15 分。",
        "- 观察池分类仅用于复盘排序，不代表买入建议。",
        "",
    ]

    if out.empty:
        lines.extend(["## 无可分析股票", "", "候选池为空或数据不足，未生成缠论结构结果。", ""])
    else:
        for _, row in out.iterrows():
            title_name = row.get("stock_name", "") or row["stock_code"]
            lines.extend(
                [
                    f"## {title_name}（{row['stock_code']}）",
                    "",
                    f"- 行业/板块：{row.get('industry', '')} / {row.get('sector', '')}",
                    f"- 所属策略：{row.get('strategies', '')}",
                    f"- 行情来源：{row.get('price_data_source', '')}（{row.get('price_data_file', '')}）",
                    f"- 算法级别：{row.get('chan_standard_level', '')}；包含处理后K线：{row.get('inclusion_bar_count', '')}；确认分型：{row.get('fractal_count', '')}",
                    f"- 笔/线段/中枢：{row.get('stroke_count', '')} / {row.get('segment_count', '')} / {row.get('center_count', '')}；递归深度：{row.get('center_recursive_depth', '')}",
                    f"- 最近顶分型：{row.get('recent_top_date', '')}，价格 {row.get('recent_top_price', '')}",
                    f"- 最近底分型：{row.get('recent_bottom_date', '')}，价格 {row.get('recent_bottom_price', '')}",
                    f"- 最近一笔方向：{row.get('last_stroke_direction', '')}",
                    f"- 是否处于震荡区间：{row.get('is_range_bound', '')}；近20日区间宽度：{row.get('range_20d_pct', '')}%",
                    f"- 中枢：上沿 {row.get('center_upper', '')}，下沿 {row.get('center_lower', '')}；来源：{row.get('center_source', '')}",
                    f"- 价格是否突破中枢上沿：{row.get('price_breakout_pivot_upper', row.get('breakout_center_upper', ''))}",
                    f"- 突破量能是否确认：{row.get('volume_confirmed_breakout', '')}",
                    f"- 突破解读：{row.get('breakout_interpretation', '')}",
                    f"- 是否回踩不破：{row.get('pullback_holding', '')}",
                    f"- 标准二买/三买观察：二买={row.get('standard_second_buy', row.get('approx_second_buy', ''))}，三买={row.get('standard_third_buy', row.get('approx_third_buy', ''))}",
                    f"- 二买解释：{row.get('why_second_buy', '')}",
                    f"- 三买解释：{row.get('why_not_third_buy', '')}",
                    f"- 背驰风险：{row.get('divergence_risk', '')}；{row.get('chan_divergence_explanation', '')}",
                    f"- 多周期共振：{row.get('multi_period_alignment', '')}；{row.get('multi_period_summary', '')}",
                    f"- 结构说明：{row.get('chan_structure_summary', '')}",
                    f"- 综合评分：{row.get('total_score_100', '')}/100；观察池：{row.get('pool_level', '')}",
                    "",
                ]
            )

    OUTPUT_MD.write_text("\n".join(lines), encoding="utf-8")


def write_backtest_outputs(backtest: pd.DataFrame) -> None:
    """写出缠论信号回测表和摘要。"""
    BACKTEST_CSV.parent.mkdir(parents=True, exist_ok=True)
    backtest.to_csv(BACKTEST_CSV, index=False, encoding="utf-8-sig")
    lines = [
        "# 缠论信号回测",
        "",
        "说明：按历史日线逐日回放二买、三买、突破中枢、背驰风险四类信号；仅用于研究复盘，不构成投资建议。",
        "二买/三买/突破中枢胜率表示信号后 10 日收益为正的比例；背驰风险胜率表示后续走弱或 20 日内回撤超过 5% 的验证比例。",
        "",
    ]
    if backtest.empty:
        lines.extend(["暂无足够样本。", ""])
    else:
        for signal_type, group in backtest.groupby("signal_type"):
            sample = int(group["sample_count"].sum())
            weighted_win = (
                (group["win_rate"] * group["sample_count"]).sum() / sample if sample else 0.0
            )
            avg_return = (group["avg_return_10d"] * group["sample_count"]).sum() / sample if sample else 0.0
            max_dd = float(group["max_drawdown_20d"].min()) if sample else 0.0
            lines.extend(
                [
                    f"## {signal_type}",
                    "",
                    f"- 总样本：{sample}",
                    f"- 加权胜率：{weighted_win:.2f}%",
                    f"- 平均10日收益：{avg_return:.3f}%",
                    f"- 最差20日最大回撤：{max_dd:.3f}%",
                    "",
                ]
            )
    BACKTEST_MD.write_text("\n".join(lines), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="计算候选股缠论近似结构")
    parser.add_argument("--input", default=str(INPUT_CSV), help="Sequoia-X 增强候选池 CSV")
    parser.add_argument("--technical", default=str(TECHNICAL_CSV), help="技术因子评分 CSV")
    return parser.parse_args()


def main() -> int:
    """主入口。"""
    global PRICE_CACHE_DF
    args = parse_args()
    detect_db_layout(DB_PATH)
    ensure_price_cache_valid()
    PRICE_CACHE_DF = load_full_market_cache()
    candidates = read_candidates(Path(args.input))
    if candidates.empty:
        write_outputs(pd.DataFrame())
        print(f"缠论结构 CSV 已生成：{OUTPUT_CSV}")
        print(f"缠论结构 Markdown 已生成：{OUTPUT_MD}")
        return 0

    rows: list[dict[str, float | str]] = []
    backtest_rows: list[dict[str, float | str | int]] = []
    for code in candidates["stock_code"].tolist():
        row, signal_rows = analyze_one(code)
        rows.append(row)
        backtest_rows.extend(signal_rows)
    chan_df = candidates.merge(pd.DataFrame(rows), on="stock_code", how="left")
    technical_df = read_technical_scores(Path(args.technical))
    out = enrich_scores(chan_df, technical_df)
    backtest_df = pd.DataFrame(backtest_rows)
    if not backtest_df.empty:
        names = candidates[["stock_code", "stock_name", "industry"]].drop_duplicates()
        backtest_df = backtest_df.merge(names, on="stock_code", how="left")
    write_outputs(out)
    write_backtest_outputs(backtest_df)
    print(f"缠论结构 CSV 已生成：{OUTPUT_CSV}")
    print(f"缠论结构 Markdown 已生成：{OUTPUT_MD}")
    print(f"缠论信号回测 CSV 已生成：{BACKTEST_CSV}")
    print(f"缠论信号回测 Markdown 已生成：{BACKTEST_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
