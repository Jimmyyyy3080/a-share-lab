"""Catalyst evidence normalization for Research Pro."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from qq_bot.research_pro.theme_mapping import confirm_mapped_theme, load_theme_mappings, match_theme_mappings


TYPE_MAP = {
    "policy": "policy_catalyst",
    "policy_catalyst": "policy_catalyst",
    "overseas": "overseas_mapping",
    "overseas_mapping": "overseas_mapping",
    "industry": "industry_news",
    "industry_news": "industry_news",
    "news": "industry_news",
    "announcement": "company_announcement",
    "company_announcement": "company_announcement",
    "report": "earnings_expectation",
    "research_report": "earnings_expectation",
    "earnings": "earnings_expectation",
    "earnings_expectation": "earnings_expectation",
    "capital_rotation": "capital_rotation",
    "technical_rebound": "technical_rebound",
}

LABELS = {
    "policy_catalyst": "政策催化",
    "overseas_mapping": "海外映射",
    "industry_news": "行业消息",
    "company_announcement": "公司公告",
    "earnings_expectation": "业绩预期",
    "capital_rotation": "资金轮动",
    "technical_rebound": "技术反弹",
}

EMOJIS = {
    "policy_catalyst": "🏛️",
    "overseas_mapping": "🌐",
    "industry_news": "📰",
    "company_announcement": "📌",
    "earnings_expectation": "🧾",
    "capital_rotation": "🔥",
    "technical_rebound": "📈",
}

POLICY_KEYWORDS = ("国务院", "发改委", "工信部", "财政部", "证监会", "政策", "方案", "规划", "通知")
OVERSEAS_KEYWORDS = ("英伟达", "特斯拉", "台积电", "ASML", "美股", "纳斯达克", "海外", "外盘")


def _date(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    candidate = text[:10]
    try:
        datetime.strptime(candidate, "%Y-%m-%d")
    except ValueError:
        return ""
    return candidate


def _text(value: Any) -> str:
    return str(value or "").strip()


def _number(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _yi(value: Any) -> str:
    number = _number(value)
    if number is None:
        return "未核验"
    return f"{number / 100000000:.2f} 亿"


def _pct(value: Any) -> str:
    number = _number(value)
    if number is None:
        return "未核验"
    return f"{number:+.2f}%"


def _type(raw_type: Any, title: str) -> str:
    text = _text(raw_type).lower()
    mapped = TYPE_MAP.get(text)
    if mapped:
        return mapped
    if any(keyword.casefold() in title.casefold() for keyword in POLICY_KEYWORDS):
        return "policy_catalyst"
    if any(keyword.casefold() in title.casefold() for keyword in OVERSEAS_KEYWORDS):
        return "overseas_mapping"
    return "industry_news"


def normalize_catalyst_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    catalysts: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for row in records:
        if not isinstance(row, dict):
            continue
        date = _date(row.get("date") or row.get("publish_date") or row.get("trade_date") or row.get("as_of"))
        if not date:
            continue
        summary = _text(row.get("summary") or row.get("title") or row.get("reason"))
        title = _text(row.get("title") or summary)
        if not summary:
            continue
        type_ = _type(row.get("type") or row.get("category"), f"{title} {summary}")
        source_family = _text(row.get("source_family") or row.get("source") or row.get("domain"))
        evidence_status = _text(row.get("evidence_status") or "verified")
        confidence = _text(row.get("confidence") or "high")
        if not source_family:
            source_family = "unknown"
            evidence_status = "source_missing"
            confidence = "low"
        key = (date, type_, summary)
        if key in seen:
            continue
        seen.add(key)
        catalysts.append(
            {
                "date": date,
                "type": type_,
                "label": LABELS.get(type_, "催化证据"),
                "emoji": EMOJIS.get(type_, "📌"),
                "title": title or summary,
                "summary": summary,
                "source_family": source_family,
                "evidence_status": evidence_status,
                "confidence": confidence if confidence in {"high", "medium", "low"} else "medium",
                "related_themes": row.get("related_themes") if isinstance(row.get("related_themes"), list) else [],
                "related_stocks": row.get("related_stocks") if isinstance(row.get("related_stocks"), list) else [],
            }
        )
    return catalysts


def _records(value: object) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [dict(item) for item in value if isinstance(item, dict)]
    return []


def _report_summary(row: dict[str, Any]) -> str:
    parts = [_text(row.get("organization") or row.get("org")), _text(row.get("rating") or row.get("recommendation"))]
    title = _text(row.get("title") or row.get("summary"))
    if title:
        parts.append(title)
    return "，".join(part for part in parts if part)


def _capital_summary(pack: dict[str, Any]) -> tuple[str, str]:
    timeline = pack.get("capital_timeline") if isinstance(pack.get("capital_timeline"), dict) else {}
    continuity = timeline.get("continuity") if isinstance(timeline.get("continuity"), dict) else {}
    explanation = _text(continuity.get("explanation"))
    latest = timeline.get("latest") if isinstance(timeline.get("latest"), dict) else {}
    date = _date(latest.get("date"))
    if explanation and date:
        return date, explanation
    periods = (pack.get("capital_flow") or {}).get("periods") if isinstance(pack.get("capital_flow"), dict) else {}
    if not isinstance(periods, dict):
        return "", ""
    pieces: list[str] = []
    for key, label in (("1d", "1 日"), ("3d", "3 日"), ("5d", "5 日"), ("10d", "10 日")):
        value = _number(periods.get(key))
        if value is None:
            continue
        direction = "净流入" if value >= 0 else "净流出"
        pieces.append(f"{label}主力{direction} {_yi(abs(value))}")
    date = _date((pack.get("quote") or {}).get("quote_time")) if isinstance(pack.get("quote"), dict) else ""
    return date, "，".join(pieces)


def _technical_summary(pack: dict[str, Any]) -> tuple[str, str]:
    quote = pack.get("quote") if isinstance(pack.get("quote"), dict) else {}
    technical = pack.get("daily_technical") if isinstance(pack.get("daily_technical"), dict) else {}
    pieces: list[str] = []
    change = _number(quote.get("change_pct"))
    if change is not None and change < 0:
        return "", ""
    if change is not None and change > 0:
        pieces.append(f"日内涨跌幅 {_pct(change)}")
    r5 = technical.get("r5") if technical.get("r5") is not None else technical.get("return_5d")
    r5_value = _number(r5)
    if r5_value is not None and r5_value > 0:
        pieces.append(f"近 5 日表现 {_pct(r5_value)}")
    ma5 = _number(technical.get("ma5"))
    ma20 = _number(technical.get("ma20"))
    if ma5 is not None and ma20 is not None and ma5 >= ma20:
        pieces.append("短期均线强于中期均线")
    date = _date(quote.get("quote_time"))
    return date, "，".join(pieces)


def _apply_theme_mapping_guards(items: list[dict[str, Any]], pack: dict[str, Any]) -> list[dict[str, Any]]:
    mappings = pack.get("theme_mappings") if isinstance(pack.get("theme_mappings"), dict) else load_theme_mappings()
    guarded: list[dict[str, Any]] = []
    sector_context = pack.get("sector_context") if isinstance(pack.get("sector_context"), dict) else {}
    capital_timeline = pack.get("capital_timeline") if isinstance(pack.get("capital_timeline"), dict) else None
    for item in items:
        if item.get("type") not in {"policy_catalyst", "overseas_mapping"}:
            guarded.append(item)
            continue
        matches = match_theme_mappings(item, mappings)
        if not matches:
            updated = dict(item)
            updated["mapping_status"] = "watch_only"
            updated["mapping_explanation"] = "未匹配到本地 A 股主题映射，先作为观察信息。"
            updated["confidence"] = "low"
            updated["evidence_status"] = "watch_only"
            guarded.append(updated)
            continue
        mapping = matches[0]
        confirmation = confirm_mapped_theme(mapping, sector_context, capital_timeline)
        updated = dict(item)
        updated["mapping_id"] = mapping.get("mapping_id")
        updated["mapping_status"] = confirmation.get("status")
        updated["mapping_explanation"] = confirmation.get("explanation")
        updated["related_themes"] = mapping.get("related_themes") or []
        if confirmation.get("status") == "confirmed":
            updated["confidence"] = "high"
            updated["evidence_status"] = "verified"
        elif confirmation.get("status") == "watch_only":
            updated["confidence"] = "low"
            updated["evidence_status"] = "watch_only"
        else:
            updated["confidence"] = "low"
            updated["evidence_status"] = "rejected"
        guarded.append(updated)
    return guarded


def build_catalyst_pack(pack: dict[str, Any]) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    for row in _records(pack.get("announcements")):
        records.append(
            {
                "date": row.get("date") or row.get("publish_date"),
                "type": "announcement",
                "summary": row.get("title") or row.get("summary"),
                "source_family": row.get("source_family") or row.get("source") or "announcement",
            }
        )
    for row in _records(pack.get("reports")):
        records.append(
            {
                "date": row.get("publish_date") or row.get("date"),
                "type": "report",
                "summary": _report_summary(row),
                "source_family": row.get("source_family") or row.get("source") or "research_report",
                "confidence": "medium",
            }
        )
    for row in _records(pack.get("sector_news")) + _records(pack.get("catalysts")):
        records.append(row)
    capital_date, capital_summary = _capital_summary(pack)
    if capital_summary:
        records.append(
            {
                "date": capital_date,
                "type": "capital_rotation",
                "summary": capital_summary,
                "source_family": "capital_flow",
                "confidence": "high",
            }
        )
    technical_date, technical_summary = _technical_summary(pack)
    if technical_summary:
        records.append(
            {
                "date": technical_date,
                "type": "technical_rebound",
                "summary": technical_summary,
                "source_family": "daily_technical",
                "confidence": "medium",
            }
        )
    items = _apply_theme_mapping_guards(normalize_catalyst_records(records), pack)
    return {
        "items": items[:8],
        "verified_count": sum(1 for item in items if item.get("evidence_status") == "verified"),
        "types": sorted({str(item.get("type")) for item in items}),
    }
