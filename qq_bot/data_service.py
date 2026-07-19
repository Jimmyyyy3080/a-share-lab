"""Read-only data access for the QQ stock-selection bot.

This module reads artifacts that the backend workflow already generated under
outputs/. It never triggers data updates or calls scripts/.

NOTE: For realtime data during trading hours, see realtime_service.py
which queries East Money HTTP API directly.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from qq_bot.adjusted_prices import PriceBasisSelection, create_price_basis_router, expected_raw_latest_date
from qq_bot.config import OUTPUTS_DIR, ROCKET_THRESHOLD_PCT
from qq_bot.config import DATA_FRESHNESS_PATH, MARKET_SYNC_STATUS_PATH, SECURITY_MASTER_PATH
from qq_bot.data_trust import evaluate_data_trust
from qq_bot.entitlements import resolve_audit_log_path
from qq_bot.realtime_validation import validate_realtime_source
from qq_bot.runtime_state import read_today_alert_summary
from qq_bot.security_master import SecurityMaster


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
MARKET_SYNC_STATUS_JSON = MARKET_SYNC_STATUS_PATH

_JSON_CACHE: dict[Path, tuple[float, Any]] = {}
_CSV_FIND_CACHE: dict[tuple[Path, str], dict[str, Any] | None] = {}
_PRICE_ROW_CACHE: dict[tuple[str, str], dict[str, Any] | None] = {}
_PRICE_HISTORY_CACHE: dict[tuple[str, str, float], list[dict[str, Any]]] = {}

TRUST_STALE_WARNING = "数据过期警告：本报告基于旧行情数据，不适合用于今日复盘"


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


def _artifact_exists(path: Path) -> bool:
    try:
        return path.exists() and path.stat().st_size > 0
    except Exception:
        return False


def _calculation_price_basis() -> PriceBasisSelection:
    return create_price_basis_router().for_calculation(
        expected_latest_date=expected_raw_latest_date(DATA_FRESHNESS_PATH)
    )


def query_data_trust_status(*, now: datetime | None = None) -> dict[str, Any]:
    """Reconcile physical market artifacts before allowing formal output."""
    return evaluate_data_trust(
        cache_path=FULL_MARKET_CACHE_CSV,
        freshness_path=DATA_FRESHNESS_JSON,
        sync_status_path=MARKET_SYNC_STATUS_JSON,
        critical_artifacts=[PROFESSIONAL_SIGNALS_CSV],
        now=now,
    )


def query_market_sync_status() -> dict[str, Any]:
    payload = _read_json(MARKET_SYNC_STATUS_JSON)
    if not payload:
        return {"available": False, "reason": "尚无收盘同步记录。"}
    return {"available": True, **payload}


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


def _price_history_for_code(code: str, trusted_date: str, *, limit: int = 120) -> list[dict[str, Any]]:
    if not FULL_MARKET_CACHE_CSV.exists() or not code:
        return []
    try:
        modified = FULL_MARKET_CACHE_CSV.stat().st_mtime
    except OSError:
        return []
    key = (code, trusted_date, modified)
    if key in _PRICE_HISTORY_CACHE:
        return [dict(row) for row in _PRICE_HISTORY_CACHE[key]]
    usecols = ["stock_code", "date", "open", "high", "low", "close", "volume", "amount"]
    frames: list[pd.DataFrame] = []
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
                if trusted_date:
                    mask &= chunk["date"].astype(str).str[:10].le(trusted_date)
                matched = chunk.loc[mask, usecols]
                if not matched.empty:
                    frames.append(matched)
    except (OSError, ValueError, pd.errors.ParserError):
        return []
    if not frames:
        _PRICE_HISTORY_CACHE[key] = []
        return []
    history = pd.concat(frames, ignore_index=True)
    history["date"] = history["date"].astype(str).str[:10]
    history = history.sort_values("date").drop_duplicates("date", keep="last").tail(max(2, int(limit)))
    rows = history.to_dict(orient="records")
    _PRICE_HISTORY_CACHE[key] = rows
    return [dict(row) for row in rows]


def _resolve_code_and_name(code_or_name: str) -> tuple[str, str]:
    item = _find_pool_item(code_or_name)
    if item:
        return _norm_code(item.get("stock_code")), str(item.get("stock_name") or "")
    code = _norm_code(code_or_name)
    if code:
        try:
            resolved = SecurityMaster.load(SECURITY_MASTER_PATH).resolve(code)
            if resolved.record is not None:
                return code, str(resolved.record.name or "")
        except (OSError, ValueError):
            pass
        return code, ""
    try:
        resolved = SecurityMaster.load(SECURITY_MASTER_PATH).resolve(str(code_or_name or "").strip())
        if resolved.record is not None:
            return _norm_code(resolved.record.code), str(resolved.record.name or "")
    except (OSError, ValueError):
        pass
    return "", ""


def query_stock_daily_basis(code_or_name: str, *, trusted_trade_date: str = "") -> dict[str, Any]:
    """Read confirmed historical daily bars independently of watch-pool membership."""

    from qq_bot.intraday_evidence import build_daily_basis

    code, name = _resolve_code_and_name(code_or_name)
    if not code:
        return {"status": "missing", "reason": "未识别到股票代码。"}
    trusted = str(trusted_trade_date or "")
    if not trusted:
        trust = query_data_trust_status()
        daily = trust.get("daily_cache") or {}
        trusted = str(daily.get("effective_trade_date") or trust.get("latest_trade_date") or "")
    basis = build_daily_basis(
        _price_history_for_code(code, trusted),
        trusted_trade_date=trusted,
        source="full_market_recent_price_cache",
    )
    basis.update(
        {
            "code": code,
            "name": name,
            "sources": ["full_market_recent_price_cache"],
            "price_basis": "unadjusted",
        }
    )
    return basis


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
    trust = query_data_trust_status()
    daily = trust.get("daily_cache") if isinstance(trust.get("daily_cache"), dict) else {}
    latest_date = str(
        daily.get("effective_trade_date")
        or trust.get("latest_trade_date")
        or item.get("latest_trade_date")
        or _latest_trade_date()
    )
    price_row = _price_row_for_code(code, latest_date)
    price = _safe_float((price_row or {}).get("close"), _safe_float(item.get("close")))
    amount = _safe_float((price_row or {}).get("amount"))
    change_pct = _safe_float(item.get("pct_1d"))
    if change_pct is None:
        daily_basis = query_stock_daily_basis(code, trusted_trade_date=latest_date)
        change_pct = _safe_float(daily_basis.get("return_1d_pct")) if daily_basis.get("status") == "ok" else None
    price_basis = _calculation_price_basis()

    return {
        "code": code,
        "name": str(item.get("stock_name") or ""),
        "price": price,
        "change_pct": change_pct,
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
        "price_basis": price_basis.basis,
        "adjust_status": price_basis.status,
        "adjustment_source": price_basis.source,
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


def query_close_review_snapshot() -> dict[str, Any]:
    """Build one date-consistent closing snapshot from professional signals."""
    if not PROFESSIONAL_SIGNALS_CSV.exists():
        return {}
    try:
        frame = pd.read_csv(PROFESSIONAL_SIGNALS_CSV, dtype={"stock_code": "string"})
    except Exception:
        return {}
    required = {"stock_code", "stock_name", "data_date", "market_regime"}
    if frame.empty or not required.issubset(frame.columns):
        return {}

    dates = frame["data_date"].dropna().astype(str).str[:10]
    if dates.empty:
        return {}
    data_date = str(dates.max())
    current = frame.loc[frame["data_date"].astype(str).str[:10].eq(data_date)].copy()
    if current.empty:
        return {}

    regimes = current["market_regime"].dropna().astype(str).str.strip()
    market_regime = str(regimes.mode().iloc[0]) if not regimes.empty else "unknown"

    sector_column = next((name for name in ("sector", "industry") if name in current.columns), "")
    sectors: list[dict[str, Any]] = []
    if sector_column:
        current[sector_column] = current[sector_column].fillna("").astype(str).str.strip()
        current = current.loc[current[sector_column].ne("")]
        if not current.empty:
            score_column = "sector_strength_score" if "sector_strength_score" in current.columns else "professional_score"
            scores = pd.to_numeric(current.get(score_column), errors="coerce").fillna(0)
            ranked = (
                current.assign(_sector_score=scores)
                .groupby(sector_column, as_index=False)["_sector_score"]
                .max()
                .sort_values(["_sector_score", sector_column], ascending=[False, True])
            )
            sectors = [
                {"name": str(row[sector_column]), "score": float(row["_sector_score"])}
                for _, row in ranked.head(3).iterrows()
            ]

    scores = pd.to_numeric(current.get("professional_score"), errors="coerce").fillna(0)
    ranked_picks = current.assign(_professional_score=scores).sort_values("_professional_score", ascending=False)
    picks = [
        {
            "code": _norm_code(row.get("stock_code")),
            "name": str(row.get("stock_name") or "").strip(),
            "score": float(row.get("_professional_score") or 0),
            "level": str(row.get("professional_level") or "").strip(),
        }
        for _, row in ranked_picks.head(3).iterrows()
    ]
    levels = current.get("professional_level", pd.Series(dtype=str)).fillna("").astype(str)
    return {
        "data_date": data_date,
        "market_regime": market_regime,
        "sectors": sectors,
        "picks": picks,
        "signal_count": int(len(current)),
        "a_level_count": int(levels.str.contains("A 级", regex=False).sum()),
        "source": "professional_signals",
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


def query_sector_topic(topic: str, top_n: int = 5) -> dict[str, Any]:
    """Return a local-first concept/sector answer payload for a user topic."""
    query = str(topic or "").strip()
    top_n = max(1, min(int(top_n or 5), 10))
    sources: list[str] = []
    boards: list[dict[str, Any]] = []
    stocks: list[dict[str, Any]] = []

    if EASTMONEY_BOARD_CSV.exists():
        sources.append("eastmoney_concept_board_summary")
        try:
            frame = pd.read_csv(EASTMONEY_BOARD_CSV)
            if query:
                mask = frame.astype(str).apply(
                    lambda col: col.str.contains(query, case=False, na=False, regex=False)
                ).any(axis=1)
                frame = frame.loc[mask]
            if "board_change_pct" in frame.columns:
                frame = frame.sort_values("board_change_pct", ascending=False)
            for _, row in frame.head(top_n).iterrows():
                boards.append(
                    {
                        "name": row.get("board_name"),
                        "change_pct": _safe_float(row.get("board_change_pct")),
                        "lead_stock": row.get("lead_stock"),
                        "stock_count": _safe_int(row.get("stock_count")),
                        "source": "eastmoney_concept_board_summary",
                    }
                )
        except Exception:
            boards = []

    if PROFESSIONAL_SIGNALS_CSV.exists():
        sources.append("professional_signals")
        try:
            frame = pd.read_csv(PROFESSIONAL_SIGNALS_CSV, dtype={"stock_code": "string"})
            if query:
                searchable_cols = [
                    col
                    for col in ["stock_name", "industry", "sector", "signal_types", "trigger_conditions"]
                    if col in frame.columns
                ]
                if searchable_cols:
                    mask = frame[searchable_cols].astype(str).apply(
                        lambda col: col.str.contains(query, case=False, na=False, regex=False)
                    ).any(axis=1)
                    frame = frame.loc[mask]
            if "professional_score" in frame.columns:
                frame = frame.sort_values("professional_score", ascending=False)
            for _, row in frame.head(top_n).iterrows():
                stocks.append(
                    {
                        "code": _norm_code(row.get("stock_code")),
                        "name": row.get("stock_name"),
                        "sector": row.get("sector") or row.get("industry"),
                        "score": _safe_float(row.get("professional_score")),
                        "level": row.get("professional_level"),
                        "pct_20d": _safe_float(row.get("pct_20d")),
                        "risk_flags": row.get("risk_flags"),
                        "source": "professional_signals",
                    }
                )
        except Exception:
            stocks = []

    return {
        "topic": query,
        "latest_trade_date": _latest_trade_date(),
        "boards": boards,
        "stocks": stocks,
        "sources": sorted(set(sources)),
        "risk_note": "板块和概念轮动较快，结果仅供研究观察，需结合数据状态和人工复核。",
    }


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
    trusted_date = str(stock.get("latest_trade_date") or "")[:10]
    technical_date = str(
        technical.get("data_date")
        or technical.get("latest_date")
        or technical.get("trade_date")
        or technical.get("as_of")
        or ""
    )[:10]
    if not technical or (trusted_date and technical_date != trusted_date):
        daily_basis = query_stock_daily_basis(norm, trusted_trade_date=trusted_date)
        if daily_basis.get("status") == "ok":
            technical = daily_basis
    sources = ["agent_stock_pool"]
    for present, source in (
        (professional, "professional_signals"),
        (akquant, "akquant_factor_scores"),
        (chan, "chan_structure_scores"),
    ):
        if present:
            sources.append(source)
    if technical:
        sources.append(
            "full_market_recent_price_cache"
            if technical.get("source") == "full_market_recent_price_cache"
            else "technical_factor_scores"
        )
    return {
        "code": norm,
        "name": stock.get("name"),
        "stock": stock,
        "professional": professional,
        "akquant": akquant,
        "chan": chan,
        "technical": technical,
        "sources": sources,
    }


def query_daily_report_status(today: date | None = None) -> dict[str, Any]:
    current = today or date.today()
    candidates = [
        OUTPUTS_DIR / f"a_share_daily_report_full_{current.isoformat()}.md",
        OUTPUTS_DIR / f"a_share_daily_report_{current.isoformat()}.md",
    ]
    found = next((path for path in candidates if path.exists()), None)
    trust = query_data_trust_status()
    if not found:
        return {
            "available": False,
            "filename": "",
            "modified_time": "",
            "trust_status": trust,
            "push_types": ["早盘", "午间", "收盘", "信号摘要", "完整日报"],
            "reason": "今日完整日报文件尚未生成。",
        }
    try:
        modified_time = datetime.fromtimestamp(found.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        modified_time = ""
    return {
        "available": True,
        "filename": found.name,
        "modified_time": modified_time,
        "trust_status": trust,
        "push_types": ["早盘", "午间", "收盘", "信号摘要", "完整日报"],
        "reason": "今日报告文件可用。",
    }


def query_watch_pool_explanation(target: str) -> dict[str, Any]:
    data = query_deep_analysis(target) or {}
    stock = data.get("stock") or {}
    if not stock:
        return {
            "code": _norm_code(target),
            "name": "",
            "score": None,
            "level": "",
            "entry_reason": "",
            "factor_contributions": [],
            "sources": [],
            "missing_evidence": ["agent_stock_pool"],
            "risks": ["本地观察池暂无该标的记录。"],
        }
    contributions: list[dict[str, Any]] = []
    for name, row, keys in [
        ("professional", data.get("professional") or {}, ["professional_level", "professional_score"]),
        ("akquant", data.get("akquant") or {}, ["akquant_factor_level", "akquant_factor_score"]),
        ("technical", data.get("technical") or {}, ["technical_level", "technical_score"]),
        ("chan", data.get("chan") or {}, ["chan_level", "chan_score"]),
    ]:
        values = [row.get(key) for key in keys if row.get(key) not in (None, "", "nan")]
        if values:
            contributions.append({"name": name, "value": " / ".join(str(value) for value in values[:2])})
    missing = []
    for source_name, row in [
        ("professional_signals", data.get("professional") or {}),
        ("akquant_factor_scores", data.get("akquant") or {}),
        ("technical_factor_scores", data.get("technical") or {}),
        ("chan_structure_scores", data.get("chan") or {}),
    ]:
        if not row:
            missing.append(source_name)
    return {
        "code": stock.get("code"),
        "name": stock.get("name"),
        "score": stock.get("final_score"),
        "level": stock.get("grade") or stock.get("professional_level"),
        "entry_reason": stock.get("entry_reason") or stock.get("avoid_reason") or "",
        "factor_contributions": contributions,
        "sources": data.get("sources") or ["agent_stock_pool"],
        "missing_evidence": missing,
        "risks": ["仅基于当前本地观察池和因子 artifacts，需人工复核。"],
    }


def query_today_alert_summary() -> dict[str, Any]:
    return read_today_alert_summary()


def _alert_evaluation_components():
    from qq_bot.alert_evaluation import AlertEvaluationStore, ThresholdManager
    from qq_bot.config import ALERT_EVALUATION_DIR, ALERT_THRESHOLD_STATE_PATH

    store = AlertEvaluationStore(ALERT_EVALUATION_DIR)
    return store, ThresholdManager(ALERT_THRESHOLD_STATE_PATH, evaluation_store=store)


def record_alert_feedback(
    *,
    event_id: str,
    label: str,
    target_type: str,
    target_id: int,
    user_id: int,
    tier: str,
) -> dict[str, Any]:
    store, _ = _alert_evaluation_components()
    event = store.find_event(event_id)
    if not event:
        return {"ok": False, "reason": "未找到该预警编号，请检查最近预警中的 event_id。"}
    record = store.record_feedback(
        event_id=event_id,
        label=label,
        event_type=str(event.get("event_type") or "unknown"),
        target_type=target_type,
        target_id=target_id,
        user_id=user_id,
        tier=tier,
    )
    return {"ok": True, **record}


def query_alert_evaluation_status() -> dict[str, Any]:
    store, manager = _alert_evaluation_components()
    return {**store.daily_summary(), "active_thresholds": manager.active()}


def query_alert_threshold_recommendation() -> dict[str, Any]:
    _, manager = _alert_evaluation_components()
    recommendations = []
    for event_type in ("watch_pool_stock_move", "sector_lift"):
        value = manager.recommend(event_type)
        if value:
            recommendations.append(value)
    return {"recommendations": recommendations, "active_thresholds": manager.active()}


def apply_alert_threshold_recommendation(recommendation_id: str, *, tier: str) -> dict[str, Any]:
    _, manager = _alert_evaluation_components()
    try:
        value = manager.apply(recommendation_id, actor_tier=tier)
    except (PermissionError, KeyError) as exc:
        return {"ok": False, "reason": str(exc)}
    return {"ok": True, "action": "applied", "recommendation": value, "active_thresholds": manager.active()}


def rollback_alert_threshold(*, tier: str) -> dict[str, Any]:
    _, manager = _alert_evaluation_components()
    try:
        active = manager.rollback(actor_tier=tier)
    except PermissionError as exc:
        return {"ok": False, "reason": str(exc)}
    return {"ok": True, "action": "rolled_back", "active_thresholds": active}


def query_last_push_status() -> dict[str, Any]:
    path = resolve_audit_log_path()
    if not path.exists():
        return {"available": False, "reason": "尚未找到审计日志，暂无最近推送状态。"}
    last: dict[str, Any] | None = None
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if item.get("target_type") and item.get("feature_name"):
                last = item
    except Exception as exc:
        return {"available": False, "reason": f"读取审计日志失败：{exc}"}
    if not last:
        return {"available": False, "reason": "审计日志暂无推送记录。"}
    return {
        "available": True,
        "timestamp": last.get("timestamp"),
        "target_type": last.get("target_type"),
        "target_id": last.get("target_id"),
        "feature_name": last.get("feature_name"),
        "tier": last.get("tier"),
        "data_status": last.get("data_status"),
        "send_result": last.get("send_result"),
    }


def query_realtime_source_health() -> dict[str, Any]:
    return validate_realtime_source()


def query_watch_pool_trend(previous_snapshot_path: str | Path | None = None) -> dict[str, Any]:
    from qq_bot.watch_pool_snapshot import compare_snapshots, load_watch_pool_snapshot

    current = load_watch_pool_snapshot()
    path = Path(previous_snapshot_path) if previous_snapshot_path else OUTPUTS_DIR / "watch_pool_previous_snapshot.json"
    if not path.exists():
        return {
            "status": "degraded",
            "current_count": len(current.items),
            "previous_count": 0,
            "added": [],
            "removed": [],
            "changed": [],
            "sources": ["professional_signals"],
            "reason": "暂无上一轮观察池快照，先展示当前规模，后续运行后可比较变化。",
        }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        rows = payload.get("items") if isinstance(payload, dict) else []
        from qq_bot.watch_pool_snapshot import WatchPoolItem, WatchPoolSnapshot

        previous = WatchPoolSnapshot()
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            code = _norm_code(row.get("code") or row.get("stock_code"))
            if not code:
                continue
            previous.items[code] = WatchPoolItem(
                code=code,
                name=str(row.get("name") or row.get("stock_name") or ""),
                score=_safe_float(row.get("score")),
                level=str(row.get("level") or ""),
            )
    except Exception as exc:
        return {
            "status": "degraded",
            "current_count": len(current.items),
            "previous_count": 0,
            "added": [],
            "removed": [],
            "changed": [],
            "sources": ["professional_signals"],
            "reason": f"上一轮观察池快照读取失败：{exc}",
        }
    changes = compare_snapshots(previous, current)
    added = [item for item in changes if "新进入" in str(item.get("reason") or "")]
    removed = [item for item in changes if "移出" in str(item.get("reason") or "")]
    changed = [item for item in changes if item not in added and item not in removed]
    return {
        "status": "ok",
        "current_count": len(current.items),
        "previous_count": len(previous.items),
        "added": added,
        "removed": removed,
        "changed": changed,
        "sources": ["professional_signals"],
        "reason": "",
    }
