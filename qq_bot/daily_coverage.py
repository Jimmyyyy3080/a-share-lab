"""Daily market-cache coverage contract shared by reports and QQ Q&A."""

from __future__ import annotations

from typing import Any


def coverage_threshold(
    stock_count: int,
    *,
    min_coverage_ratio: float = 0.85,
    min_coverage_count: int = 4500,
) -> int:
    stock_total = max(0, int(stock_count or 0))
    absolute = max(1, int(min_coverage_count or 1))
    if stock_total <= 0:
        return absolute
    by_ratio = max(1, int(stock_total * float(min_coverage_ratio)))
    return min(absolute, by_ratio)


def _coverage_items(profile: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for item in profile.get("coverage") or []:
        if not isinstance(item, dict):
            continue
        day = str(item.get("date") or "")[:10]
        if not day:
            continue
        items.append({"date": day, "stock_count": int(item.get("stock_count") or 0)})
    return sorted(items, key=lambda value: value["date"], reverse=True)


def _ratio(count: int, stock_count: int) -> float:
    return round((count / stock_count) if stock_count else 0.0, 6)


def _sync_counts(
    sync_status: dict[str, Any] | None,
    target_date: str,
    raw_missing_count: int,
) -> tuple[int, int, bool]:
    status = sync_status if isinstance(sync_status, dict) else {}
    sync_date = str(status.get("target_date") or "")[:10]
    matches = bool(status and target_date and sync_date == target_date)
    missing = max(0, int(raw_missing_count or 0))
    if not matches:
        return 0, missing, False
    declared_explained = max(0, int(status.get("explained_missing_count") or 0))
    declared_unexplained = max(0, int(status.get("unexplained_missing_count") or 0))
    reconciled_explained = min(missing, declared_explained)
    residual = max(0, missing - reconciled_explained - declared_unexplained)
    # Preserve the ledger's declared counts for audit visibility. Only the
    # residual calculation is capped to the physical latest-day gap.
    return declared_explained, declared_unexplained + residual, True


def build_daily_coverage_summary(
    profile: dict[str, Any],
    *,
    expected_trade_date: str = "",
    sync_status: dict[str, Any] | None = None,
    min_coverage_ratio: float = 0.85,
    min_coverage_count: int = 4500,
) -> dict[str, Any]:
    """Return one report-safe daily-cache contract.

    The newest file date can be partial during failed/unfinished syncs. This
    contract keeps that date visible while only promoting a date to trusted when
    it passes the configured coverage threshold.
    """
    if profile.get("status") == "failed" or profile.get("exists") is False:
        reason = str(profile.get("reason") or "全市场缓存不可用。")
        return {
            "status": "failed",
            "expected_trade_date": expected_trade_date,
            "latest_cache_date": "",
            "latest_cache_stock_count": 0,
            "latest_cache_coverage_ratio": 0.0,
            "latest_cache_is_partial": False,
            "trusted_effective_date": "",
            "trusted_effective_count": 0,
            "trusted_effective_ratio": 0.0,
            "coverage_threshold": max(1, int(min_coverage_count or 1)),
            "stock_count": int(profile.get("stock_count") or 0),
            "explained_missing_count": 0,
            "unexplained_missing_count": 0,
            "recommended_action": "inspect_daily_cache",
            "user_summary": reason,
        }

    stock_count = int(profile.get("stock_count") or 0)
    threshold = coverage_threshold(
        stock_count,
        min_coverage_ratio=min_coverage_ratio,
        min_coverage_count=min_coverage_count,
    )
    items = _coverage_items(profile)
    latest = items[0] if items else {}
    latest_date = str(latest.get("date") or "")
    latest_count = int(latest.get("stock_count") or 0)
    raw_latest_missing_count = max(0, stock_count - latest_count)
    explained_missing_count, unexplained_missing_count, sync_matches_latest = _sync_counts(
        sync_status,
        latest_date or expected_trade_date,
        raw_latest_missing_count,
    )
    latest_reconciled = (
        raw_latest_missing_count == 0
        or (
            sync_matches_latest
            and unexplained_missing_count == 0
            and explained_missing_count >= raw_latest_missing_count
        )
    )
    latest_partial = bool(
        latest_date
        and (
            latest_count < threshold
            or not latest_reconciled
        )
    )
    trusted = next(
        (
            item
            for item in items
            if int(item.get("stock_count") or 0) >= threshold
            and not (str(item.get("date") or "") == latest_date and latest_partial)
        ),
        {},
    )
    trusted_date = str(trusted.get("date") or "")
    trusted_count = int(trusted.get("stock_count") or 0)

    if not trusted_date:
        status = "failed"
        recommended_action = "repair_recent_daily_coverage"
        user_summary = "没有交易日达到全市场覆盖阈值，请先修复最近日线覆盖。"
    elif latest_partial and latest_date != trusted_date:
        status = "partial_latest"
        recommended_action = "repair_recent_daily_coverage"
        user_summary = (
            f"日线基础截至 {trusted_date}；最新缓存日 {latest_date} 覆盖不完整 "
            f"({latest_count}/{stock_count})，暂不作为正式日线。"
        )
    elif expected_trade_date and trusted_date < expected_trade_date:
        status = "stale"
        recommended_action = "repair_recent_daily_coverage"
        user_summary = f"日线基础截至 {trusted_date}，落后预期交易日 {expected_trade_date}。"
    elif unexplained_missing_count:
        status = "degraded"
        recommended_action = "review_unexplained_missing"
        user_summary = f"日线基础截至 {trusted_date}，仍有 {unexplained_missing_count} 个无法解释的缺口。"
    else:
        status = "fresh"
        recommended_action = "none"
        user_summary = f"日线基础截至 {trusted_date}，覆盖 {trusted_count}/{stock_count}，可用于报告和问答。"

    return {
        "status": status,
        "expected_trade_date": expected_trade_date,
        "latest_cache_date": latest_date,
        "latest_cache_stock_count": latest_count,
        "latest_cache_coverage_ratio": _ratio(latest_count, stock_count),
        "latest_cache_is_partial": latest_partial,
        "trusted_effective_date": trusted_date,
        "trusted_effective_count": trusted_count,
        "trusted_effective_ratio": _ratio(trusted_count, stock_count),
        "coverage_threshold": threshold,
        "stock_count": stock_count,
        "explained_missing_count": explained_missing_count,
        "unexplained_missing_count": unexplained_missing_count,
        "recommended_action": recommended_action,
        "user_summary": user_summary,
    }
