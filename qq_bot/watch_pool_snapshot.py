"""Watch-pool snapshot model for intraday alert V2."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from qq_bot.data_service import query_rocket_candidates


@dataclass
class WatchPoolItem:
    code: str
    name: str
    score: float | None = None
    level: str = ""
    sector: str = ""
    concept: str = ""
    latest_trade_date: str = ""
    price: float | None = None
    amount_yi: float | None = None


@dataclass
class WatchPoolSnapshot:
    items: dict[str, WatchPoolItem] = field(default_factory=dict)


def _safe_float(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def load_watch_pool_snapshot() -> WatchPoolSnapshot:
    items: dict[str, WatchPoolItem] = {}
    for row in query_rocket_candidates():
        code = str(row.get("code") or row.get("stock_code") or "").strip()
        if not code:
            continue
        items[code] = WatchPoolItem(
            code=code,
            name=str(row.get("name") or row.get("stock_name") or ""),
            score=_safe_float(row.get("score") or row.get("professional_score")),
            level=str(row.get("level") or row.get("professional_level") or ""),
            sector=str(row.get("sector") or row.get("industry") or ""),
            concept=str(row.get("concept") or ""),
            latest_trade_date=str(row.get("latest_trade_date") or ""),
            price=_safe_float(row.get("price") or row.get("close")),
            amount_yi=_safe_float(row.get("amount_yi")),
        )
    return WatchPoolSnapshot(items=items)


def compare_snapshots(old: WatchPoolSnapshot, new: WatchPoolSnapshot) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    old_codes = set(old.items)
    new_codes = set(new.items)
    for code in sorted(new_codes - old_codes):
        item = new.items[code]
        changes.append({"event_type": "watch_pool_state_change", "code": code, "name": item.name, "reason": "新进入观察池"})
    for code in sorted(old_codes & new_codes):
        before = old.items[code]
        after = new.items[code]
        reasons: list[str] = []
        if before.level != after.level:
            reasons.append(f"等级变化 {before.level}->{after.level}")
        if before.score is not None and after.score is not None and abs(after.score - before.score) >= 5:
            reasons.append(f"评分变化 {before.score:.1f}->{after.score:.1f}")
        if reasons:
            changes.append(
                {
                    "event_type": "watch_pool_state_change",
                    "code": code,
                    "name": after.name,
                    "reason": "；".join(reasons),
                }
            )
    for code in sorted(old_codes - new_codes):
        item = old.items[code]
        changes.append({"event_type": "watch_pool_state_change", "code": code, "name": item.name, "reason": "移出观察池"})
    return changes
