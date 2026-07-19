"""Deterministic quantitative features for QQ market research."""

from __future__ import annotations

from typing import Any


def _number(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def aggregate_flow_windows(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate main capital flow over standard distinct trade-date windows."""
    by_date: dict[str, float] = {}
    for row in records:
        date = str(row.get("date") or "").strip()
        if date:
            by_date[date] = _number(row.get("main_net_yuan"))

    dates = sorted(by_date)
    result: dict[str, Any] = {
        "as_of": dates[-1] if dates else "",
        "sample_days": len(dates),
    }
    for window in (1, 3, 5, 10):
        total_yuan = sum(by_date[day] for day in dates[-window:])
        result[f"main_flow_{window}d_yi"] = round(total_yuan / 100_000_000, 2)
    return result


def compute_sector_breadth(
    members: list[dict[str, Any]],
    *,
    leader_limit: int = 5,
) -> dict[str, Any]:
    """Compute advancing breadth and leaders from normalized sector members."""
    rows = [dict(item) for item in members if isinstance(item, dict)]
    advancing = [item for item in rows if _number(item.get("change_pct")) > 0]
    declining = [item for item in rows if _number(item.get("change_pct")) < 0]
    leaders = sorted(
        rows,
        key=lambda item: _number(item.get("change_pct")),
        reverse=True,
    )[: max(0, int(leader_limit))]
    return {
        "member_count": len(rows),
        "advancing_count": len(advancing),
        "declining_count": len(declining),
        "breadth_ratio": len(advancing) / len(rows) if rows else 0.0,
        "leaders": leaders,
    }


def build_market_sentiment(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate normalized full-market flags into an end-of-day sentiment view."""
    items = [dict(item) for item in rows if isinstance(item, dict)]
    limit_up = [item for item in items if bool(item.get("is_limit_up"))]
    failed_limit = [
        item
        for item in items
        if bool(item.get("hit_limit_up")) and not bool(item.get("is_limit_up"))
    ]
    limit_down = [item for item in items if bool(item.get("is_limit_down"))]
    previous_limit_up = [item for item in items if bool(item.get("prior_limit_up"))]

    ladder: dict[str, list[str]] = {}
    theme_counts: dict[str, int] = {}
    for item in items:
        boards = int(_number(item.get("consecutive_boards")))
        if boards > 1:
            label = f"{item.get('name', '')}({item.get('code', '')})"
            ladder.setdefault(str(boards), []).append(label)
        theme = str(item.get("reason_theme") or "").strip()
        if theme:
            theme_counts[theme] = theme_counts.get(theme, 0) + 1

    board_ladder = dict(
        sorted(ladder.items(), key=lambda item: int(item[0]), reverse=True)
    )
    reason_themes = [
        {"theme": theme, "count": count}
        for theme, count in sorted(theme_counts.items(), key=lambda item: (-item[1], item[0]))
    ]
    return {
        "sample_count": len(items),
        "limit_up_count": len(limit_up),
        "failed_limit_count": len(failed_limit),
        "limit_down_count": len(limit_down),
        "previous_limit_up_count": len(previous_limit_up),
        "limit_up": limit_up,
        "failed_limit": failed_limit,
        "limit_down": limit_down,
        "previous_limit_up": previous_limit_up,
        "board_ladder": board_ladder,
        "reason_themes": reason_themes,
    }
