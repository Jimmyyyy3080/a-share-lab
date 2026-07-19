"""Catalyst conviction scoring for Research Pro."""

from __future__ import annotations

from typing import Any


EXTERNAL_TYPES = {
    "policy_catalyst",
    "overseas_mapping",
    "industry_news",
    "company_announcement",
    "earnings_expectation",
}

SUPPORT_TYPES = {"capital_rotation", "technical_rebound"}

MISSING_LABELS = {
    "policy_catalyst": "政策催化",
    "overseas_mapping": "海外映射",
    "industry_news": "行业消息",
    "company_announcement": "公司公告",
    "earnings_expectation": "业绩预期",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _item_label(item: dict[str, Any]) -> str:
    return _text(item.get("label")) or MISSING_LABELS.get(_text(item.get("type")), "催化证据")


def _driver(item: dict[str, Any]) -> dict[str, str]:
    return {
        "label": _item_label(item),
        "summary": _text(item.get("summary") or item.get("title")),
        "type": _text(item.get("type")),
        "confidence": _text(item.get("confidence") or "medium"),
        "evidence_status": _text(item.get("evidence_status") or "verified"),
    }


def _driver_points(item: dict[str, Any]) -> int:
    confidence = _text(item.get("confidence") or "medium")
    type_ = _text(item.get("type"))
    points = 27 if type_ in EXTERNAL_TYPES else 30
    if confidence == "high":
        points += 18
    elif confidence == "medium":
        points += 10
    else:
        points += 4
    return points


def _level(score: int) -> str:
    if score >= 70:
        return "strong"
    if score >= 45:
        return "medium"
    if score > 0:
        return "weak"
    return "none"


def _summary(
    level: str,
    verified_drivers: list[dict[str, str]],
    watch_only_drivers: list[dict[str, str]],
) -> str:
    if verified_drivers:
        labels = "、".join(dict.fromkeys(item["label"] for item in verified_drivers))
        detail = verified_drivers[0].get("summary") or labels
        if any(item.get("type") in EXTERNAL_TYPES for item in verified_drivers):
            return f"{labels}已有可核验证据，核心线索是{detail}，催化强度为{level}。"
        return f"未见可核验外部事件，当前主要由{labels}驱动，核心线索是{detail}，持续性要看资金和价格确认。"
    if watch_only_drivers:
        labels = "、".join(dict.fromkeys(item["label"] for item in watch_only_drivers))
        return f"{labels}还停留在观察线索，尚不能当成已验证催化。"
    return "未见可核验外部事件，当前更偏资金轮动或技术修复，持续性需要继续验证。"


def build_catalyst_conviction(catalyst_pack: dict[str, Any]) -> dict[str, Any]:
    """Build a compact catalyst conviction layer from normalized catalyst items."""

    items = catalyst_pack.get("items") if isinstance(catalyst_pack.get("items"), list) else []
    verified: list[dict[str, str]] = []
    watch_only: list[dict[str, str]] = []
    raw_verified: list[dict[str, Any]] = []
    present_types: set[str] = set()

    for item in items:
        if not isinstance(item, dict):
            continue
        type_ = _text(item.get("type"))
        status = _text(item.get("evidence_status") or "verified")
        present_types.add(type_)
        if status == "verified":
            verified.append(_driver(item))
            raw_verified.append(item)
        elif status in {"watch_only", "source_missing", "rejected"}:
            watch_only.append(_driver(item))

    points_by_type: dict[str, int] = {}
    for item in raw_verified:
        type_ = _text(item.get("type")) or "unknown"
        points_by_type[type_] = max(points_by_type.get(type_, 0), _driver_points(item))
    score = min(100, sum(points_by_type.values()) + min(len(watch_only), 3) * 6)
    if raw_verified and all(_text(item.get("type")) in SUPPORT_TYPES for item in raw_verified):
        score = min(score, 58)
    if not raw_verified and watch_only:
        score = min(score, 28)
    level = _level(score)
    dominant = verified[0]["label"] if verified else watch_only[0]["label"] if watch_only else ""
    missing = [
        label
        for type_, label in MISSING_LABELS.items()
        if type_ not in present_types
    ]
    confidence = "high" if level == "strong" else "medium" if level == "medium" else "low"
    return {
        "score": score,
        "level": level,
        "verified_drivers": verified,
        "watch_only_drivers": watch_only,
        "missing_drivers": missing,
        "dominant_driver": dominant,
        "summary": _summary(level, verified, watch_only),
        "confidence": confidence,
    }
