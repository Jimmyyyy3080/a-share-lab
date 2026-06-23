"""Read-only data access for the QQ stock-selection bot.

This module reads artifacts that the backend workflow already generated under
outputs/. It never triggers data updates or calls scripts/.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

from qq_bot.config import OUTPUTS_DIR, ROCKET_THRESHOLD_PCT


AGENT_STOCK_POOL_JSON = OUTPUTS_DIR / "agent_stock_pool.json"
FULL_MARKET_CACHE_CSV = OUTPUTS_DIR / "full_market_recent_price_cache.csv"
VISUAL_DASHBOARD_JSON = OUTPUTS_DIR / "visual_dashboard_data.json"
DATA_FRESHNESS_JSON = OUTPUTS_DIR / "data_freshness.json"
EASTMONEY_BOARD_CSV = OUTPUTS_DIR / "eastmoney_concept_board_summary.csv"
PROFESSIONAL_SIGNALS_CSV = OUTPUTS_DIR / "professional_signals.csv"
AKQUANT_FACTOR_CSV = OUTPUTS_DIR / "akquant_factor_scores.csv"
CHAN_STRUCTURE_CSV = OUTPUTS_DIR / "chan_structure_scores.csv"
TECHNICAL_FACTOR_CSV = OUTPUTS_DIR / "technical_factor_scores.csv"
DAILY_STRATEGY_JSON = OUTPUTS_DIR / "daily_strategy_observation.json"

_JSON_CACHE: dict[Path, tuple[float, Any]] = {}
_CSV_FIND_CACHE: dict[tuple[Path, str], dict[str, Any] | None] = {}
_PRICE_ROW_CACHE: dict[tuple[str, str], dict[str, Any] | None] = {}


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    mtime = path.stat().st_mtime
    cached = _JSON_CACHE.get(path)
    if cached and cached[0] == mtime:
        data = cached[1]
        return data if isinstance(data, dict) else {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    _JSON_CACHE[path] = (mtime, data)
    return data if isinstance(data, dict) else {}


def _safe_float(value: Any, default: float | None = None) -> float | None:
    try:
        if value is None:
            return default
        if isinstance(value, float) and math.isnan(value):
            return default
        text = str(value).strip()
        if text in {"", "nan", "None", "--"}:
            return default
        return float(text)
    except Exception:
        return default


def _safe_int(value: Any, default: int | None = None) -> int | None:
    number = _safe_float(value)
    return int(number) if number is not None else default


def _norm_code(value: Any) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return digits[-6:].zfill(6) if digits else ""


def _agent_pool_items() -> list[dict[str, Any]]:
    data = _read_json(AGENT_STOCK_POOL_JSON)
    items = data.get("items") or []
    return [item for item in items if isinstance(item, dict)]


def _latest_trade_date() -> str:
    freshness = _read_json(DATA_FRESHNESS_JSON)
    full_cache = freshness.get("full_market_cache") or {}
    latest = full_cache.get("latest_trade_date") or freshness.get("latest_trade_date")
    if latest:
        return str(latest)
    pool = _read_json(AGENT_STOCK_POOL_JSON)
    meta = pool.get("meta") or {}
    return str(meta.get("latest_trade_date") or "")


def _find_pool_item(code_or_name: str) -> dict[str, Any] | None:
    query = str(code_or_name or "").strip()
    if not query:
        return None
    code = _norm_code(query)
    for item in _agent_pool_items():
        item_code = _norm_code(item.get("stock_code"))
        if code and item_code == code:
            return item
        if query in {str(item.get("stock_name") or "").strip(), str(item.get("stock_code") or "").strip()}:
            return item
    return None


def _price_row_for_code(code: str, latest_date: str) -> dict[str, Any] | None:
    key = (code, latest_date)
    if key in _PRICE_ROW_CACHE:
        return _PRICE_ROW_CACHE[key]
    if not FULL_MARKET_CACHE_CSV.exists() or not code:
        _PRICE_ROW_CACHE[key] = None
        return None

    usecols = ["stock_code", "date", "open", "high", "low", "close", "volume", "amount"]
    try:
        with pd.read_csv(
            FULL_MARKET_CACHE_CSV,
            usecols=usecols,
            dtype={"stock_code": "string", "date": "string"},
            chunksize=200_000,
        ) as chunks:
            for chunk in chunks:
                normalized = chunk["stock_code"].astype(str).str.replace(r"\D", "", regex=True).str.zfill(6)
                mask = normalized.eq(code)
                if latest_date:
                    mask &= chunk["date"].astype(str).eq(latest_date)
                matches = chunk.loc[mask]
                if not matches.empty:
                    row = matches.iloc[-1].to_dict()
                    row["stock_code"] = code
                    _PRICE_ROW_CACHE[key] = row
                    return row
    except Exception:
        pass
    _PRICE_ROW_CACHE[key] = None
    return None


def _find_csv_row_by_code(path: Path, code: str) -> dict[str, Any] | None:
    key = (path, code)
    if key in _CSV_FIND_CACHE:
        return _CSV_FIND_CACHE[key]
    if not path.exists() or not code:
        _CSV_FIND_CACHE[key] = None
        return None
    try:
        frame = pd.read_csv(path, dtype={"stock_code": "string"})
        if "stock_code" not in frame.columns:
            _CSV_FIND_CACHE[key] = None
            return None
        normalized = frame["stock_code"].astype(str).str.replace(r"\D", "", regex=True).str.zfill(6)
        matches = frame.loc[normalized.eq(code)]
        row = matches.iloc[0].to_dict() if not matches.empty else None
    except Exception:
        row = None
    _CSV_FIND_CACHE[key] = row
    return row


def query_stock(code_or_name: str) -> dict[str, Any] | None:
    """Query one stock by code or exact Chinese name."""
    item = _find_pool_item(code_or_name)
    if not item:
        return None
    code = _norm_code(item.get("stock_code"))
    latest_date = str(item.get("latest_trade_date") or _latest_trade_date())
    price_row = _price_row_for_code(code, latest_date)
    price = _safe_float((price_row or {}).get("close"), _safe_float(item.get("close")))
    amount = _safe_float((price_row or {}).get("amount"))

    return {
        "code": code,
        "name": str(item.get("stock_name") or ""),
        "price": price,
        "change_pct": None,
        "pct_20d": _safe_float(item.get("pct_20d")),
        "pct_60d": _safe_float(item.get("pct_60d")),
        "open": _safe_float((price_row or {}).get("open")),
        "high": _safe_float((price_row or {}).get("high")),
        "low": _safe_float((price_row or {}).get("low")),
        "amount_yi": round(amount / 100_000_000, 4) if amount is not None else None,
        "volume": _safe_int((price_row or {}).get("volume")),
        "final_score": _safe_float(item.get("final_score")),
        "grade": item.get("grade") or "未分级",
        "professional_level": item.get("professional_level"),
        "akq_level": item.get("akq_level"),
        "allowed_action": item.get("allowed_action"),
        "entry_reason": item.get("entry_reason") or "",
        "avoid_reason": item.get("avoid_reason") or "",
        "validation_status": item.get("validation_status"),
        "recent_signal_quality": item.get("recent_signal_quality"),
        "latest_trade_date": latest_date,
        "sources": ["agent_stock_pool", "full_market_recent_price_cache"],
    }


def query_market_index() -> dict[str, Any]:
    """Return compact market state from visual dashboard data."""
    dashboard = _read_json(VISUAL_DASHBOARD_JSON)
    market = dashboard.get("market") or {}
    return {
        "latest_trade_date": market.get("latest_trade_date") or _latest_trade_date(),
        "regime": market.get("regime") or "unknown",
        "reason": market.get("reason") or "",
        "temperature": _safe_float(market.get("temperature")),
        "stock_count": _safe_int(market.get("stock_count")),
        "up_count": _safe_int(market.get("up_count")),
        "down_count": _safe_int(market.get("down_count")),
        "flat_count": _safe_int(market.get("flat_count")),
        "above_ma20_ratio": _safe_float(market.get("above_ma20_ratio")),
        "median_return_5d": _safe_float(market.get("median_return_5d")),
        "total_amount_yi": _safe_float(market.get("total_amount_yi")),
        "sources": ["visual_dashboard_data"],
    }


def query_sector_ranking(top_n: int = 10) -> list[dict[str, Any]]:
    """Return concept/sector ranking, best effort."""
    top_n = max(1, min(int(top_n or 10), 50))
    if EASTMONEY_BOARD_CSV.exists():
        try:
            frame = pd.read_csv(EASTMONEY_BOARD_CSV)
            if "board_change_pct" in frame.columns:
                frame = frame.sort_values("board_change_pct", ascending=False)
            rows = []
            for _, row in frame.head(top_n).iterrows():
                rows.append(
                    {
                        "name": row.get("board_name"),
                        "change_pct": _safe_float(row.get("board_change_pct")),
                        "lead_stock": row.get("lead_stock"),
                        "stock_count": _safe_int(row.get("stock_count")),
                        "source": "eastmoney_concept_board_summary",
                    }
                )
            return rows
        except Exception:
            pass

    dashboard = _read_json(VISUAL_DASHBOARD_JSON)
    items = ((dashboard.get("sector") or {}).get("items") or [])[:top_n]
    return [
        {
            "name": item.get("industry"),
            "change_pct": _safe_float(item.get("avg_pct_1d")),
            "lead_stock": None,
            "stock_count": _safe_int(item.get("stock_count")),
            "source": "visual_dashboard_data",
        }
        for item in items
        if isinstance(item, dict)
    ]


def query_limit_up_down() -> dict[str, Any]:
    """Return a safe placeholder for limit-up/down until realtime data exists."""
    strategy = _read_json(DAILY_STRATEGY_JSON)
    market = strategy.get("market") or {}
    return {
        "latest_trade_date": market.get("latest_date") or _latest_trade_date(),
        "limit_up": [],
        "limit_down": [],
        "note": "Phase 1 暂未接入实时涨跌停明细，仅保留安全查询接口。",
        "sources": ["daily_strategy_observation"],
    }


def query_rocket_candidates() -> list[dict[str, Any]]:
    """Return Phase 1 rocket-like candidates from professional signals."""
    if not PROFESSIONAL_SIGNALS_CSV.exists():
        return []
    try:
        frame = pd.read_csv(PROFESSIONAL_SIGNALS_CSV, dtype={"stock_code": "string"})
    except Exception:
        return []
    if frame.empty:
        return []
    if "pct_20d" in frame.columns:
        frame = frame.loc[pd.to_numeric(frame["pct_20d"], errors="coerce").fillna(0) > ROCKET_THRESHOLD_PCT]
    if "amount" in frame.columns:
        frame = frame.loc[pd.to_numeric(frame["amount"], errors="coerce").fillna(0) > 100_000_000]
    if "professional_score" in frame.columns:
        frame = frame.sort_values("professional_score", ascending=False)
    rows: list[dict[str, Any]] = []
    for _, row in frame.head(20).iterrows():
        amount = _safe_float(row.get("amount"))
        rows.append(
            {
                "code": _norm_code(row.get("stock_code")),
                "name": row.get("stock_name"),
                "price": _safe_float(row.get("close")),
                "pct_20d": _safe_float(row.get("pct_20d")),
                "amount_yi": round(amount / 100_000_000, 4) if amount is not None else None,
                "score": _safe_float(row.get("professional_score")),
                "level": row.get("professional_level"),
                "latest_trade_date": _latest_trade_date(),
                "source": "professional_signals",
            }
        )
    return rows


def query_deep_analysis(code: str) -> dict[str, Any] | None:
    """Merge available signal/factor rows for one stock."""
    stock = query_stock(code)
    if not stock:
        return None
    norm = stock["code"]
    professional = _find_csv_row_by_code(PROFESSIONAL_SIGNALS_CSV, norm) or {}
    akquant = _find_csv_row_by_code(AKQUANT_FACTOR_CSV, norm) or {}
    chan = _find_csv_row_by_code(CHAN_STRUCTURE_CSV, norm) or {}
    technical = _find_csv_row_by_code(TECHNICAL_FACTOR_CSV, norm) or {}
    return {
        "code": norm,
        "name": stock.get("name"),
        "stock": stock,
        "professional": professional,
        "akquant": akquant,
        "chan": chan,
        "technical": technical,
        "sources": [
            "agent_stock_pool",
            "professional_signals",
            "akquant_factor_scores",
            "chan_structure_scores",
            "technical_factor_scores",
        ],
    }
