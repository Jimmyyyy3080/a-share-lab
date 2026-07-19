"""Controlled policy and overseas theme mapping for Research Pro."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _text(value: Any) -> str:
    return str(value or "").strip()


def _number(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _event_group(event_type: str) -> tuple[str, str]:
    lowered = event_type.lower()
    if "overseas" in lowered:
        return "overseas_mappings", "overseas"
    return "policy_mappings", "policy"


def load_theme_mappings(path: str | Path | None = None) -> dict[str, Any]:
    if path is None:
        from qq_bot.config import RESEARCH_THEME_MAPPINGS_PATH

        path = RESEARCH_THEME_MAPPINGS_PATH
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "policy_mappings": [], "overseas_mappings": []}


def _theme_names(mapping: dict[str, Any]) -> list[str]:
    names: list[str] = []
    themes = mapping.get("themes") if isinstance(mapping.get("themes"), list) else []
    for theme in themes:
        if not isinstance(theme, dict):
            continue
        name = _text(theme.get("name"))
        if name:
            names.append(name)
        aliases = theme.get("aliases") if isinstance(theme.get("aliases"), list) else []
        names.extend(_text(alias) for alias in aliases if _text(alias))
    return names


def match_theme_mappings(event: dict[str, Any], mappings: dict[str, Any]) -> list[dict[str, Any]]:
    event_type = _text(event.get("type") or event.get("category"))
    group, mapping_type = _event_group(event_type)
    text = " ".join(
        _text(event.get(key))
        for key in ("title", "summary", "source", "source_family")
        if _text(event.get(key))
    )
    if not text:
        return []

    results: list[dict[str, Any]] = []
    for mapping in mappings.get(group) or []:
        if not isinstance(mapping, dict):
            continue
        keywords = [_text(value) for value in mapping.get("keywords") or [] if _text(value)]
        theme_terms = _theme_names(mapping)
        keyword_hit = any(keyword.casefold() in text.casefold() for keyword in keywords)
        theme_hit = any(term.casefold() in text.casefold() for term in theme_terms)
        if not keyword_hit and not theme_hit:
            continue
        theme_names = [
            _text(theme.get("name"))
            for theme in mapping.get("themes") or []
            if isinstance(theme, dict) and _text(theme.get("name"))
        ]
        results.append(
            {
                "mapping_id": _text(mapping.get("id")),
                "mapping_type": mapping_type,
                "date": _text(event.get("date") or event.get("publish_date")),
                "source": _text(event.get("source") or event.get("source_family")),
                "related_themes": theme_names,
                "confidence": _text(mapping.get("confidence") or "medium"),
                "match_status": "ambiguous" if len(theme_names) > 1 else "matched",
            }
        )
    return results


def confirm_mapped_theme(
    mapping: dict[str, Any],
    sector_context: dict[str, Any],
    capital_timeline: dict[str, Any] | None = None,
) -> dict[str, Any]:
    related = [_text(value) for value in mapping.get("related_themes") or [] if _text(value)]
    if not related:
        return {"status": "rejected", "explanation": "映射没有落到明确 A 股主题，暂不采用。"}

    primary = sector_context.get("primary") if isinstance(sector_context.get("primary"), dict) else sector_context
    primary = primary if isinstance(primary, dict) else {}
    sector_name = _text(primary.get("name") or primary.get("sector"))
    theme_matched = bool(sector_name and any(theme in sector_name or sector_name in theme for theme in related))
    change_pct = _number(primary.get("change_pct"))
    up_count = _number(primary.get("up_count"))
    sector_confirmed = theme_matched and (
        (change_pct is not None and change_pct >= 1.5)
        or (up_count is not None and up_count >= 30)
    )

    continuity = (
        capital_timeline.get("continuity")
        if isinstance(capital_timeline, dict) and isinstance(capital_timeline.get("continuity"), dict)
        else {}
    )
    capital_label = _text(continuity.get("label"))
    capital_confirmed = capital_label in {"continuous_inflow", "rebound"}

    if sector_confirmed or capital_confirmed:
        reasons: list[str] = []
        if sector_confirmed:
            reasons.append("A 股方向已有涨幅或扩散确认")
        if capital_confirmed:
            reasons.append("资金连续性有确认")
        return {"status": "confirmed", "explanation": "，".join(reasons)}
    return {
        "status": "watch_only",
        "explanation": "仅有政策/海外事件映射，本地题材涨幅、扩散或资金尚未确认。",
    }
