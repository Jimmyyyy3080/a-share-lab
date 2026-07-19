"""Tool planning for structured QQ agent queries."""

from __future__ import annotations

from typing import Any


KNOWN_TOOLS = {
    "data_trust",
    "stock_profile",
    "stock_deep_factors",
    "stock_research_snapshot",
    "market_status",
    "sector_topic",
    "watch_pool",
    "daily_report",
    "realtime_quote",
    "order_book",
    "stock_announcements",
    "stock_financials",
    "stock_capital_flow",
    "stock_industry",
    "stock_reports",
    "stock_events",
    "stock_news",
    "stock_dragon_tiger_detail",
    "global_news",
    "sector_realtime_snapshot",
    "sector_news_context",
    "sector_flow",
    "northbound_flow",
    "dragon_tiger",
    "strong_stocks",
    "market_sentiment",
    "limit_up_sentiment",
    "market_heat",
    "investor_interaction",
    "concept_hit",
    "market_attention_context",
}

FACET_TOOLS = {
    "announcements": "stock_announcements",
    "financials": "stock_financials",
    "capital_flow": "stock_capital_flow",
    "industry": "stock_industry",
    "reports": "stock_reports",
    "events": "stock_events",
    "news": "stock_news",
    "dragon_tiger_detail": "stock_dragon_tiger_detail",
}

INTENT_TOOLS = {
    "stock_deep_analysis": [
        "data_trust",
        "realtime_quote",
        "stock_research_snapshot",
        "stock_announcements",
        "stock_financials",
        "stock_capital_flow",
        "stock_industry",
        "stock_reports",
        "stock_news",
        "stock_events",
    ],
    "sector_topic": ["data_trust", "sector_topic"],
    "market_status": ["data_trust", "market_status"],
    "watch_pool": ["data_trust", "watch_pool"],
    "compare": ["data_trust", "stock_profile", "stock_deep_factors"],
    "help": ["data_trust"],
    "realtime_quote": ["realtime_quote"],
    "order_book": ["order_book"],
    "sector_move_reason": ["data_trust", "sector_realtime_snapshot", "sector_topic", "sector_flow"],
    "close_review": [
        "data_trust",
        "market_status",
        "market_sentiment",
        "limit_up_sentiment",
        "northbound_flow",
        "dragon_tiger",
        "strong_stocks",
    ],
}


EXTERNAL_TOOLS = set(FACET_TOOLS.values()) | {
    "sector_realtime_snapshot",
    "sector_news_context",
    "sector_flow",
    "northbound_flow",
    "dragon_tiger",
    "stock_dragon_tiger_detail",
    "strong_stocks",
    "stock_news",
    "stock_events",
    "global_news",
    "limit_up_sentiment",
    "market_heat",
    "investor_interaction",
    "concept_hit",
    "market_attention_context",
}


def build_tool_plan(query: dict[str, Any], *, max_external_calls: int = 5) -> dict[str, Any]:
    intent = str(query.get("intent") or "help")
    requested = query.get("required_tools") or []
    defaults = INTENT_TOOLS.get(intent, ["data_trust"])
    required = [tool for tool in (requested or defaults) if tool in KNOWN_TOOLS]
    optional: list[str] = []
    if intent == "sector_move_reason":
        if "sector_flow" not in required:
            required.append("sector_flow")
        if "sector_news_context" not in required:
            optional.append("sector_news_context")
    for facet in query.get("facets") or []:
        tool = FACET_TOOLS.get(str(facet))
        if tool and tool not in required and tool not in optional:
            optional.append(tool)
    for tool in query.get("optional_tools") or []:
        if tool in KNOWN_TOOLS and tool not in required and tool not in optional:
            optional.append(tool)
    if intent not in {"realtime_quote", "order_book"} and "data_trust" not in required:
        required.insert(0, "data_trust")
    if not required:
        required = ["realtime_quote"] if intent == "realtime_quote" else ["order_book"] if intent == "order_book" else ["data_trust"]
    budget = max(0, int(max_external_calls))
    required_external = sum(tool in EXTERNAL_TOOLS for tool in required)
    optional_budget = max(0, budget - required_external)
    selected_optional: list[str] = []
    dropped_optional: list[str] = []
    for tool in optional:
        if tool not in EXTERNAL_TOOLS or sum(item in EXTERNAL_TOOLS for item in selected_optional) < optional_budget:
            selected_optional.append(tool)
        else:
            dropped_optional.append(tool)
    tools = list(dict.fromkeys(required + selected_optional))
    external_count = sum(tool in EXTERNAL_TOOLS for tool in tools)
    timeout_seconds = min(20.0, 3.0 + external_count * 4.0 + max(0, len(tools) - external_count - 1) * 0.5)
    return {
        "required_tools": required,
        "optional_tools": selected_optional,
        "tools": tools,
        "dropped_optional": dropped_optional,
        "external_call_count": external_count,
        "max_external_calls": budget,
        "timeout_seconds": timeout_seconds,
    }


def plan_tools(query: dict[str, Any]) -> list[str]:
    budget = int(query.get("max_external_calls", 5) or 5)
    return list(build_tool_plan(query, max_external_calls=budget)["tools"])


def validate_additional_tool_requests(
    requests: list[dict[str, Any]] | Any,
    *,
    used_calls: int,
    max_calls: int,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Validate model-requested follow-up tools against allowlist and total budget."""
    accepted: list[dict[str, str]] = []
    rejected: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    remaining = max(0, int(max_calls) - max(0, int(used_calls)))
    items = requests if isinstance(requests, list) else []
    for raw in items:
        if not isinstance(raw, dict):
            rejected.append({"tool": "", "target": "", "reason": "invalid_request"})
            continue
        tool = str(raw.get("tool") or "").strip()[:80]
        target = str(raw.get("target") or "").strip()[:120]
        requested_reason = str(raw.get("reason") or "").strip()[:240]
        key = (tool, target)
        if tool not in KNOWN_TOOLS:
            rejected.append({"tool": tool, "target": target, "reason": "unknown_tool"})
            continue
        if key in seen:
            rejected.append({"tool": tool, "target": target, "reason": "duplicate"})
            continue
        seen.add(key)
        if len(accepted) >= remaining:
            rejected.append({"tool": tool, "target": target, "reason": "budget_exhausted"})
            continue
        accepted.append({"tool": tool, "target": target, "reason": requested_reason})
    return accepted, rejected
