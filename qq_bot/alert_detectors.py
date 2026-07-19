"""Intraday alert V2 detectors."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from pathlib import Path
import re

from qq_bot.watch_pool_snapshot import WatchPoolSnapshot
from qq_bot.rocket_state import RocketMetrics


@dataclass(frozen=True)
class RocketThresholds:
    return_1m_pct: float
    return_3m_pct: float
    amount_min_yuan: float
    burst_ratio: float


@dataclass(frozen=True)
class RocketDecision:
    window: str
    price_move_pct: float
    amount_delta_yuan: float
    burst_ratio: float
    breakout_5m: bool


FULL_MARKET_THRESHOLDS = RocketThresholds(4.0, 4.0, 5_000_000, 2.5)
WATCH_THRESHOLDS = RocketThresholds(4.0, 4.0, 3_000_000, 2.0)


def classify_rocket(metrics: RocketMetrics, *, tier: str) -> RocketDecision | None:
    thresholds = WATCH_THRESHOLDS if tier == "watch_pool" else FULL_MARKET_THRESHOLDS
    one_minute_pass = (metrics.return_1m_pct or 0) >= thresholds.return_1m_pct
    if not one_minute_pass:
        return None
    amount_pass = (
        metrics.amount_valid
        and (metrics.amount_delta_1m_yuan or 0) >= thresholds.amount_min_yuan
        and ((metrics.amount_burst_ratio or 0) >= thresholds.burst_ratio or metrics.breakout_5m)
    )
    if not amount_pass:
        return None
    return RocketDecision(
        window="1m",
        price_move_pct=float(metrics.return_1m_pct or 0),
        amount_delta_yuan=float(metrics.amount_delta_1m_yuan or 0),
        burst_ratio=float(metrics.amount_burst_ratio or 0),
        breakout_5m=metrics.breakout_5m,
    )


def _build_event(
    *,
    event_type: str,
    target: str,
    severity: str,
    reason: str,
    source: str,
    cooldown_key: str,
    latest_trade_time: Any = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or datetime.now()
    return {
        "event_type": event_type,
        "target": target,
        "severity": severity,
        "event_time": current.strftime("%Y-%m-%d %H:%M:%S"),
        "latest_trade_time": str(latest_trade_time or ""),
        "reason": reason,
        "source": source,
        "cooldown_key": cooldown_key,
    }


def _source_event(event_type: str, reason: str, source: str, *, now: datetime | None = None) -> dict[str, Any]:
    return _build_event(
        event_type=event_type,
        target="实时数据源",
        severity="warning",
        reason=reason,
        source=source,
        cooldown_key=f"{event_type}:{source}:{reason[:30]}",
        now=now,
    )


def detect_stock_movements(
    snapshot: WatchPoolSnapshot,
    adapter: Any,
    *,
    now: datetime | None = None,
    change_threshold_pct: float = 5.0,
    amount_ratio_threshold: float = 2.0,
) -> list[dict[str, Any]]:
    snapshot_items = getattr(snapshot, "items", {}) or {}
    if not isinstance(snapshot_items, dict):
        snapshot_items = {}
    codes = sorted(snapshot_items)
    response = adapter.quote(codes)
    status = response.get("status")
    source = str(response.get("source") or "realtime")
    if status in {"failed", "disabled"}:
        return [_source_event("source_fault", str(response.get("reason") or "实时行情源异常"), source, now=now)]
    if status == "empty":
        return [_source_event("source_stale", str(response.get("reason") or "实时行情为空"), source, now=now)]
    quotes = response.get("quotes") or {}
    events: list[dict[str, Any]] = []
    for code, item in snapshot_items.items():
        quote = quotes.get(code) or {}
        if not quote:
            events.append(_source_event("source_stale", f"{code} 实时行情缺失", source, now=now))
            continue
        change_pct = float(quote.get("change_pct") or 0)
        amount_yi = float(quote.get("amount_yi") or 0)
        amount_ratio = amount_yi / item.amount_yi if item.amount_yi else 0
        if change_pct < change_threshold_pct and amount_ratio < amount_ratio_threshold:
            continue
        reason = f"观察池标的盘中异动：涨跌幅 {change_pct:+.2f}%，成交额约 {amount_yi:.2f} 亿"
        event = _build_event(
            event_type="watch_pool_stock_move",
            target=f"{item.name}({code})",
            severity="high" if change_pct >= 8 else "medium",
            reason=reason,
            source=str(quote.get("source") or source),
            cooldown_key=f"watch_pool_stock_move:{code}",
            latest_trade_time=quote.get("latest_trade_time"),
            now=now,
        )
        event["evidence"] = {
            "code": code,
            "name": item.name,
            "change_pct": change_pct,
            "amount_yi": amount_yi,
            "amount_ratio": round(amount_ratio, 3) if amount_ratio else None,
            "source": event["source"],
        }
        events.append(event)
    return events



# News cache for catalyst detection
_news_cache: list[dict[str, Any]] | None = None
_news_cache_mtime: float | None = None


_NEWS_API_CACHE_SECONDS = 300  # Re-fetch API news every 5 minutes


def _load_today_news() -> list[dict[str, Any]]:
    """Try real-time East Money API first, fall back to daily news file."""
    global _news_cache, _news_cache_mtime
    now = datetime.now()
    # Coarse time-bucket cache key (resets every 5 min)
    api_key = now.timestamp() // _NEWS_API_CACHE_SECONDS
    if _news_cache is not None and _news_cache_mtime == api_key:
        return _news_cache
    try:
        from scripts.fetch_market_news import fetch_eastmoney_fast_news, enrich_items
        today = now.strftime("%Y-%m-%d")
        items, status = fetch_eastmoney_fast_news(today, limit=12, timeout=5)
        if status.get("success") and items:
            enriched = enrich_items(items)
            _news_cache = enriched
            _news_cache_mtime = api_key
            return _news_cache
    except Exception:
        pass
    data_dir = Path(__file__).resolve().parent.parent / "data"
    candidates = sorted(data_dir.glob("daily_news_*.md"))
    if not candidates:
        _news_cache = []
        _news_cache_mtime = api_key
        return _news_cache
    latest_path = candidates[-1]
    try:
        mtime = latest_path.stat().st_mtime
    except OSError:
        _news_cache = []
        _news_cache_mtime = api_key
        return _news_cache
    _news_cache = _parse_news_md(latest_path)
    _news_cache_mtime = api_key
    return _news_cache


def _parse_news_md(path: Path) -> list[dict[str, Any]]:
    """Parse a daily_news_*.md file into structured news items."""
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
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
            current = {"category": category, "title": m.group(1), "theme": "", "impact": ""}
            continue
        if current and line.startswith("- "):
            key, _, value = line[2:].partition("：")
            if key == "关联题材":
                current["theme"] = value.strip()
            elif key == "影响方向":
                current["impact"] = value.strip()
    if current:
        items.append(current)
    return items[:12]


_CATALYST_CATEGORIES = ["海外催化", "政策消息", "行业消息", "公司公告"]


def _match_sector_news(sector_name: str, news_items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Find news items matching the sector, grouped by category.
    Handles both API format (themes=list) and file format (theme=str).
    """
    matched: dict[str, list[dict[str, Any]]] = {cat: [] for cat in _CATALYST_CATEGORIES}
    for item in news_items:
        # Get themes from either format
        themes = item.get("themes") or []
        if isinstance(themes, str):
            themes = [themes]
        theme_str = item.get("theme", "")
        if theme_str:
            themes.append(theme_str)
        category = item.get("category", "")
        if category not in matched:
            continue
        if not themes:
            continue
        # Check if any theme shares characters with the sector name
        matched_flag = False
        for theme in themes:
            common = set(sector_name) & set(theme)
            if len(common) >= 1:
                matched_flag = True
                break
        if matched_flag:
            matched[category].append(item)
    return matched


def detect_sector_lifts(
    adapter: Any,
    *,
    now: datetime | None = None,
    change_threshold_pct: float = 3.0,
    breadth_threshold: int = 5,
) -> list[dict[str, Any]]:
    response = adapter.sectors()
    status = response.get("status")
    source = str(response.get("source") or "realtime_sector")
    if status in {"failed", "disabled"}:
        return [_source_event("source_fault", str(response.get("reason") or "实时板块源异常"), source, now=now)]
    if status == "empty":
        return [_source_event("source_stale", str(response.get("reason") or "实时板块为空"), source, now=now)]
    events: list[dict[str, Any]] = []
    for item in response.get("sectors") or []:
        change_pct = float(item.get("change_pct") or 0)
        breadth = int(item.get("breadth") or item.get("stock_count") or 0)
        if change_pct < change_threshold_pct or breadth < breadth_threshold:
            continue
        name = str(item.get("name") or "板块")
        event = _build_event(
            event_type="sector_lift",
            target=name,
            severity="high" if change_pct >= 5 else "medium",
            reason=f"{name} 板块拉升：涨幅 {change_pct:+.2f}%，扩散家数 {breadth}",
            source=str(item.get("source") or source),
            cooldown_key=f"sector_lift:{name}",
            latest_trade_time=item.get("latest_trade_time"),
            now=now,
        )
        catalyst = _match_sector_news(name, _load_today_news())
        event["evidence"] = {
            "change_pct": change_pct,
            "breadth": breadth,
            "lead_stocks": item.get("lead_names") or item.get("lead_stocks") or [],
            "catalyst_news": catalyst,
            "source": event["source"],
        }
        events.append(event)
    return events
