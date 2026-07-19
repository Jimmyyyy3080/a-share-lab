#!/usr/bin/env python3
"""Build compact JSON/JS data for the local A-share visual dashboard.

This script only reads local research outputs and writes dashboard artifacts.
It does not modify Sequoia-X, databases, broker accounts, or trading state.
"""

from __future__ import annotations

import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
DATA = ROOT / "data"
WEB_ASSETS = ROOT / "web" / "assets"
KLINE_DIR = WEB_ASSETS / "kline"
CONCEPT_MEMBERSHIP_CSV = OUTPUTS / "eastmoney_concept_membership.csv"

# Strategy explanations loader
sys.path.insert(0, str(ROOT))
from scripts.strategy_explanations import load_strategy_explanations  # noqa: E402
OUTPUTS = ROOT / "outputs"
DATA = ROOT / "data"
WEB_ASSETS = ROOT / "web" / "assets"
KLINE_DIR = WEB_ASSETS / "kline"
CONCEPT_MEMBERSHIP_CSV = OUTPUTS / "eastmoney_concept_membership.csv"


def safe_float(value: Any, digits: int | None = 4) -> float | None:
    try:
        if value is None or pd.isna(value):
            return None
        number = float(value)
        if math.isnan(number) or math.isinf(number):
            return None
        return round(number, digits) if digits is not None else number
    except Exception:
        return None


def safe_int(value: Any) -> int | None:
    try:
        if value is None or pd.isna(value):
            return None
        return int(value)
    except Exception:
        return None


def read_csv(path: Path, **kwargs: Any) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        kwargs.setdefault("low_memory", False)
        return pd.read_csv(path, **kwargs)
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] failed to read {path}: {type(exc).__name__}: {exc}")
        return pd.DataFrame()


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] failed to read {path}: {type(exc).__name__}: {exc}")
        return {}


def clean_code(value: Any) -> str:
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip()
    if "." in text and text.replace(".", "", 1).isdigit():
        text = text.split(".")[0]
    return text.zfill(6) if text.isdigit() else text


def finite_number(value: Any) -> float | None:
    number = safe_float(value, None)
    return number if number is not None and math.isfinite(number) else None


def repair_metric(raw: Any, fallback: Any, threshold: float, label: str) -> tuple[float | None, str]:
    raw_number = finite_number(raw)
    fallback_number = finite_number(fallback)
    if raw_number is None:
        return fallback_number, f"{label}:missing->fallback" if fallback_number is not None else f"{label}:missing"
    if abs(raw_number) > threshold:
        if fallback_number is not None and abs(fallback_number) <= threshold:
            return fallback_number, f"{label}:extreme({round(raw_number, 4)})->fallback({round(fallback_number, 4)})"
        return None, f"{label}:extreme({round(raw_number, 4)})->blocked"
    return raw_number, ""


def records(df: pd.DataFrame, columns: list[str], limit: int | None = None) -> list[dict[str, Any]]:
    if df.empty:
        return []
    work = df.copy()
    for col in columns:
        if col not in work.columns:
            work[col] = None
    if limit is not None:
        work = work.head(limit)
    out: list[dict[str, Any]] = []
    for _, row in work[columns].iterrows():
        item: dict[str, Any] = {}
        for col, value in row.items():
            if isinstance(value, float):
                item[col] = safe_float(value, 4)
            elif pd.isna(value):
                item[col] = None
            else:
                item[col] = value.item() if hasattr(value, "item") else value
        if "stock_code" in item:
            item["stock_code"] = clean_code(item["stock_code"])
        out.append(item)
    return out


def load_price_frame() -> pd.DataFrame:
    df = read_csv(OUTPUTS / "full_market_recent_price_cache.csv")
    if df.empty:
        return df
    df["stock_code"] = df["stock_code"].map(clean_code)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    for col in ["open", "high", "low", "close", "volume", "amount"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["stock_code", "date", "close"])
    return df.sort_values(["stock_code", "date"])


def add_price_features(price: pd.DataFrame) -> pd.DataFrame:
    if price.empty:
        return price
    grouped = price.groupby("stock_code", group_keys=False)
    price = price.copy()
    price["prev_close"] = grouped["close"].shift(1)
    price["pct_1d"] = (price["close"] / price["prev_close"] - 1.0) * 100
    price["pct_5d"] = grouped["close"].pct_change(5) * 100
    price["pct_20d"] = grouped["close"].pct_change(20) * 100
    price["pct_60d"] = grouped["close"].pct_change(60) * 100
    price["ma5"] = grouped["close"].transform(lambda s: s.rolling(5, min_periods=3).mean())
    price["ma10"] = grouped["close"].transform(lambda s: s.rolling(10, min_periods=5).mean())
    price["ma20"] = grouped["close"].transform(lambda s: s.rolling(20, min_periods=10).mean())
    price["ma60"] = grouped["close"].transform(lambda s: s.rolling(60, min_periods=20).mean())
    price["above_ma20"] = price["close"] > price["ma20"]
    return price


def latest_snapshot(price: pd.DataFrame) -> pd.DataFrame:
    if price.empty:
        return pd.DataFrame()
    latest_date = price["date"].max()
    snap = price[price["date"] == latest_date].copy()
    basics = read_csv(DATA / "stock_basic_cache.csv")
    if not basics.empty:
        basics["stock_code"] = basics["stock_code"].map(clean_code)
        snap = snap.merge(
            basics[["stock_code", "stock_name", "industry", "sector", "concept"]],
            on="stock_code",
            how="left",
        )
    return snap


def load_concept_membership() -> pd.DataFrame:
    """Load real Eastmoney board/concept membership generated from a-stock-data logic."""
    concept = read_csv(CONCEPT_MEMBERSHIP_CSV, dtype={"stock_code": str})
    if concept.empty or "stock_code" not in concept.columns:
        return pd.DataFrame()
    concept = concept.copy()
    concept["stock_code"] = concept["stock_code"].map(clean_code)
    keep_cols = [
        "stock_code",
        "primary_theme",
        "concept_tags",
        "industry_boards",
        "region_boards",
        "index_boards",
        "all_boards",
        "board_codes",
        "board_count",
        "source",
        "fetched_at",
    ]
    for col in keep_cols:
        if col not in concept.columns:
            concept[col] = None
    concept = concept[keep_cols].drop_duplicates("stock_code", keep="last")
    return concept


def merge_concept_membership(frame: pd.DataFrame, concept: pd.DataFrame) -> pd.DataFrame:
    """Attach real concept tags and primary theme to any stock-level frame."""
    if frame.empty or concept.empty or "stock_code" not in frame.columns:
        return frame
    work = frame.copy()
    work["stock_code"] = work["stock_code"].map(clean_code)
    drop_cols = [col for col in concept.columns if col != "stock_code" and col in work.columns]
    if drop_cols:
        work = work.drop(columns=drop_cols)
    return work.merge(concept, on="stock_code", how="left")


def add_security_theme(frame: pd.DataFrame, concept: pd.DataFrame | None = None) -> pd.DataFrame:
    """Resolve the display theme, preferring real Eastmoney concepts then local fallback."""
    if frame.empty:
        return frame
    work = merge_concept_membership(frame, concept if concept is not None else pd.DataFrame())
    fallback = work.apply(infer_security_theme, axis=1)
    primary = work["primary_theme"] if "primary_theme" in work.columns else pd.Series([None] * len(work), index=work.index)
    work["security_theme"] = primary.where(primary.notna() & (primary.astype(str).str.strip() != ""), fallback)
    return work


def build_market(price: pd.DataFrame, snap: pd.DataFrame) -> dict[str, Any]:
    freshness = read_json(OUTPUTS / "data_freshness.json")
    latest_date = price["date"].max().strftime("%Y-%m-%d") if not price.empty else ""
    if snap.empty:
        return {"latest_trade_date": latest_date, "status": "missing"}

    up = int((snap["pct_1d"] > 0).sum())
    down = int((snap["pct_1d"] < 0).sum())
    flat = int((snap["pct_1d"].fillna(0) == 0).sum())
    above_ma20 = int(snap["above_ma20"].fillna(False).sum())
    strong_20 = int((snap["pct_20d"] >= 20).sum())
    weak_20 = int((snap["pct_20d"] <= -15).sum())
    adv_ratio = up / max(up + down, 1)
    ma20_ratio = above_ma20 / max(len(snap), 1)
    median_5d = safe_float(snap["pct_5d"].median(), 4)
    median_1d = safe_float(snap["pct_1d"].median(), 4)
    total_amount = safe_float(snap["amount"].sum() / 1e8, 2)

    daily = (
        price.groupby("date")
        .agg(
            equal_return=("pct_1d", "mean"),
            median_return=("pct_1d", "median"),
            amount=("amount", "sum"),
            up_count=("pct_1d", lambda s: int((s > 0).sum())),
            down_count=("pct_1d", lambda s: int((s < 0).sum())),
            above_ma20_count=("above_ma20", "sum"),
            stock_count=("stock_code", "nunique"),
        )
        .tail(80)
        .reset_index()
    )
    daily["date"] = daily["date"].dt.strftime("%Y-%m-%d")
    daily["above_ma20_ratio"] = daily["above_ma20_count"] / daily["stock_count"].replace(0, pd.NA) * 100
    daily["amount_yi"] = daily["amount"] / 1e8

    market_index = (1 + daily["equal_return"].fillna(0) / 100).cumprod()
    daily["market_index"] = market_index
    daily["market_ma20"] = market_index.rolling(20, min_periods=10).mean()
    above_market_ma20 = bool(daily["market_index"].iloc[-1] > daily["market_ma20"].iloc[-1]) if len(daily) >= 20 else False
    ma20_up = bool(daily["market_ma20"].iloc[-1] > daily["market_ma20"].iloc[-5]) if len(daily) >= 25 else False
    median_5d_positive = bool((snap["pct_5d"].median() or 0) > 0)
    regime = "risk_on" if above_market_ma20 and ma20_up and median_5d_positive else "risk_off"

    temperature = round(min(max(adv_ratio * 45 + ma20_ratio * 35 + max((median_5d or 0), -5) * 4 + 20, 0), 100), 1)
    reason = (
        "等权指数站上 MA20、MA20 上行且近 5 日中位收益为正。"
        if regime == "risk_on"
        else "未同时满足等权指数站上 MA20、MA20 上行、近 5 日中位收益为正，按 risk_off 空仓观察。"
    )

    distribution_bins = [-20, -10, -5, -2, 0, 2, 5, 10, 20, 999]
    labels = ["<=-10%", "-10~-5%", "-5~-2%", "-2~0%", "0~2%", "2~5%", "5~10%", "10~20%", ">20%"]
    distribution = pd.cut(snap["pct_1d"], bins=distribution_bins, labels=labels).value_counts(sort=False)

    return {
        "latest_trade_date": latest_date,
        "regime": regime,
        "reason": reason,
        "temperature": temperature,
        "stock_count": int(len(snap)),
        "up_count": up,
        "down_count": down,
        "flat_count": flat,
        "advance_decline_ratio": safe_float(adv_ratio, 4),
        "above_ma20_count": above_ma20,
        "above_ma20_ratio": safe_float(ma20_ratio * 100, 2),
        "strong_20d_count": strong_20,
        "weak_20d_count": weak_20,
        "median_return_1d": median_1d,
        "median_return_5d": median_5d,
        "total_amount_yi": total_amount,
        "freshness": freshness.get("full_market_cache") or freshness,
        "distribution": [{"bucket": str(k), "count": int(v)} for k, v in distribution.items()],
        "series": records(
            daily,
            [
                "date",
                "equal_return",
                "median_return",
                "amount_yi",
                "up_count",
                "down_count",
                "above_ma20_ratio",
                "market_index",
                "market_ma20",
            ],
        ),
    }


THEME_RULES = [
    ("CPO/光模块", ["中际旭创", "新易盛", "天孚通信", "光迅科技", "剑桥科技", "太辰光", "源杰科技", "博创科技", "光库科技", "德科立", "联特科技", "铭普光磁", "华工科技", "仕佳光子", "光模块", "CPO"]),
    ("人形机器人", ["机器人", "埃斯顿", "拓普集团", "三花智控", "鸣志电器", "绿的谐波", "中大力德", "双环传动", "柯力传感", "步科股份", "禾川科技", "减速器", "伺服", "执行器"]),
    ("半导体设备", ["北方华创", "中微公司", "拓荆科技", "华海清科", "芯源微", "盛美上海", "长川科技", "精测电子", "万业企业", "至纯科技", "半导体设备", "刻蚀", "薄膜沉积", "清洗设备"]),
    ("半导体材料", ["沪硅产业", "安集科技", "鼎龙股份", "雅克科技", "江丰电子", "有研新材", "彤程新材", "光刻胶", "硅片", "靶材", "抛光液"]),
    ("算力/液冷", ["工业富联", "浪潮信息", "中科曙光", "紫光股份", "曙光数创", "英维克", "高澜股份", "液冷", "服务器", "算力"]),
    ("AI应用/传媒", ["昆仑万维", "蓝色光标", "万兴科技", "中文在线", "掌阅科技", "三六零", "AI应用", "多模态", "传媒"]),
    ("有色金属", ["紫金矿业", "洛阳钼业", "北方稀土", "中国铝业", "云铝股份", "江西铜业", "西部矿业", "稀土", "铜", "铝", "钼", "锂"]),
    ("锂电池", ["宁德时代", "亿纬锂能", "天齐锂业", "赣锋锂业", "天华新能", "恩捷股份", "璞泰来", "德方纳米", "容百科技", "锂电", "固态电池", "电池"]),
    ("光伏/逆变器", ["阳光电源", "锦浪科技", "固德威", "德业股份", "隆基绿能", "晶澳科技", "通威股份", "光伏", "逆变器", "硅料"]),
    ("军工/低空经济", ["中航", "航发", "洪都航空", "中无人机", "航天彩虹", "宗申动力", "万丰奥威", "低空经济", "无人机", "航空"]),
    ("证券/金融科技", ["东方财富", "同花顺", "指南针", "中信证券", "华泰证券", "证券", "金融科技"]),
    ("创新药/CXO", ["恒瑞医药", "百济神州", "药明康德", "康龙化成", "泰格医药", "创新药", "CXO", "医药"]),
    ("存储/半导体分销", ["香农芯创", "佰维存储", "江波龙", "德明利", "澜起科技", "兆易创新", "存储", "HBM", "DRAM", "NAND"]),
    ("消费电子/AI硬件", ["立讯精密", "歌尔股份", "蓝思科技", "领益智造", "水晶光电", "AI眼镜", "端侧AI", "消费电子"]),
    ("PCB/高速铜缆", ["胜宏科技", "沪电股份", "深南电路", "生益科技", "沃尔核材", "高速铜缆", "PCB", "覆铜板"]),
    ("卫星互联网/通信设备", ["中国卫通", "海格通信", "信维通信", "移远通信", "通信设备", "卫星互联网", "6G"]),
    ("工业母机/高端装备", ["华中数控", "科德数控", "创世纪", "海天精工", "工业母机", "机床", "高端装备"]),
    ("新消费/食品饮料", ["东鹏饮料", "贵州茅台", "五粮液", "海天味业", "食品饮料", "新消费", "白酒"]),
]


INDUSTRY_THEME_MAP = [
    ("C39", "电子/半导体"),
    ("C40", "仪器仪表"),
    ("C41", "轻工/其他制造"),
    ("C42", "再生资源"),
    ("C38", "电力设备/新能源"),
    ("C36", "汽车零部件"),
    ("C34", "通用设备"),
    ("C35", "专用设备"),
    ("C33", "金属制品"),
    ("C30", "建材/非金属材料"),
    ("C29", "橡胶塑料"),
    ("C28", "化纤"),
    ("C32", "有色金属"),
    ("C31", "黑色金属"),
    ("C26", "化工材料"),
    ("C25", "石油化工"),
    ("C24", "文娱轻工"),
    ("C22", "造纸包装"),
    ("C21", "家具家居"),
    ("C20", "木业家居"),
    ("C18", "服装家纺"),
    ("C17", "纺织制造"),
    ("C15", "饮料茶酒"),
    ("C19", "纺织服饰"),
    ("C14", "食品饮料"),
    ("C13", "农产品加工"),
    ("C23", "印刷包装"),
    ("C43", "设备维修/再制造"),
    ("B06", "煤炭"),
    ("B09", "有色矿采"),
    ("B10", "非金属矿"),
    ("A05", "农林牧渔服务"),
    ("J66", "银行/金融"),
    ("J67", "证券保险"),
    ("J68", "证券保险"),
    ("I65", "软件服务"),
    ("I64", "通信服务"),
    ("K70", "房地产"),
    ("M74", "专业技术服务"),
    ("M73", "研发服务"),
    ("O81", "汽车后市场"),
    ("N77", "环保治理"),
    ("N78", "公共设施"),
    ("G54", "物流运输"),
    ("G53", "铁路运输"),
    ("G55", "航空机场"),
    ("G58", "物流代理"),
    ("D44", "电力公用事业"),
    ("D45", "燃气"),
    ("D46", "水务"),
    ("E49", "建筑安装/工程服务"),
    ("E48", "土木工程"),
    ("E50", "建筑装饰"),
    ("F51", "批发贸易"),
    ("F52", "商业零售"),
    ("Q84", "医疗服务"),
    ("S91", "综合"),
    ("C27", "医药生物"),
]


def infer_security_theme(row: pd.Series) -> str:
    """把证监会行业粗分类映射到更接近证券软件的主题板块。"""
    text = " ".join(str(row.get(col, "") or "") for col in ["stock_code", "stock_name", "industry", "sector", "concept"])
    for theme, keywords in THEME_RULES:
        if any(keyword and keyword in text for keyword in keywords):
            return theme
    industry = str(row.get("industry") or "")
    for prefix, theme in INDUSTRY_THEME_MAP:
        if industry.startswith(prefix):
            return theme
    return industry.replace("待补充", "未分类") or "未分类"


def aggregate_sector(
    work: pd.DataFrame,
    key_col: str,
    professional: pd.DataFrame,
    akq: pd.DataFrame,
    watchlist: pd.DataFrame,
    stabilize_small_groups: bool = False,
) -> tuple[pd.DataFrame, dict[str, list[dict[str, Any]]]]:
    """按行业或证券主题聚合热力数据。"""
    grouped = work.groupby(key_col).agg(
        stock_count=("stock_code", "nunique"),
        avg_pct_1d=("pct_1d", "mean"),
        median_pct_1d=("pct_1d", "median"),
        avg_pct_20d=("pct_20d", "mean"),
        avg_pct_60d=("pct_60d", "mean"),
        amount=("amount", "sum"),
        up_count=("pct_1d", lambda s: int((s > 0).sum())),
        strong_count=("pct_20d", lambda s: int((s >= 20).sum())),
    ).reset_index().rename(columns={key_col: "industry"})
    grouped["amount_yi"] = grouped["amount"] / 1e8
    grouped["up_ratio"] = grouped["up_count"] / grouped["stock_count"].replace(0, pd.NA) * 100

    pro_key = pd.Series(dtype=int)
    if not professional.empty and key_col in professional.columns:
        pro_key = professional[professional.get("professional_level") == "A 级重点观察"].groupby(key_col).size()
    akq_key = pd.Series(dtype=int)
    if not akq.empty and key_col in akq.columns:
        akq_key = akq[akq.get("akquant_factor_level") == "AKQ-A"].groupby(key_col).size()
    wl = pd.Series(dtype=int)
    if not watchlist.empty and key_col in watchlist.columns:
        wl = watchlist.groupby(key_col).size()

    grouped["professional_a_count"] = grouped["industry"].map(pro_key).fillna(0).astype(int)
    grouped["akq_a_count"] = grouped["industry"].map(akq_key).fillna(0).astype(int)
    grouped["watchlist_count"] = grouped["industry"].map(wl).fillna(0).astype(int)
    grouped["sector_strength_score_raw"] = (
        grouped["avg_pct_20d"].fillna(0).clip(-20, 40) * 1.3
        + grouped["up_ratio"].fillna(0) * 0.35
        + grouped["professional_a_count"] * 2.4
        + grouped["akq_a_count"] * 0.45
        + grouped["watchlist_count"] * 4
    ).round(3)
    if stabilize_small_groups:
        sample_weight = 0.1 + 0.9 * (grouped["stock_count"].clip(upper=30) / 30)
        grouped["sector_strength_score"] = (grouped["sector_strength_score_raw"] * sample_weight).round(3)
    else:
        grouped["sector_strength_score"] = grouped["sector_strength_score_raw"]
    grouped = grouped.sort_values("sector_strength_score", ascending=False)

    latest_stocks = work.sort_values(["pct_20d", "amount"], ascending=[False, False])
    sector_stocks: dict[str, list[dict[str, Any]]] = {}
    for key, sub in latest_stocks.groupby(key_col):
        sector_stocks[str(key)] = records(
            sub,
            ["stock_code", "stock_name", "industry", "security_theme", "concept_tags", "sector", "close", "pct_1d", "pct_20d", "pct_60d", "amount"],
            10,
        )
    return grouped, sector_stocks


def build_sector(
    snap: pd.DataFrame,
    professional: pd.DataFrame,
    akq: pd.DataFrame,
    watchlist: pd.DataFrame,
    concept: pd.DataFrame | None = None,
) -> dict[str, Any]:
    if snap.empty:
        return {"items": [], "top_amount": []}
    work = add_security_theme(snap.copy(), concept)
    work["industry"] = work["industry"].fillna("未分类")
    professional = add_security_theme(professional, concept)
    akq = add_security_theme(akq, concept)
    watchlist = add_security_theme(watchlist, concept)

    grouped, sector_stocks = aggregate_sector(work, "security_theme", professional, akq, watchlist, stabilize_small_groups=True)
    industry_grouped, industry_stocks = aggregate_sector(work, "industry", professional, akq, watchlist)

    return {
        "items": records(
            grouped,
            [
                "industry",
                "stock_count",
                "avg_pct_1d",
                "median_pct_1d",
                "avg_pct_20d",
                "avg_pct_60d",
                "amount_yi",
                "up_ratio",
                "strong_count",
                "professional_a_count",
                "akq_a_count",
                "watchlist_count",
                "sector_strength_score",
            ],
            60,
        ),
        "industry_items": records(
            industry_grouped,
            [
                "industry",
                "stock_count",
                "avg_pct_1d",
                "median_pct_1d",
                "avg_pct_20d",
                "avg_pct_60d",
                "amount_yi",
                "up_ratio",
                "strong_count",
                "professional_a_count",
                "akq_a_count",
                "watchlist_count",
                "sector_strength_score",
            ],
            60,
        ),
        "top_amount": records(grouped.sort_values("amount_yi", ascending=False), ["industry", "amount_yi", "avg_pct_1d", "stock_count"], 20),
        "sector_stocks": sector_stocks,
        "industry_stocks": industry_stocks,
        "classification_note": (
            "证券主题板块优先使用 a-stock-data / 东财 slist 真实个股概念归属；"
            "未抓取到真实概念的股票回退到本地关键词和证监会行业映射。证监会行业仍可在页面切换查看。"
        ),
    }


def parse_news(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8", errors="ignore")
    items: list[dict[str, Any]] = []
    category = ""
    current: dict[str, Any] | None = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("## ") and not line.startswith("## 自动"):
            category = line.replace("#", "").strip()
        m = re.match(r"^\d+\.\s+\*\*(.+?)\*\*", line)
        if m:
            if current:
                items.append(current)
            current = {"category": category, "title": m.group(1), "source_time": "", "summary": "", "impact": "", "theme": "", "related": "", "reason": ""}
            continue
        if current and line.startswith("- "):
            key, _, value = line[2:].partition("：")
            mapping = {
                "来源与时间": "source_time",
                "一句话摘要": "summary",
                "影响方向": "impact",
                "关联题材": "theme",
                "可能相关观察池股票": "related",
                "为什么重要": "reason",
            }
            if key in mapping:
                current[mapping[key]] = value.strip()
    if current:
        items.append(current)
    return items[:12]


def latest_news_file() -> Path:
    candidates = [
        path
        for path in DATA.glob("daily_news_*.md")
        if re.match(r"daily_news_\d{4}-\d{2}-\d{2}\.md$", path.name)
    ]
    candidates = sorted(candidates, reverse=True)
    return candidates[0] if candidates else DATA / "daily_news_example.md"


def build_backtest() -> dict[str, Any]:
    timing = read_csv(OUTPUTS / "historical_professional_akq_timing_backtest.csv")
    curves: list[dict[str, Any]] = []
    metrics: list[dict[str, Any]] = []
    if not timing.empty and "record_type" in timing.columns:
        curve = timing[
            (timing["record_type"] == "curve")
            & (timing["return_mode"].fillna("") == "clean")
        ].copy()
        if not curve.empty:
            for (policy, strategy), sub in curve.groupby(["timing_policy_name", "strategy"]):
                sub = sub.sort_values("date")
                curves.append(
                    {
                        "name": f"{policy} / {strategy}",
                        "points": records(sub, ["date", "nav", "daily_return", "market_regime", "exposure"], 260),
                    }
                )
                nav = pd.to_numeric(sub["nav"], errors="coerce").dropna()
                if len(nav):
                    max_dd = (nav / nav.cummax() - 1).min()
                    metrics.append(
                        {
                            "strategy": str(strategy),
                            "timing_policy": str(policy),
                            "start_nav": safe_float(nav.iloc[0], 4),
                            "end_nav": safe_float(nav.iloc[-1], 4),
                            "cumulative_return": safe_float((nav.iloc[-1] / nav.iloc[0] - 1) * 100, 2) if nav.iloc[0] else None,
                            "max_drawdown": safe_float(max_dd * 100, 2),
                            "points": int(len(nav)),
                        }
                    )
    status = read_json(OUTPUTS / "historical_professional_akq_timing_status.json")
    return {"curves": curves[:8], "metrics": metrics[:16], "status": status}


def stock_kline(price: pd.DataFrame, codes: list[str], days: int = 120) -> dict[str, list[dict[str, Any]]]:
    if price.empty:
        return {}
    out: dict[str, list[dict[str, Any]]] = {}
    for code in codes:
        sub = price[price["stock_code"] == clean_code(code)].tail(days).copy()
        if sub.empty:
            continue
        sub["date"] = sub["date"].dt.strftime("%Y-%m-%d")
        out[clean_code(code)] = records(sub, ["date", "open", "close", "low", "high", "volume", "amount", "ma5", "ma10", "ma20", "ma60"])
    return out


def build_screener_data(
    snap: pd.DataFrame,
    professional: pd.DataFrame,
    akq: pd.DataFrame,
    final_watchlist: pd.DataFrame,
    watchlist: pd.DataFrame,
) -> list[dict[str, Any]]:
    if snap.empty:
        return []

    base_cols = [
        "stock_code",
        "stock_name",
        "industry",
        "sector",
        "concept",
        "primary_theme",
        "concept_tags",
        "industry_boards",
        "region_boards",
        "all_boards",
        "board_count",
        "fetched_at",
        "close",
        "pct_1d",
        "pct_5d",
        "pct_20d",
        "pct_60d",
        "amount",
        "volume",
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "above_ma20",
    ]
    base = snap.copy()
    for col in base_cols:
        if col not in base.columns:
            base[col] = None
    work = base[[*base_cols, "security_theme"]].copy()

    if not akq.empty:
        akq_cols = [
            "stock_code",
            "rps20",
            "rps60",
            "momentum_20d",
            "momentum_60d",
            "volatility_20d",
            "drawdown_20d",
            "ma_trend_status",
            "risk_penalty",
            "akquant_factor_score",
            "akquant_factor_level",
            "professional_cross_signal",
            "risk_flags",
        ]
        for col in akq_cols:
            if col not in akq.columns:
                akq[col] = None
        work = work.merge(
            akq[akq_cols].rename(columns={"risk_flags": "akq_risk_flags"}),
            on="stock_code",
            how="left",
        )

    if not professional.empty:
        pro_cols = [
            "stock_code",
            "professional_score",
            "professional_level",
            "signal_types",
            "sector_strength_score",
            "sector_rank",
            "sector_confirmation",
            "risk_flags",
            "trigger_conditions",
            "next_day_watch_point",
            "volume_ratio_20d",
            "macd_status",
            "rsi14",
        ]
        for col in pro_cols:
            if col not in professional.columns:
                professional[col] = None
        work = work.merge(
            professional[pro_cols].rename(columns={"risk_flags": "professional_risk_flags"}),
            on="stock_code",
            how="left",
        )

    if not final_watchlist.empty:
        fw_cols = ["stock_code", "watchlist_level", "candidate_score", "reason", "source_relation"]
        for col in fw_cols:
            if col not in final_watchlist.columns:
                final_watchlist[col] = None
        work = work.merge(final_watchlist[fw_cols], on="stock_code", how="left")

    if not watchlist.empty:
        wl_cols = [
            "stock_code",
            "position_rank",
            "unified_watchlist_score",
            "buy_point_status",
            "buy_point_quality_score",
            "risk_control_score",
            "sequoia_hit",
            "paper_status",
            "selection_reason",
        ]
        for col in wl_cols:
            if col not in watchlist.columns:
                watchlist[col] = None
        work = work.merge(watchlist[wl_cols], on="stock_code", how="left")

    numeric_cols = [
        "close",
        "pct_1d",
        "pct_5d",
        "pct_20d",
        "pct_60d",
        "amount",
        "volume",
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "rps20",
        "rps60",
        "momentum_20d",
        "momentum_60d",
        "volatility_20d",
        "drawdown_20d",
        "akquant_factor_score",
        "professional_score",
        "sector_strength_score",
        "candidate_score",
        "unified_watchlist_score",
        "buy_point_quality_score",
        "risk_control_score",
    ]
    for col in numeric_cols:
        if col in work.columns:
            work[col] = pd.to_numeric(work[col], errors="coerce")

    work["risk_flags"] = (
        work.get("professional_risk_flags", pd.Series(index=work.index, dtype=object))
        .fillna(work.get("akq_risk_flags", pd.Series(index=work.index, dtype=object)))
        .fillna("无")
    )
    work["distance_ma20_pct"] = (work["close"] / work["ma20"] - 1.0) * 100
    work["momentum_20d_raw"] = work["momentum_20d"]
    work["momentum_60d_raw"] = work["momentum_60d"]
    work["distance_ma20_pct_raw"] = work["distance_ma20_pct"]
    repair_rows: list[dict[str, Any]] = []
    for _, row in work.iterrows():
        actions: list[str] = []
        momentum_20d_clean, action = repair_metric(row.get("momentum_20d"), row.get("pct_20d"), 500, "momentum_20d")
        if action:
            actions.append(action)
        momentum_60d_clean, action = repair_metric(row.get("momentum_60d"), row.get("pct_60d"), 1000, "momentum_60d")
        if action:
            actions.append(action)
        distance_clean, action = repair_metric(row.get("distance_ma20_pct"), None, 200, "distance_ma20_pct")
        if action:
            actions.append(action)
        pct_20d_clean, action = repair_metric(row.get("pct_20d"), None, 500, "pct_20d")
        if action:
            actions.append(action)
        pct_60d_clean, action = repair_metric(row.get("pct_60d"), None, 1000, "pct_60d")
        if action:
            actions.append(action)
        blocked = any("blocked" in item for item in actions)
        repaired = any("->fallback" in item for item in actions)
        repair_rows.append(
            {
                "momentum_20d_clean": momentum_20d_clean,
                "momentum_60d_clean": momentum_60d_clean,
                "distance_ma20_pct_clean": distance_clean,
                "pct_20d_clean": pct_20d_clean,
                "pct_60d_clean": pct_60d_clean,
                "repair_status": "unrepaired" if blocked else ("repaired" if repaired else "clean"),
                "repair_actions": "；".join(actions),
                "repair_action_count": len(actions),
            }
        )
    work = pd.concat([work, pd.DataFrame(repair_rows, index=work.index)], axis=1)
    work["abnormal_raw_flag"] = (
        work["pct_20d"].abs().fillna(0).gt(500)
        | work["pct_60d"].abs().fillna(0).gt(1000)
        | work["momentum_20d_raw"].abs().fillna(0).gt(500)
        | work["momentum_60d_raw"].abs().fillna(0).gt(1000)
        | work["distance_ma20_pct"].abs().fillna(0).gt(200)
    )
    work["abnormal_data_flag"] = work["abnormal_raw_flag"] | work["repair_status"].eq("unrepaired")
    work["data_quality_level"] = work["repair_status"].map(
        {"clean": "clean", "repaired": "repaired_review", "unrepaired": "blocked_review"}
    ).fillna("clean")
    work.loc[work["repair_status"].eq("repaired"), "risk_flags"] = work.loc[work["repair_status"].eq("repaired"), "risk_flags"].apply(
        lambda value: "数据已修复待复核" if not value or str(value) in {"无", "nan"} else f"{value}、数据已修复待复核"
    )
    work.loc[work["repair_status"].eq("unrepaired"), "risk_flags"] = work.loc[work["repair_status"].eq("unrepaired"), "risk_flags"].apply(
        lambda value: "数据异常待复核" if not value or str(value) in {"无", "nan"} else f"{value}、数据异常待复核"
    )
    work["is_watchlist"] = work.get("unified_watchlist_score", pd.Series(index=work.index)).notna()
    work["is_final_watchlist"] = work.get("watchlist_level", pd.Series(index=work.index)).notna()
    work["is_professional_a"] = work.get("professional_level", pd.Series(index=work.index, dtype=object)).fillna("").astype(str).str.contains("A")
    work["is_akq_a"] = work.get("akquant_factor_level", pd.Series(index=work.index, dtype=object)).fillna("").astype(str).eq("AKQ-A")
    work["is_cross_signal"] = work.get("professional_cross_signal", pd.Series(index=work.index, dtype=object)).fillna("").astype(str).str.contains("共振")
    work["is_risk_clean"] = work["risk_flags"].fillna("").astype(str).isin(["", "无", "nan"])
    work["visual_screener_score"] = (
        work["unified_watchlist_score"].fillna(0) * 1.0
        + work["professional_score"].fillna(0) * 0.42
        + work["akquant_factor_score"].fillna(0) * 0.34
        + work["rps60"].fillna(0) * 0.12
        + work["candidate_score"].fillna(0) * 0.10
        - work.get("risk_penalty", pd.Series(index=work.index)).fillna(0) * 0.8
        - work["repair_status"].eq("repaired").astype(int) * 16
        - work["repair_status"].eq("unrepaired").astype(int) * 80
    )
    work["stock_code"] = work["stock_code"].map(clean_code)
    work = work.sort_values(["visual_screener_score", "amount"], ascending=[False, False])

    return records(
        work,
        [
            "stock_code",
            "stock_name",
            "industry",
            "security_theme",
            "sector",
            "concept",
            "close",
            "pct_1d",
            "pct_5d",
            "pct_20d",
            "pct_60d",
            "pct_20d_clean",
            "pct_60d_clean",
            "amount",
            "volume",
            "ma5",
            "ma10",
            "ma20",
            "ma60",
            "above_ma20",
            "distance_ma20_pct",
            "distance_ma20_pct_clean",
            "distance_ma20_pct_raw",
            "rps20",
            "rps60",
            "momentum_20d",
            "momentum_60d",
            "momentum_20d_clean",
            "momentum_60d_clean",
            "momentum_20d_raw",
            "momentum_60d_raw",
            "volatility_20d",
            "drawdown_20d",
            "ma_trend_status",
            "macd_status",
            "rsi14",
            "volume_ratio_20d",
            "akquant_factor_score",
            "akquant_factor_level",
            "professional_score",
            "professional_level",
            "professional_cross_signal",
            "signal_types",
            "sector_strength_score",
            "sector_rank",
            "sector_confirmation",
            "watchlist_level",
            "candidate_score",
            "position_rank",
            "unified_watchlist_score",
            "buy_point_status",
            "buy_point_quality_score",
            "risk_control_score",
            "sequoia_hit",
            "paper_status",
            "risk_flags",
            "abnormal_data_flag",
            "abnormal_raw_flag",
            "data_quality_level",
            "repair_status",
            "repair_actions",
            "repair_action_count",
            "trigger_conditions",
            "next_day_watch_point",
            "reason",
            "selection_reason",
            "source_relation",
            "is_watchlist",
            "is_final_watchlist",
            "is_professional_a",
            "is_akq_a",
            "is_cross_signal",
            "is_risk_clean",
            "visual_screener_score",
        ],
    )


def write_kline_files(price: pd.DataFrame, screener_rows: list[dict[str, Any]], days: int = 180) -> int:
    if price.empty:
        return 0
    KLINE_DIR.mkdir(parents=True, exist_ok=True)
    meta_by_code = {row["stock_code"]: row for row in screener_rows if row.get("stock_code")}
    count = 0
    for code, sub in price.groupby("stock_code"):
        code = clean_code(code)
        if not code:
            continue
        recent = sub.tail(days).copy()
        if recent.empty:
            continue
        recent["date"] = recent["date"].dt.strftime("%Y-%m-%d")
        payload = {
            "meta": meta_by_code.get(code, {"stock_code": code}),
            "items": records(
                recent,
                [
                    "date",
                    "open",
                    "close",
                    "low",
                    "high",
                    "volume",
                    "amount",
                    "pct_1d",
                    "ma5",
                    "ma10",
                    "ma20",
                    "ma60",
                ],
            ),
        }
        (KLINE_DIR / f"{code}.json").write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
            encoding="utf-8",
        )
        count += 1
    return count


def build_data_quality(screener_rows: list[dict[str, Any]], kline_file_count: int) -> dict[str, Any]:
    rows = pd.DataFrame(screener_rows)
    if rows.empty:
        return {"score": 0, "checks": [], "issues": []}

    total = len(rows)
    abnormal = rows[rows.get("abnormal_data_flag", False).fillna(False)] if "abnormal_data_flag" in rows else pd.DataFrame()
    repaired = rows[rows.get("repair_status", "").fillna("").eq("repaired")] if "repair_status" in rows else pd.DataFrame()
    unrepaired = rows[rows.get("repair_status", "").fillna("").eq("unrepaired")] if "repair_status" in rows else pd.DataFrame()
    st_rows = rows[rows["risk_flags"].fillna("").str.contains("ST", case=False, regex=False)] if "risk_flags" in rows else pd.DataFrame()
    risk_rows = rows[(rows["risk_flags"].fillna("") != "") & (rows["risk_flags"].fillna("") != "无")] if "risk_flags" in rows else pd.DataFrame()
    missing_name = rows[rows["stock_name"].fillna("").eq("")] if "stock_name" in rows else pd.DataFrame()
    missing_industry = rows[rows["industry"].fillna("").eq("") | rows["industry"].fillna("").eq("未分类")] if "industry" in rows else pd.DataFrame()
    raw_kline_coverage = kline_file_count / max(total, 1) * 100
    kline_coverage = min(raw_kline_coverage, 100)

    checks = [
        {"name": "K线文件覆盖率", "status": "pass" if raw_kline_coverage >= 99 else "warn", "value": round(kline_coverage, 2), "detail": f"{kline_file_count} 个文件 / {total} 只当前股票"},
        {"name": "异常行情行数", "status": "pass" if len(abnormal) == 0 else "warn", "value": int(len(abnormal)), "detail": "极端涨幅/动量/均线距离已进入修复审计"},
        {"name": "自动修复行数", "status": "pass" if len(repaired) >= len(abnormal) else "warn", "value": int(len(repaired)), "detail": "优先用行情原生涨跌幅回填异常因子动量"},
        {"name": "未修复阻断行数", "status": "pass" if len(unrepaired) == 0 else "warn", "value": int(len(unrepaired)), "detail": "进入 blocked_review，不参与重点解释"},
        {"name": "风险标记行数", "status": "pass" if len(risk_rows) <= total * 0.08 else "warn", "value": int(len(risk_rows)), "detail": "包含 ST、异常数据或其他风险标记"},
        {"name": "ST股票行数", "status": "pass" if len(st_rows) == 0 else "warn", "value": int(len(st_rows)), "detail": "默认不应进入重点观察"},
        {"name": "缺失名称", "status": "pass" if len(missing_name) == 0 else "warn", "value": int(len(missing_name)), "detail": "检查 stock_basic_cache"},
        {"name": "缺失行业", "status": "pass" if len(missing_industry) == 0 else "warn", "value": int(len(missing_industry)), "detail": "会影响行业热力和主题解释"},
    ]
    warn_count = sum(1 for item in checks if item["status"] != "pass")
    score = max(0, 100 - warn_count * 10 - min(len(unrepaired), 200) * 0.4 - min(len(abnormal), 200) * 0.03)

    issue_cols = [
        "stock_code",
        "stock_name",
        "industry",
        "close",
        "pct_1d",
        "pct_20d",
        "pct_20d_clean",
        "momentum_20d_raw",
        "momentum_20d_clean",
        "distance_ma20_pct",
        "distance_ma20_pct_clean",
        "risk_flags",
        "abnormal_data_flag",
        "repair_status",
        "repair_actions",
    ]
    issue_source = pd.concat([abnormal, repaired, unrepaired, st_rows, missing_name, missing_industry], ignore_index=True).drop_duplicates(subset=["stock_code"])
    issues = records(issue_source, [col for col in issue_cols if col in issue_source.columns], 120)
    return {
        "score": round(float(score), 1),
        "checks": checks,
        "issues": issues,
        "summary": {
            "total_rows": total,
            "abnormal_rows": int(len(abnormal)),
            "repaired_rows": int(len(repaired)),
            "unrepaired_rows": int(len(unrepaired)),
            "risk_rows": int(len(risk_rows)),
            "st_rows": int(len(st_rows)),
            "kline_file_count": int(kline_file_count),
        },
    }



def build_robot_status(market: dict[str, Any]) -> dict[str, Any]:
    """Build robot & sync status from pipeline status files."""
    pipeline = read_json(OUTPUTS / "stable_daily_pipeline_status.json")
    telegram = {}
    status_files = sorted(OUTPUTS.glob("telegram_stable_daily_status_*.json"))
    if status_files:
        telegram = read_json(status_files[-1])
    baostock = read_json(OUTPUTS / "stable_baostock_latest_probe.json")
    freshness = market.get("freshness", {})

    sync_history: list[dict[str, Any]] = []
    for path in sorted(OUTPUTS.glob("telegram_stable_daily_status_*.json")):
        data = read_json(path)
        if data:
            sync_history.append({
                "date": data.get("report_date", ""),
                "target_date": data.get("target_date", ""),
                "success": data.get("success", False),
                "message_sent": data.get("message_sent", False),
                "document_sent": data.get("document_sent", False),
                "report_docx": str(data.get("docx", "")),
                "generated_at": data.get("message_response", {}).get("result", {}).get("date", ""),
            })
    sync_results = sync_history[-7:] if sync_history else []

    baostock_ok = False
    baostock_error = baostock.get("error", "")
    if baostock.get("results"):
        ok_results = [r for r in baostock["results"] if isinstance(r, dict) and r.get("ok")]
        baostock_ok = len(ok_results) > 0

    return {
        "robot_online": pipeline.get("status") == "success" or telegram.get("success", False),
        "pipeline_status": pipeline.get("status", "unknown"),
        "pipeline_reason": pipeline.get("reason", ""),
        "pipeline_generated_at": pipeline.get("generated_at", ""),
        "pipeline_target_date": pipeline.get("target_date", ""),
        "telegram_success": telegram.get("success", False),
        "telegram_date": telegram.get("report_date", ""),
        "telegram_target_date": telegram.get("target_date", ""),
        "baostock_available": baostock_ok,
        "baostock_probe_date": baostock.get("generated_at", ""),
        "baostock_error": baostock_error,
        "data_fresh": freshness.get("is_fresh", False),
        "data_coverage_ratio": freshness.get("coverage_ratio", 0),
        "data_stale_days": freshness.get("stale_days", 0),
        "data_latest_trade_date": market.get("latest_trade_date", ""),
        "data_stock_count": freshness.get("latest_trade_date_stock_count", 0),
        "data_max_stock_coverage": freshness.get("max_daily_stock_coverage", 0),
        "data_median_trade_days": freshness.get("median_trade_days", 0),
        "data_recent_coverage": freshness.get("recent_10_date_coverage", []),
        "sync_results": sync_results,
        "project_boundary": pipeline.get("project_boundary", {}),
        "log_file": pipeline.get("log_file", ""),
    }


def build_index_kline(price: pd.DataFrame) -> dict[str, Any]:
    """Compute market index OHLC-style data from individual stock data."""
    if price.empty:
        return {"items": []}

    daily = (
        price.groupby("date")
        .agg(
            close_price=("close", "mean"),
            high_return=("pct_1d", lambda s: float(s.quantile(0.95)) if len(s) > 0 else 0),
            low_return=("pct_1d", lambda s: float(s.quantile(0.05)) if len(s) > 0 else 0),
            avg_return=("pct_1d", "mean"),
            volume=("volume", "sum"),
            amount=("amount", "sum"),
            stock_count=("stock_code", "nunique"),
            up_count=("pct_1d", lambda s: int((s > 0).sum())),
            down_count=("pct_1d", lambda s: int((s < 0).sum())),
        )
        .reset_index()
        .sort_values("date")
    )

    # Build index level from cumulative returns
    daily["index_level"] = (1 + daily["avg_return"].fillna(0) / 100).cumprod()
    first_close = daily["close_price"].iloc[0] if len(daily) > 0 else 1000
    daily["index_open"] = daily["index_level"].shift(1).fillna(first_close)
    daily["index_high"] = daily["index_level"] * (1 + daily["high_return"].fillna(0) / 100)
    daily["index_low"] = daily["index_level"] * (1 + daily["low_return"].fillna(0) / 100)
    daily["index_close"] = daily["index_level"]

    # MA lines
    daily["ma5"] = daily["index_level"].rolling(5, min_periods=3).mean()
    daily["ma10"] = daily["index_level"].rolling(10, min_periods=5).mean()
    daily["ma20"] = daily["index_level"].rolling(20, min_periods=10).mean()
    daily["ma60"] = daily["index_level"].rolling(60, min_periods=20).mean()

    daily["date"] = daily["date"].dt.strftime("%Y-%m-%d")

    return {
        "items": records(
            daily.tail(200),
            ["date", "index_open", "index_high", "index_low", "index_close",
             "volume", "amount", "stock_count", "up_count", "down_count",
             "avg_return", "ma5", "ma10", "ma20", "ma60"],
        ),
    }


def build_strategies() -> dict[str, Any]:
    """Load strategy explanations from config."""
    try:
        explanations = load_strategy_explanations()
    except Exception:
        explanations = {}

    items: list[dict[str, Any]] = []
    for key, data in explanations.items():
        items.append({
            "key": key,
            "strategy_name": data.get("strategy_name", key),
            "chinese_name": data.get("chinese_name", ""),
            "meaning": data.get("meaning", ""),
            "measured_indicators": data.get("measured_indicators", []),
            "signal_interpretation": data.get("signal_interpretation", ""),
            "suitable_market_environment": data.get("suitable_market_environment", ""),
            "false_signal_risk": data.get("false_signal_risk", ""),
            "risk_note": data.get("risk_note", ""),
        })

    return {"items": items, "count": len(items)}


def build_alerts(screener_rows: list[dict[str, Any]], watchlist_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Build alert timeline from watch pool changes and data anomalies."""
    alerts: list[dict[str, Any]] = []

    for row in (screener_rows or []):
        status = row.get("repair_status", "")
        if status == "unrepaired":
            alerts.append({
                "type": "data_anomaly",
                "severity": "warning",
                "date": "",
                "target": f"{row.get('stock_name', '')}({row.get('stock_code', '')})",
                "reason": f"数据异常阻断：{row.get('repair_actions', '因子值超出阈值')}",
                "source": "data_quality",
            })
        elif status == "repaired":
            alerts.append({
                "type": "data_repair",
                "severity": "info",
                "date": "",
                "target": f"{row.get('stock_name', '')}({row.get('stock_code', '')})",
                "reason": f"数据自动修复：{row.get('repair_actions', '')}",
                "source": "data_quality",
            })

    alerts.sort(key=lambda x: x.get("date", ""), reverse=True)
    return {
        "items": alerts[:100],
        "total_count": len(alerts),
        "data_anomalies": len([a for a in alerts if a["type"] == "data_anomaly"]),
        "data_repairs": len([a for a in alerts if a["type"] == "data_repair"]),
    }


def build_source_health() -> dict[str, Any]:
    """Build data source health summary."""
    baostock = read_json(OUTPUTS / "stable_baostock_latest_probe.json")
    pipeline = read_json(OUTPUTS / "stable_daily_pipeline_status.json")
    security_master = read_json(OUTPUTS / "security_master_status.json")

    sources = [
        {
            "name": "baostock",
            "label": "Baostock 行情源",
            "available": bool(baostock.get("results")),
            "last_check": baostock.get("generated_at", ""),
            "error": baostock.get("error", ""),
            "latest_trade_date": baostock.get("latest_available_trade_date", ""),
        },
        {
            "name": "akshare",
            "label": "AKShare 因子源",
            "available": True,
            "last_check": "",
            "error": "",
            "latest_trade_date": "",
        },
        {
            "name": "eastmoney",
            "label": "东方财富概念归属",
            "available": True,
            "last_check": "",
            "error": "",
            "latest_trade_date": "",
        },
        {
            "name": "daily_pipeline",
            "label": "每日管线",
            "available": pipeline.get("status") == "success",
            "last_check": pipeline.get("generated_at", ""),
            "error": pipeline.get("reason", ""),
            "latest_trade_date": pipeline.get("target_date", ""),
        },
        {
            "name": "security_master",
            "label": "证券主表",
            "available": bool(security_master.get("ok", False)),
            "last_check": security_master.get("generated_at", ""),
            "error": security_master.get("error", ""),
            "latest_trade_date": "",
        },
    ]

    healthy = sum(1 for s in sources if s["available"])
    failed = sum(1 for s in sources if not s["available"] and s.get("error"))

    return {
        "sources": sources,
        "healthy_count": healthy,
        "failed_count": failed,
        "total_count": len(sources),
    }


def build_audit(data_quality: dict[str, Any]) -> dict[str, Any]:
    """Build audit summary with failed tasks and review items."""
    pipeline = read_json(OUTPUTS / "stable_daily_pipeline_status.json")

    failed_tasks: list[dict[str, Any]] = []
    if pipeline.get("status") == "failed":
        failed_tasks.append({
            "task": "daily_research_loop",
            "status": "failed",
            "reason": pipeline.get("reason", ""),
            "time": pipeline.get("generated_at", ""),
            "target_date": pipeline.get("target_date", ""),
        })

    rebuild_status = read_json(OUTPUTS / "rebuild_target_date_status.json")
    if rebuild_status and rebuild_status.get("status") == "failed":
        failed_tasks.append({
            "task": "rebuild_target_date",
            "status": "failed",
            "reason": f"Total rows: {rebuild_status.get('total_rows', 0)}, Processed: {rebuild_status.get('processed_rows', 0)}",
            "time": rebuild_status.get("generated_at", ""),
            "target_date": rebuild_status.get("target_date", ""),
        })

    quality_summary = data_quality.get("summary", {})
    data_quality_issues = data_quality.get("issues", [])

    return {
        "failed_tasks": failed_tasks[:10],
        "data_quality_score": data_quality.get("score", 0),
        "abnormal_rows": quality_summary.get("abnormal_rows", 0),
        "repaired_rows": quality_summary.get("repaired_rows", 0),
        "unrepaired_rows": quality_summary.get("unrepaired_rows", 0),
        "risk_rows": quality_summary.get("risk_rows", 0),
        "kline_file_count": quality_summary.get("kline_file_count", 0),
        "issues_to_review": [{
            "stock_code": r.get("stock_code", ""),
            "stock_name": r.get("stock_name", ""),
            "industry": r.get("industry", ""),
            "issue": f"修复状态 {r.get('repair_status', '')}：{r.get('repair_actions', '')}",
            "risk_flags": r.get("risk_flags", ""),
        } for r in data_quality_issues[:30] if r.get("repair_status") in ("repaired", "unrepaired")],
    }


def build_payload() -> tuple[dict[str, Any], list[dict[str, Any]], int]:
    price = add_price_features(load_price_frame())
    snap = latest_snapshot(price)
    concept = load_concept_membership()
    snap = add_security_theme(snap, concept)
    professional = read_csv(OUTPUTS / "professional_signals.csv")
    akq = read_csv(OUTPUTS / "akquant_factor_scores.csv")
    watchlist = read_csv(OUTPUTS / "unified_watchlist.csv")
    final_watchlist = read_csv(OUTPUTS / "final_watchlist.csv")
    paper = read_csv(OUTPUTS / "paper_trading_signals.csv")
    chan = read_csv(OUTPUTS / "chan_structure_scores.csv")
    chan_backtest = read_csv(OUTPUTS / "chan_signal_backtest.csv")

    for frame in [professional, akq, watchlist, final_watchlist, paper, chan, chan_backtest]:
        if not frame.empty and "stock_code" in frame.columns:
            frame["stock_code"] = frame["stock_code"].map(clean_code)
    professional = add_security_theme(professional, concept)
    akq = add_security_theme(akq, concept)
    watchlist = add_security_theme(watchlist, concept)
    final_watchlist = add_security_theme(final_watchlist, concept)
    paper = add_security_theme(paper, concept)
    chan = add_security_theme(chan, concept)
    chan_backtest = add_security_theme(chan_backtest, concept)

    market = build_market(price, snap)
    sector = build_sector(snap, professional, akq, watchlist, concept)
    news_file = latest_news_file()
    news = parse_news(news_file)
    backtest = build_backtest()
    screener_rows = build_screener_data(snap, professional, akq, final_watchlist, watchlist)
    kline_file_count = write_kline_files(price, screener_rows, 180)
    data_quality = build_data_quality(screener_rows, kline_file_count)

    factor_stats = {
        "akq_level_counts": akq["akquant_factor_level"].value_counts().to_dict() if "akquant_factor_level" in akq.columns else {},
        "professional_level_counts": professional["professional_level"].value_counts().to_dict() if "professional_level" in professional.columns else {},
        "akq_top": records(akq.sort_values("akquant_factor_score", ascending=False), ["stock_code", "stock_name", "industry", "security_theme", "concept_tags", "sector", "close", "rps20", "rps60", "momentum_20d", "momentum_60d", "akquant_factor_score", "akquant_factor_level", "professional_level", "professional_cross_signal", "risk_flags"], 80),
        "professional_top": records(professional.sort_values("professional_score", ascending=False), ["stock_code", "stock_name", "industry", "security_theme", "concept_tags", "sector", "close", "rps20", "rps60", "pct_20d", "pct_60d", "signal_types", "professional_score", "professional_level", "risk_flags", "next_day_watch_point"], 80),
    }

    watchlist_records = records(
        watchlist.sort_values("position_rank") if "position_rank" in watchlist.columns else watchlist,
        [
            "signal_date",
            "position_rank",
            "stock_code",
            "stock_name",
            "industry",
            "security_theme",
            "concept_tags",
            "all_boards",
            "board_count",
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
            "simulated_weight",
            "paper_status",
            "selection_reason",
        ],
        30,
    )

    quote_table = records(
        snap.sort_values("amount", ascending=False),
        ["stock_code", "stock_name", "industry", "security_theme", "concept_tags", "all_boards", "board_count", "sector", "close", "pct_1d", "pct_5d", "pct_20d", "pct_60d", "amount", "volume", "ma5", "ma10", "ma20", "ma60"],
        600,
    )
    watch_codes = [item.get("stock_code", "") for item in watchlist_records[:12]]
    top_amount_codes = [item.get("stock_code", "") for item in quote_table[:20]]

    paper_summary = {
        "records": records(paper, ["signal_date", "stock_code", "stock_name", "market_regime", "position_rank", "paper_status", "simulated_weight", "return_1d", "return_3d", "return_5d", "return_10d", "selection_reason"], 80),
        "latest_count": int(len(paper)) if not paper.empty else 0,
    }

    chan_cols = [
        "stock_code",
        "stock_name",
        "industry",
        "sector",
        "concept",
        "strategies",
        "raw_strategies",
        "sequoia_reason",
        "risk_note",
        "data_date",
        "price_data_source",
        "price_data_file",
        "chan_standard_level",
        "inclusion_bar_count",
        "fractal_count",
        "top_fractal_count",
        "bottom_fractal_count",
        "stroke_count",
        "segment_count",
        "center_count",
        "active_center_start",
        "active_center_end",
        "active_center_stroke_count",
        "center_recursive_depth",
        "center_source",
        "recent_top_date",
        "recent_top_price",
        "recent_bottom_date",
        "recent_bottom_price",
        "last_stroke_direction",
        "is_range_bound",
        "range_20d_pct",
        "center_upper",
        "center_lower",
        "breakout_center_upper",
        "price_breakout_pivot_upper",
        "volume_confirmed_breakout",
        "breakout_interpretation",
        "pullback_holding",
        "approx_second_buy",
        "approx_third_buy",
        "standard_second_buy",
        "standard_third_buy",
        "divergence_risk",
        "chan_divergence_type",
        "chan_divergence_explanation",
        "why_second_buy",
        "why_not_third_buy",
        "period_daily_signal",
        "period_60m_signal",
        "period_30m_signal",
        "multi_period_ready",
        "multi_period_score_15",
        "multi_period_alignment",
        "multi_period_summary",
        "chan_structure_summary",
        "chan_structure_score_20",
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
        "total_score_100",
        "pool_level",
    ]
    chan_records = records(chan.sort_values("total_score_100", ascending=False) if "total_score_100" in chan.columns else chan, chan_cols, 200)
    chan_backtest_records = records(
        chan_backtest.sort_values(["signal_type", "win_rate"], ascending=[True, False]) if {"signal_type", "win_rate"} <= set(chan_backtest.columns) else chan_backtest,
        ["stock_code", "stock_name", "industry", "signal_type", "sample_count", "win_rate", "avg_return_10d", "max_drawdown_20d", "metric_note"],
        200,
    )
    if not chan_backtest.empty and {"signal_type", "sample_count", "win_rate", "avg_return_10d", "max_drawdown_20d"} <= set(chan_backtest.columns):
        work_bt = chan_backtest.copy()
        for col in ["sample_count", "win_rate", "avg_return_10d", "max_drawdown_20d"]:
            work_bt[col] = pd.to_numeric(work_bt[col], errors="coerce").fillna(0)
        bt_summary = []
        for signal_type, group in work_bt.groupby("signal_type"):
            sample_count = int(group["sample_count"].sum())
            weighted_win = safe_float((group["win_rate"] * group["sample_count"]).sum() / sample_count, 2) if sample_count else 0
            weighted_return = safe_float((group["avg_return_10d"] * group["sample_count"]).sum() / sample_count, 3) if sample_count else 0
            bt_summary.append(
                {
                    "signal_type": signal_type,
                    "sample_count": sample_count,
                    "win_rate": weighted_win,
                    "avg_return_10d": weighted_return,
                    "max_drawdown_20d": safe_float(group["max_drawdown_20d"].min(), 3),
                }
            )
    else:
        bt_summary = []
    chan_summary = {
        "candidate_count": int(len(chan)) if not chan.empty else 0,
        "second_buy_count": int((chan.get("approx_second_buy", pd.Series(dtype=object)).fillna("") == "是").sum()) if not chan.empty else 0,
        "third_buy_count": int((chan.get("approx_third_buy", pd.Series(dtype=object)).fillna("") == "是").sum()) if not chan.empty else 0,
        "breakout_count": int((chan.get("breakout_center_upper", pd.Series(dtype=object)).fillna("") == "是").sum()) if not chan.empty else 0,
        "divergence_risk_count": int((chan.get("divergence_risk", pd.Series(dtype=object)).fillna("") == "是").sum()) if not chan.empty else 0,
        "avg_score": safe_float(pd.to_numeric(chan.get("total_score_100", pd.Series(dtype=float)), errors="coerce").mean(), 2) if not chan.empty else None,
        "standard_count": int((chan.get("chan_standard_level", pd.Series(dtype=object)).fillna("") == "standard").sum()) if not chan.empty else 0,
        "multi_period_ready_count": int((chan.get("multi_period_ready", pd.Series(dtype=object)).fillna("") == "是").sum()) if not chan.empty else 0,
        "backtest": bt_summary,
        "source": "outputs/chan_structure_scores.csv",
        "backtest_source": "outputs/chan_signal_backtest.csv",
    }

    agent_context = {
        "rules": [
            "只解释本地数据，不输出买入/卖出指令。",
            "risk_off 时默认空仓观察或降级观察。",
            "所有结论必须引用市场、行业、因子、观察池、新闻、回测或缠论证据。",
        ],
        "quick_questions": [
            "今天市场为什么是 risk_off？",
            "为什么观察池第一名值得观察？",
            "哪些行业出现 professional 和 AKQ 共振？",
            "当前 Top10 最大风险在哪里？",
            "这条新闻会影响哪些观察池股票？",
            "缠论结构里有哪些疑似 2买/3买？",
        ],
        "evidence_matrix_dimensions": ["市场环境", "行业强度", "个股趋势", "AKQ因子", "professional信号", "新闻催化", "风险控制", "回测证据", "缠论结构"],
    }

    payload = {
        "meta": {
            "index_latest_close": 0,  # populated later in build_payload
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "project_root": str(ROOT),
            "disclaimer": "本工作台仅用于市场研究、可视化和模拟跟踪，不构成投资建议，不做自动交易，不做实盘下单。",
            "source_files": {
                "price": "outputs/full_market_recent_price_cache.csv",
                "stock_basic": "data/stock_basic_cache.csv",
                "professional": "outputs/professional_signals.csv",
                "akquant": "outputs/akquant_factor_scores.csv",
                "watchlist": "outputs/unified_watchlist.csv",
                "concept_membership": str(CONCEPT_MEMBERSHIP_CSV.relative_to(ROOT)) if CONCEPT_MEMBERSHIP_CSV.exists() else "",
                "news": str(news_file.relative_to(ROOT)) if news_file.exists() else "",
            },
        },
        "market": market,
        "sector": sector,
        "watchlist": watchlist_records,
        "final_watchlist": records(final_watchlist, ["stock_code", "stock_name", "industry", "security_theme", "concept_tags", "all_boards", "board_count", "sector", "watchlist_level", "candidate_score", "close", "amount", "pct_20d", "pct_60d", "rps20", "rps60", "risk_flags", "reason", "next_day_watch_point"], 300),
        "factor": factor_stats,
        "quote": {"items": quote_table, "kline": stock_kline(price, list(dict.fromkeys(watch_codes + top_amount_codes)), 140)},
        "news": {"file": str(news_file.relative_to(ROOT)) if news_file.exists() else "", "items": news},
        "paper_trading": paper_summary,
        "backtest": backtest,
        "chanlun": {"summary": chan_summary, "items": chan_records, "backtest": chan_backtest_records},
        "agent_context": agent_context,
        "data_quality": data_quality,
    }
    # New read-only dashboard sections
    robot_status = build_robot_status(market)
    index_kline = build_index_kline(price)
    strategies = build_strategies()

    # Add backtest performance context to strategies
    strategies["backtest_metrics"] = backtest.get("metrics", [])
    strategies["portfolio_backtest"] = {"local_portfolio": {}}

    # Add local portfolio backtest
    local_prices = read_csv(OUTPUTS / "local_signal_portfolio_backtest.csv")
    if not local_prices.empty:
        for col in ["daily_return", "cumulative_return"]:
            local_prices[col] = pd.to_numeric(local_prices[col], errors="coerce")
        local_prices = local_prices.dropna(subset=["cumulative_return"])
        local_nav = local_prices["cumulative_return"].values
        cummax = -1.0
        max_dd = 0
        for v in local_nav:
            cummax = max(cummax, v) if cummax >= 0 else v
            if cummax > 0:
                dd = v / cummax - 1
                if dd < max_dd: max_dd = dd

        strategies["portfolio_backtest"]["local_portfolio"] = {
            "total_days": len(local_prices),
            "avg_daily_return": safe_float(float(local_prices["daily_return"].mean()) * 100, 4),
            "total_return": safe_float(float(local_prices["cumulative_return"].iloc[-1]) * 100, 2) if len(local_prices) > 0 else None,
            "max_drawdown": safe_float(max_dd * 100, 2),
            "latest_date": str(local_prices["date"].iloc[-1]) if len(local_prices) > 0 else "",
            "latest_nav": safe_float(float(local_prices["cumulative_return"].iloc[-1]), 4) if len(local_prices) > 0 else None,
            "latest_holdings": str(local_prices["holdings"].iloc[-1]) if len(local_prices) > 0 else "",
        }

    alerts = build_alerts(screener_rows, watchlist_records)
    source_health = build_source_health()
    audit = build_audit(data_quality)

    payload["robot_status"] = robot_status
    payload["index_kline"] = index_kline
    payload["strategies"] = strategies
    payload["alerts"] = alerts
    payload["source_health"] = source_health
    payload["audit"] = audit

    payload["screener_summary"] = {
        "row_count": len(screener_rows),
        "kline_file_count": kline_file_count,
        "source": "outputs/visual_screener_data.json",
    }
    return payload, screener_rows, kline_file_count


def main() -> int:
    WEB_ASSETS.mkdir(parents=True, exist_ok=True)
    payload, screener_rows, kline_file_count = build_payload()
    json_path = OUTPUTS / "visual_dashboard_data.json"
    js_path = WEB_ASSETS / "visual_dashboard_data.js"
    screener_json_path = OUTPUTS / "visual_screener_data.json"
    screener_js_path = WEB_ASSETS / "visual_screener_data.js"
    report_path = OUTPUTS / "visual_dashboard_data_report.md"

    json_text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
    json_path.write_text(json_text, encoding="utf-8")
    js_path.write_text("window.__A_SHARE_DASHBOARD_DATA__ = " + json_text + ";\n", encoding="utf-8")
    screener_payload = {
        "meta": {
            "generated_at": payload["meta"]["generated_at"],
            "latest_trade_date": payload["market"].get("latest_trade_date", ""),
            "disclaimer": payload["meta"]["disclaimer"],
            "row_count": len(screener_rows),
            "kline_file_count": kline_file_count,
        },
        "items": screener_rows,
    }
    screener_text = json.dumps(screener_payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    screener_json_path.write_text(json.dumps(screener_payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    screener_js_path.write_text("window.__A_SHARE_SCREENER_DATA__ = " + screener_text + ";\n", encoding="utf-8")
    report_path.write_text(
        "\n".join(
            [
                "# 可视化工作台数据构建报告",
                "",
                f"- 生成时间：{payload['meta']['generated_at']}",
                f"- 最新交易日：{payload['market'].get('latest_trade_date', '')}",
                f"- market regime：{payload['market'].get('regime', '')}",
                f"- 行情股票数：{payload['market'].get('stock_count', 0)}",
                f"- 行业数量：{len(payload['sector'].get('items', []))}",
                f"- 观察池数量：{len(payload.get('watchlist', []))}",
                f"- 新闻条数：{len(payload['news'].get('items', []))}",
                f"- 全市场筛选股票数：{len(screener_rows)}",
                f"- 个股 K 线文件数：{kline_file_count}",
                f"- 数据质量分：{payload['data_quality'].get('score', 0)}",
                f"- 异常数据行数：{payload['data_quality'].get('summary', {}).get('abnormal_rows', 0)}",
                f"- 自动修复行数：{payload['data_quality'].get('summary', {}).get('repaired_rows', 0)}",
                f"- 未修复阻断行数：{payload['data_quality'].get('summary', {}).get('unrepaired_rows', 0)}",
                "",
                "## 数据质量检查",
                "",
                *[
                    f"- {item.get('name')}：{item.get('status')} / {item.get('value')}（{item.get('detail')}）"
                    for item in payload["data_quality"].get("checks", [])
                ],
                "",
                "边界：只读本地研究数据；不修改 Sequoia-X；不写数据库；不做自动交易；不做实盘下单。",
            ]
        ),
        encoding="utf-8",
    )
    print(f"wrote {json_path}")
    print(f"wrote {js_path}")
    print(f"wrote {screener_json_path}")
    print(f"wrote {screener_js_path}")
    print(f"wrote {kline_file_count} kline files under {KLINE_DIR}")
    print(f"wrote {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
