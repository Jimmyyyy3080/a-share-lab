"""候选股票技术因子增强模块。

本脚本只读取 Sequoia-X 本地 SQLite 和当前候选池 CSV，不修改 Sequoia-X 源码。
输出：
- outputs/technical_factor_scores.csv
- outputs/technical_factor_scores.md

所有结论仅用于研究复盘，不做自动交易，不做实盘下单。
"""

from __future__ import annotations

import argparse
import csv
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from validate_price_cache import validate_cache


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "Sequoia-X" / "data" / "sequoia_v2.db"
INPUT_CSV = PROJECT_ROOT / "outputs" / "sequoia_result_enriched.csv"
OUTPUT_CSV = PROJECT_ROOT / "outputs" / "technical_factor_scores.csv"
OUTPUT_MD = PROJECT_ROOT / "outputs" / "technical_factor_scores.md"
FULL_MARKET_CACHE = PROJECT_ROOT / "outputs" / "full_market_recent_price_cache.csv"

# 全市场缓存只有覆盖足够广时才用于 RPS 横截面计算，避免小样本排名误导。
MIN_CACHE_RPS_STOCK_COUNT = 3000
PRICE_CACHE_DF: pd.DataFrame | None = None


def ensure_price_cache_valid() -> None:
    """如果存在全市场缓存，先校验价格口径；失败时停止正式计算。"""
    if not FULL_MARKET_CACHE.exists():
        return
    payload = validate_cache(FULL_MARKET_CACHE, write_outputs=True)
    if not payload.get("is_valid"):
        raise RuntimeError("行情缓存价格校验失败，请先修复价格口径。")


@dataclass
class DbLayout:
    """记录自动检测到的数据库表结构。"""

    table: str
    columns: list[str]


def detect_db_layout(db_path: Path) -> DbLayout:
    """自动检测 Sequoia-X 日线表和字段，避免硬编码失败。"""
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
    """读取候选池，去除空代码并保留股票基础信息。"""
    df = pd.read_csv(path, dtype=str).fillna("")
    df = df[df["stock_code"].astype(str).str.len() > 0].copy()
    if df.empty:
        return df
    grouped = (
        df.groupby("stock_code", as_index=False)
        .agg(
            stock_name=("stock_name", "first"),
            industry=("industry", "first"),
            sector=("sector", "first"),
            concept=("concept", "first"),
            strategies=("strategy_chinese_name", lambda s: "、".join(sorted(set(x for x in s if x)))),
            raw_strategies=("strategy", lambda s: "、".join(sorted(set(x for x in s if x)))),
            sequoia_reason=("reason", "first"),
            risk_note=("risk_note", "first"),
        )
    )
    return grouped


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
        df = df.dropna(subset=["close"])
        return df[["symbol", "date", "open", "high", "low", "close", "volume", "turnover"]].sort_values(["symbol", "date"])
    except Exception:
        return pd.DataFrame()


def should_use_cache_for_rps() -> bool:
    """判断全市场缓存是否足够用于 RPS 横截面排名。"""
    return PRICE_CACHE_DF is not None and not PRICE_CACHE_DF.empty and PRICE_CACHE_DF["symbol"].nunique() >= MIN_CACHE_RPS_STOCK_COUNT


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
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["close"])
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


def compute_full_market_rps(periods: tuple[int, ...] = (20, 60, 120)) -> dict[int, dict[str, dict[str, float | str]]]:
    """计算全市场 RPS 百分位；不足 N 个交易日时保留状态和原因。"""
    global PRICE_CACHE_DF
    if should_use_cache_for_rps():
        df = PRICE_CACHE_DF[["symbol", "date", "close"]].copy().sort_values(["symbol", "date"])
        source = "full_market_recent_price_cache"
    else:
        with sqlite3.connect(DB_PATH) as conn:
            df = pd.read_sql("SELECT symbol, date, close FROM stock_daily ORDER BY symbol, date", conn)
        source = "sequoia_x_sqlite"
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df.dropna(subset=["close"])
    rps_maps: dict[int, dict[str, dict[str, float | str]]] = {}
    for period in periods:
        pct_col = f"pct_{period}"
        work = df.copy()
        work["bar_count"] = work.groupby("symbol")["close"].transform("count")
        work[pct_col] = work.groupby("symbol")["close"].pct_change(periods=period)
        latest_all = work.sort_values(["symbol", "date"]).groupby("symbol").tail(1).copy()
        latest = latest_all.dropna(subset=[pct_col]).copy()
        latest = latest.copy()
        latest[f"rps_{period}"] = latest[pct_col].rank(pct=True) * 100
        period_map: dict[str, dict[str, float | str]] = {}
        for _, row in latest.iterrows():
            period_map[str(row["symbol"])] = {
                "value": float(row[f"rps_{period}"]),
                "status": "ok",
                "reason": f"基于{source}按最近 {period} 个交易日前后涨跌幅做全市场横截面排名。",
            }
        for _, row in latest_all.iterrows():
            symbol = str(row["symbol"])
            if symbol not in period_map:
                bar_count = int(row.get("bar_count") or 0)
                period_map[symbol] = {
                    "value": "",
                    "status": "insufficient_data",
                    "reason": f"有效交易日数量 {bar_count} 不足 {period + 1}，无法计算 RPS{period}。",
                }
        rps_maps[period] = period_map
    return rps_maps


def rps_value(rps_maps: dict[int, dict[str, dict[str, float | str]]], period: int, symbol: str) -> float | str:
    """读取 RPS 值；数据不足时返回空字符串，避免误写 0。"""
    return rps_maps.get(period, {}).get(symbol, {}).get("value", "")


def rps_status(rps_maps: dict[int, dict[str, dict[str, float | str]]], period: int, symbol: str) -> str:
    """读取 RPS 状态。"""
    return str(rps_maps.get(period, {}).get(symbol, {}).get("status", "missing"))


def rps_reason(rps_maps: dict[int, dict[str, dict[str, float | str]]], period: int, symbol: str) -> str:
    """读取 RPS 原因。"""
    return str(rps_maps.get(period, {}).get(symbol, {}).get("reason", "未找到该股票的 RPS 横截面数据。"))


def ema(series: pd.Series, span: int) -> pd.Series:
    """计算 EMA。"""
    return series.ewm(span=span, adjust=False).mean()


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """计算 RSI。"""
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.replace(0, pd.NA)
    return 100 - 100 / (1 + rs)


def kdj(df: pd.DataFrame, period: int = 9) -> tuple[pd.Series, pd.Series, pd.Series]:
    """计算 KDJ。"""
    low_min = df["low"].rolling(period).min()
    high_max = df["high"].rolling(period).max()
    rsv = (df["close"] - low_min) / (high_max - low_min).replace(0, pd.NA) * 100
    k = rsv.ewm(alpha=1 / 3, adjust=False).mean()
    d = k.ewm(alpha=1 / 3, adjust=False).mean()
    j = 3 * k - 2 * d
    return k, d, j


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """计算 ATR。"""
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.rolling(period).mean()


def pct_change(close: pd.Series, period: int) -> float:
    """计算指定周期涨跌幅百分比。"""
    if len(close) <= period or close.iloc[-period - 1] == 0:
        return float("nan")
    return (close.iloc[-1] / close.iloc[-period - 1] - 1) * 100


def score_technical(row: dict[str, float | str]) -> tuple[float, float]:
    """计算技术结构分和风险扣分。"""
    score = 0.0
    risk = 0.0

    if row["ma_bullish"] == "是":
        score += 6
    elif row["ma_bullish"] == "局部多头":
        score += 3

    if row["distance_to_20d_high_pct"] >= -3:
        score += 4
    elif row["distance_to_20d_high_pct"] >= -8:
        score += 2

    if 0 <= row["pct_20d"] <= 25:
        score += 4
    elif row["pct_20d"] > 25:
        score += 2
        risk += 2

    if row["volume_expand"] == "是":
        score += 3

    if row["macd_state"] == "金叉":
        score += 3
    elif row["macd_state"] == "多头":
        score += 2
    elif row["macd_state"] == "死叉":
        risk += 3

    if 45 <= row["rsi14"] <= 70:
        score += 3
    elif row["rsi14"] > 80:
        risk += 3
    elif row["rsi14"] < 35:
        risk += 2

    if row["kdj_state"] == "金叉":
        score += 2
    elif row["kdj_state"] == "高位钝化":
        score += 1
        risk += 2
    elif row["kdj_state"] == "死叉":
        risk += 2

    if row["atr14_pct"] > 8:
        risk += 3
    elif row["atr14_pct"] > 5:
        risk += 1

    return min(score, 25), min(risk, 15)


def compute_one(symbol: str, rps_maps: dict[int, dict[str, dict[str, float | str]]]) -> dict[str, float | str]:
    """计算单只股票的技术指标。"""
    df = read_ohlcv(symbol)
    if len(df) < 60:
        return {"stock_code": symbol, "error": "历史数据不足 60 日，无法完整计算。"}

    close = df["close"]
    volume = df["volume"]
    latest = df.iloc[-1]
    prev = df.iloc[-2]

    for period in [5, 10, 20, 60]:
        df[f"ma{period}"] = close.rolling(period).mean()
    df["vol_ma5"] = volume.rolling(5).mean()
    df["vol_ma20"] = volume.rolling(20).mean()

    dif = ema(close, 12) - ema(close, 26)
    dea = ema(dif, 9)
    macd_bar = 2 * (dif - dea)
    rsi14 = rsi(close, 14)
    k, d, j = kdj(df)
    atr14 = atr(df)

    ma5, ma10, ma20, ma60 = [float(df[f"ma{p}"].iloc[-1]) for p in [5, 10, 20, 60]]
    if ma5 > ma10 > ma20 > ma60:
        ma_bullish = "是"
    elif ma5 > ma20 and ma20 > ma60:
        ma_bullish = "局部多头"
    else:
        ma_bullish = "否"

    high20 = float(df["high"].tail(20).max())
    low20 = float(df["low"].tail(20).min())
    high120 = float(df["high"].tail(120).max())
    low120 = float(df["low"].tail(120).min())
    close_now = float(latest["close"])

    macd_state = "多头" if dif.iloc[-1] > dea.iloc[-1] else "空头"
    if dif.iloc[-2] <= dea.iloc[-2] and dif.iloc[-1] > dea.iloc[-1]:
        macd_state = "金叉"
    elif dif.iloc[-2] >= dea.iloc[-2] and dif.iloc[-1] < dea.iloc[-1]:
        macd_state = "死叉"

    kdj_state = "多头" if k.iloc[-1] > d.iloc[-1] else "空头"
    if k.iloc[-2] <= d.iloc[-2] and k.iloc[-1] > d.iloc[-1]:
        kdj_state = "金叉"
    elif k.iloc[-2] >= d.iloc[-2] and k.iloc[-1] < d.iloc[-1]:
        kdj_state = "死叉"
    elif k.iloc[-1] > 80 and d.iloc[-1] > 80:
        kdj_state = "高位钝化"

    row: dict[str, float | str] = {
        "stock_code": symbol,
        "data_date": str(latest["date"]),
        "price_data_source": str(df.attrs.get("price_data_source", "unknown")),
        "price_data_file": str(df.attrs.get("price_data_file", "")),
        "close": round(close_now, 3),
        "ma5": round(ma5, 3),
        "ma10": round(ma10, 3),
        "ma20": round(ma20, 3),
        "ma60": round(ma60, 3),
        "ma_bullish": ma_bullish,
        "pct_20d": round(pct_change(close, 20), 3),
        "pct_60d": round(pct_change(close, 60), 3),
        "position_120d_pct": round((close_now - low120) / (high120 - low120) * 100, 3) if high120 > low120 else 0,
        "distance_to_20d_high_pct": round((close_now / high20 - 1) * 100, 3) if high20 else 0,
        "distance_to_20d_low_pct": round((close_now / low20 - 1) * 100, 3) if low20 else 0,
        "volume_expand": "是" if latest["volume"] > df["vol_ma20"].iloc[-1] * 1.5 else "否",
        "vol_ma5": round(float(df["vol_ma5"].iloc[-1]), 3),
        "vol_ma20": round(float(df["vol_ma20"].iloc[-1]), 3),
        "vol5_vol20_ratio": round(float(df["vol_ma5"].iloc[-1] / df["vol_ma20"].iloc[-1]), 3)
        if df["vol_ma20"].iloc[-1]
        else 0,
        "macd_dif": round(float(dif.iloc[-1]), 4),
        "macd_dea": round(float(dea.iloc[-1]), 4),
        "macd_bar": round(float(macd_bar.iloc[-1]), 4),
        "macd_state": macd_state,
        "rsi14": round(float(rsi14.iloc[-1]), 3),
        "kdj_k": round(float(k.iloc[-1]), 3),
        "kdj_d": round(float(d.iloc[-1]), 3),
        "kdj_j": round(float(j.iloc[-1]), 3),
        "kdj_state": kdj_state,
        "atr14": round(float(atr14.iloc[-1]), 3),
        "atr14_pct": round(float(atr14.iloc[-1] / close_now * 100), 3) if close_now else 0,
        "rps20": round(float(rps_value(rps_maps, 20, symbol)), 3) if rps_value(rps_maps, 20, symbol) != "" else "",
        "rps60": round(float(rps_value(rps_maps, 60, symbol)), 3) if rps_value(rps_maps, 60, symbol) != "" else "",
        "rps120": round(float(rps_value(rps_maps, 120, symbol)), 3) if rps_value(rps_maps, 120, symbol) != "" else "",
        "rps120_status": rps_status(rps_maps, 120, symbol),
        "rps120_reason": rps_reason(rps_maps, 120, symbol),
        "sequoia_signal_score_25": 25.0,
    }
    tech_score, risk_penalty = score_technical(row)
    valid_rps = [float(row[key]) for key in ["rps20", "rps60", "rps120"] if row.get(key) != ""]
    avg_rps = sum(valid_rps) / len(valid_rps) if valid_rps else 0
    row["technical_structure_score_25"] = round(tech_score, 2)
    row["rps_strength_score_15"] = round(min(max(avg_rps / 100 * 15, 0), 15), 2)
    row["risk_penalty_15"] = round(risk_penalty, 2)
    return row


def write_outputs(rows: list[dict[str, float | str]], candidates: pd.DataFrame) -> None:
    """写出 CSV 和 Markdown。"""
    out = pd.DataFrame(rows)
    if not out.empty and not candidates.empty:
        out = candidates.merge(out, on="stock_code", how="left")
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")

    lines = [
        "# 技术因子评分",
        "",
        "说明：本文件基于 Sequoia-X 本地 SQLite 日线数据计算，仅用于研究复盘，不做自动交易，不做实盘下单。",
        "如果 `outputs/full_market_recent_price_cache.csv` 比数据库更新，候选股会优先使用该独立缓存计算；报告中会标注行情来源。",
        "",
    ]
    for _, row in out.iterrows():
        if row.get("error"):
            lines.extend([f"## {row.get('stock_name', '')}（{row['stock_code']}）", "", f"- 错误：{row['error']}", ""])
            continue
        lines.extend(
            [
                f"## {row.get('stock_name', row['stock_code'])}（{row['stock_code']}）",
                "",
                f"- 所属策略：{row.get('strategies', '')}",
                f"- 行业/板块：{row.get('industry', '')} / {row.get('sector', '')}",
                f"- 行情来源：{row.get('price_data_source', '')}（{row.get('price_data_file', '')}）",
                f"- MA5/MA10/MA20/MA60：{row['ma5']} / {row['ma10']} / {row['ma20']} / {row['ma60']}",
                f"- 均线多头排列：{row['ma_bullish']}",
                f"- 20日/60日涨跌幅：{row['pct_20d']}% / {row['pct_60d']}%",
                f"- 120日相对位置：{row['position_120d_pct']}%",
                f"- 距20日最高/最低：{row['distance_to_20d_high_pct']}% / {row['distance_to_20d_low_pct']}%",
                f"- 成交量放大：{row['volume_expand']}；5日/20日均量比：{row['vol5_vol20_ratio']}",
                f"- MACD：DIF={row['macd_dif']}，DEA={row['macd_dea']}，柱={row['macd_bar']}，状态={row['macd_state']}",
                f"- RSI14：{row['rsi14']}",
                f"- KDJ：K={row['kdj_k']}，D={row['kdj_d']}，J={row['kdj_j']}，状态={row['kdj_state']}",
                f"- ATR14/ATR占收盘比例：{row['atr14']} / {row['atr14_pct']}%",
                f"- RPS20/RPS60/RPS120：{row['rps20']} / {row['rps60']} / {row['rps120']}",
                f"- RPS120 状态：{row.get('rps120_status', '')}；原因：{row.get('rps120_reason', '')}",
                f"- 分项评分：Sequoia-X={row['sequoia_signal_score_25']}/25，技术结构={row['technical_structure_score_25']}/25，RPS={row['rps_strength_score_15']}/15，风险扣分={row['risk_penalty_15']}/15",
                "",
            ]
        )
    OUTPUT_MD.write_text("\n".join(lines), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="计算候选股技术因子评分")
    parser.add_argument("--input", default=str(INPUT_CSV), help="Sequoia-X 增强候选池 CSV")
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
        write_outputs([], candidates)
        return 0

    try:
        rps_maps = compute_full_market_rps()
    except Exception:
        # 全市场 RPS 失败时降级为空，后续分数按 0 处理。
        rps_maps = {}

    rows = [compute_one(code, rps_maps) for code in candidates["stock_code"].tolist()]
    write_outputs(rows, candidates)
    print(f"技术因子 CSV 已生成：{OUTPUT_CSV}")
    print(f"技术因子 Markdown 已生成：{OUTPUT_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
