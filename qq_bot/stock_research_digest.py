"""Normalize stock research evidence into stable, user-facing facts."""

from __future__ import annotations

from typing import Any


DOMAIN_TO_TOOL = {
    "realtime": "realtime_quote",
    "technical": "stock_research_snapshot",
    "capital_flow": "stock_capital_flow",
    "industry": "stock_industry",
    "financials": "stock_financials",
    "announcements": "stock_announcements",
    "reports": "stock_reports",
}


def _observation_map(evidence: dict[str, Any]) -> dict[str, dict[str, Any]]:
    observations: dict[str, dict[str, Any]] = {}
    for item in evidence.get("observations") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("tool_name") or "")
        data = item.get("data")
        if name and isinstance(data, dict):
            observations[name] = data
    return observations


def _records(data: dict[str, Any]) -> list[dict[str, Any]]:
    values = data.get("records") or []
    return [dict(item) for item in values if isinstance(item, dict)] if isinstance(values, list) else []


def _first_quote(data: dict[str, Any], target: str) -> dict[str, Any]:
    quotes = data.get("quotes") or {}
    if not isinstance(quotes, dict):
        return {}
    value = quotes.get(target)
    if isinstance(value, dict):
        return dict(value)
    return dict(next((item for item in quotes.values() if isinstance(item, dict)), {}))


def _capital_facts(data: dict[str, Any]) -> dict[str, Any]:
    daily = sorted(
        (
            item
            for item in _records(data)
            if item.get("record_type") == "daily_fund_flow"
            and item.get("date")
            and item.get("main_net_yuan") is not None
        ),
        key=lambda item: str(item["date"]),
        reverse=True,
    )
    if not daily:
        return {}
    result: dict[str, Any] = {"latest_date": str(daily[0]["date"])}
    for sessions in (1, 3, 5, 10):
        if len(daily) < sessions:
            result[f"main_net_{sessions}d_yuan"] = None
            continue
        result[f"main_net_{sessions}d_yuan"] = sum(
            float(item["main_net_yuan"]) for item in daily[:sessions]
        )
    margin = sorted(
        (item for item in _records(data) if item.get("record_type") == "margin_detail" and item.get("date")),
        key=lambda item: str(item["date"]),
        reverse=True,
    )
    if margin:
        result["latest_margin"] = margin[0]
    return result


def _industry_facts(data: dict[str, Any]) -> dict[str, Any]:
    memberships: list[dict[str, Any]] = []
    rankings: list[dict[str, Any]] = []
    for item in _records(data):
        if item.get("record_type") == "stock_membership":
            memberships.extend(
                dict(board) for board in item.get("boards") or [] if isinstance(board, dict) and board.get("name")
            )
        elif item.get("record_type") == "industry_ranking":
            rankings.append(item)
    if not memberships and not rankings:
        return {}
    return {"memberships": memberships, "rankings": rankings[:20]}


def _financial_facts(data: dict[str, Any]) -> dict[str, Any]:
    rows = sorted(
        _records(data),
        key=lambda item: str(item.get("report_period") or ""),
        reverse=True,
    )
    return rows[0] if rows else {}


def _recent_records(data: dict[str, Any], *, date_keys: tuple[str, ...], limit: int = 5) -> list[dict[str, Any]]:
    rows = _records(data)

    def sort_key(item: dict[str, Any]) -> str:
        return next((str(item.get(key) or "") for key in date_keys if item.get(key)), "")

    return sorted(rows, key=sort_key, reverse=True)[:limit]


def _technical_facts(data: dict[str, Any]) -> dict[str, Any]:
    factors = data.get("factors") or {}
    if not isinstance(factors, dict):
        return {}
    result: dict[str, Any] = {}
    for section in ("technical", "akquant", "professional", "chan", "stock"):
        values = factors.get(section)
        if isinstance(values, dict):
            for key, value in values.items():
                if value is not None and key not in result:
                    result[key] = value
    return result


def build_stock_research_digest(evidence: dict[str, Any]) -> dict[str, Any]:
    """Build a compact digest without coercing missing evidence to zero."""

    observations = _observation_map(evidence)
    target = str(evidence.get("target") or "")
    resolved = evidence.get("resolved_target") or {}
    realtime = _first_quote(observations.get("realtime_quote", {}), target)
    snapshot = observations.get("stock_research_snapshot", {})
    profile = snapshot.get("profile") if isinstance(snapshot.get("profile"), dict) else {}
    identity = {
        "code": target,
        "name": str(
            (resolved.get("name") if isinstance(resolved, dict) else "")
            or realtime.get("name")
            or profile.get("name")
            or target
        ),
    }
    digest = {
        "identity": identity,
        "realtime": realtime,
        "technical": _technical_facts(snapshot),
        "capital_flow": _capital_facts(observations.get("stock_capital_flow", {})),
        "industry": _industry_facts(observations.get("stock_industry", {})),
        "financials": _financial_facts(observations.get("stock_financials", {})),
        "announcements": _recent_records(
            observations.get("stock_announcements", {}), date_keys=("date", "publish_date"), limit=5
        ),
        "reports": _recent_records(
            observations.get("stock_reports", {}), date_keys=("publish_date", "date"), limit=5
        ),
    }
    digest["missing_domains"] = [
        domain for domain, tool in DOMAIN_TO_TOOL.items() if not digest.get(domain) or tool not in observations
    ]
    digest["as_of"] = {
        "quote_time": str(realtime.get("latest_quote_time") or ""),
        "daily_date": str(profile.get("latest_trade_date") or evidence.get("latest_trade_date") or ""),
    }
    return digest
