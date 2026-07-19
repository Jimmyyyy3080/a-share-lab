"""Bounded evidence enrichment for QQ intraday sector alerts."""

from __future__ import annotations

from typing import Any


_THEME_HINTS = (
    "概念",
    "主题",
    "机器人",
    "人工智能",
    "低空经济",
    "国企改革",
    "培育钻石",
)


def _classification(event: dict[str, Any], sector_name: str) -> str:
    evidence = event.get("evidence") or {}
    explicit = str(
        event.get("classification")
        or evidence.get("classification")
        or evidence.get("sector_kind")
        or ""
    ).lower()
    if explicit in {"theme", "concept"} or event.get("event_type") == "concept_lift":
        return "theme"
    if explicit == "industry":
        return "industry"
    return "theme" if any(hint in sector_name for hint in _THEME_HINTS) else "industry"


def _records(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    candidates = data.get("records") or data.get("items") or data.get("rows") or []
    return [dict(item) for item in candidates if isinstance(item, dict)]


def _sector_flow(result: Any, sector_name: str) -> dict[str, Any]:
    if str(getattr(result, "status", "")) not in {"ok", "degraded"}:
        return {}
    data = getattr(result, "data", {}) or {}
    rows = _records(data)
    selected = next(
        (
            row
            for row in rows
            if str(row.get("sector") or row.get("name") or row.get("板块名称") or "").strip()
            == sector_name
        ),
        rows[0] if rows else data if isinstance(data, dict) else {},
    )
    if not isinstance(selected, dict):
        return {}
    main_net = selected.get("main_net_yuan")
    if main_net is None:
        main_net = selected.get("main_flow_yuan")
    if main_net is None and selected.get("main_flow_1d_yi") is not None:
        main_net = float(selected["main_flow_1d_yi"]) * 100_000_000
    if main_net is None:
        return {}
    return {
        "main_net_yuan": float(main_net),
        "as_of": str(
            selected.get("as_of")
            or getattr(result, "latest_trade_date", "")
            or ""
        ),
    }


def _resolve_leader(value: Any, security_master: Any) -> tuple[str, str]:
    if isinstance(value, dict):
        code = str(value.get("code") or "").strip()
        name = str(value.get("name") or code).strip()
        return code, name
    raw = str(value or "").strip()
    resolution = security_master.resolve(raw)
    record = getattr(resolution, "record", None)
    if getattr(resolution, "status", "") == "resolved" and record is not None:
        return str(record.code), str(record.name)
    return (raw, raw) if raw.isdigit() and len(raw) == 6 else ("", raw)


def _quote_leaders(values: list[Any], registry: Any, security_master: Any) -> list[dict[str, Any]]:
    leaders: list[dict[str, Any]] = []
    seen: set[str] = set()
    for value in values:
        code, name = _resolve_leader(value, security_master)
        key = code or name
        if not key or key in seen:
            continue
        seen.add(key)
        row: dict[str, Any] = {"code": code, "name": name}
        if code:
            result = registry.run("realtime_quote", code)
            quotes = (getattr(result, "data", {}) or {}).get("quotes") or {}
            quote = quotes.get(code) if isinstance(quotes, dict) else None
            if isinstance(quote, dict) and not quote.get("stale"):
                row = {
                    "code": code,
                    "name": str(quote.get("name") or name),
                    "change_pct": quote.get("change_pct"),
                    "amount_yuan": quote.get("amount_yuan"),
                }
        leaders.append(row)
        if len(leaders) >= 3:
            break
    return leaders


def _catalysts(result: Any) -> list[str]:
    if str(getattr(result, "status", "")) not in {"ok", "degraded"}:
        return []
    items = _records(getattr(result, "data", {}) or {})
    titles: list[str] = []
    for item in items:
        title = str(item.get("title") or item.get("headline") or "").strip()
        if title and title not in titles:
            titles.append(title)
        if len(titles) >= 3:
            break
    return titles


def enrich_sector_event(
    event: dict[str, Any],
    *,
    registry: Any,
    security_master: Any,
) -> dict[str, Any]:
    """Add normalized, bounded market evidence without changing detector facts."""
    sector_name = str(event.get("sector_name") or event.get("target") or "板块").strip()
    evidence = dict(event.get("evidence") or {})
    flow_result = registry.run("sector_flow", sector_name)
    news_result = registry.run("sector_news_context", sector_name)
    flow = _sector_flow(flow_result, sector_name)
    catalysts = _catalysts(news_result)
    leaders = _quote_leaders(
        list(evidence.get("lead_stocks") or evidence.get("lead_names") or []),
        registry,
        security_master,
    )
    missing: list[str] = []
    if not flow:
        missing.append("sector_flow")
    if not catalysts:
        missing.append("sector_news_context")
    classification = _classification(event, sector_name)
    return {
        **event,
        "target": sector_name,
        "sector_name": sector_name,
        "classification": classification,
        "sector_flow": flow,
        "leaders": leaders,
        "catalysts": catalysts,
        "missing_domains": missing,
        "evidence": {
            **evidence,
            "sector_kind": classification,
            "main_flow_1d_yi": (
                float(flow["main_net_yuan"]) / 100_000_000 if flow else None
            ),
            "leaders": leaders,
            "catalysts": catalysts,
            "missing_domains": missing,
        },
    }


def reason_sector_event(event: dict[str, Any], *, provider: Any) -> dict[str, Any]:
    """Attach optional DeepSeek interpretation while keeping detector facts immutable."""
    from qq_bot.claim_verifier import verify_research_result
    from qq_bot.research_reasoner import ResearchReasoner

    sector_alert = {
        "target": event.get("target"),
        "classification": event.get("classification"),
        "evidence": event.get("evidence") or {},
        "leaders": event.get("leaders") or [],
        "catalysts": event.get("catalysts") or [],
        "sector_flow": event.get("sector_flow") or {},
        "industries": event.get("industries") or [],
        "themes": event.get("themes") or [],
    }
    evidence = {
        "question": "生成盘中板块异动研究简报",
        "intent": "sector_intraday_alert",
        "target": str(event.get("target") or ""),
        "sector_alert": sector_alert,
        "metrics": event.get("evidence") or {},
        "evidence_items": [
            {
                "evidence_id": "sector-alert",
                "observation_type": "intraday_sector_snapshot",
                "record": sector_alert,
            }
        ],
        "missing_evidence": list(event.get("missing_domains") or []),
    }
    result = ResearchReasoner(provider).reason(evidence)
    if result.get("fallback_used"):
        return event
    verified = verify_research_result(result, evidence)
    if verified.get("verification_action") == "rewrite":
        return event
    judgment = str(verified.get("summary") or "").strip()
    if not judgment:
        interpretations = verified.get("interpretations") or []
        judgment = " ".join(
            str(item.get("text") or "").strip()
            for item in interpretations
            if isinstance(item, dict) and str(item.get("text") or "").strip()
        )
    watch_points = [
        str(item).strip()
        for item in verified.get("watch_points") or []
        if str(item).strip()
    ]
    return {
        **event,
        **({"judgment": judgment} if judgment else {}),
        **({"watch_points": watch_points[:3]} if watch_points else {}),
    }
