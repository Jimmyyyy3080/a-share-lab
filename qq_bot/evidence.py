"""Evidence pack construction for QQ bot agent workflows."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from qq_bot.data_contracts import normalize_trust_state
from qq_bot.evidence_contract import normalize_tool_results
from qq_bot.evidence_time import assess_temporal_compatibility, infer_evidence_kind
from qq_bot.intraday_evidence import build_intraday_overlay
from qq_bot.tools import ToolResult


def _as_result(value: ToolResult | dict[str, Any]) -> dict[str, Any]:
    return value.to_dict() if isinstance(value, ToolResult) else dict(value)


def _dedupe(values: Iterable[Any]) -> list[str]:
    return sorted({str(value) for value in values if value not in (None, "")})


def _float_or_zero(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _effective_as_of(result: dict[str, Any], data: dict[str, Any], record: dict[str, Any]) -> str:
    quotes = data.get("quotes") if isinstance(data, dict) else {}
    first_quote = next(iter(quotes.values()), {}) if isinstance(quotes, dict) else {}
    for value in (
        record.get("latest_quote_time"),
        record.get("as_of"),
        record.get("published_at"),
        record.get("publication_date"),
        first_quote.get("latest_quote_time") if isinstance(first_quote, dict) else "",
        data.get("latest_quote_time"),
        data.get("as_of"),
        result.get("latest_trade_date"),
    ):
        if str(value or "").strip():
            return str(value).strip()
    return ""


def build_evidence_pack(
    *,
    question: str,
    intent: str,
    target: str = "",
    tool_results: list[ToolResult | dict[str, Any]],
    required_tools: list[str] | None = None,
    entity: dict[str, Any] | None = None,
    entity_confidence: float | None = None,
) -> dict[str, Any]:
    """Merge tool results into a deterministic evidence pack."""
    results = [_as_result(result) for result in tool_results]
    required = set(required_tools or [])
    data_trust = next((result.get("data") or {} for result in results if result.get("tool_name") == "data_trust"), {})
    realtime_result = next(
        (result for result in results if result.get("tool_name") in {"realtime_quote", "order_book"}),
        {},
    )
    realtime_data = realtime_result.get("data") or {}
    snapshot_data = next(
        (result.get("data") or {} for result in results if result.get("tool_name") == "stock_research_snapshot"),
        {},
    )
    daily_basis = snapshot_data.get("daily_basis") if isinstance(snapshot_data, dict) else {}
    daily_basis = dict(daily_basis) if isinstance(daily_basis, dict) else {}
    intraday_overlay = build_intraday_overlay(realtime_data, target=target)
    data_status = str(data_trust.get("status") or realtime_data.get("status") or realtime_result.get("status") or "unknown")

    sources: list[str] = []
    latest_dates: list[str] = []
    observations: list[dict[str, Any]] = []
    evidence_items: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {}
    risks: list[str] = []
    missing: list[str] = []
    failed_tools: list[str] = []
    metric_values: dict[str, list[dict[str, Any]]] = {}

    for result in results:
        tool_name = str(result.get("tool_name") or "")
        status = str(result.get("status") or "empty")
        data = result.get("data") or {}
        sources.extend(result.get("sources") or [])
        if result.get("latest_trade_date"):
            latest_dates.append(str(result["latest_trade_date"]))
        if status not in {"ok", "degraded"}:
            if tool_name:
                failed_tools.append(tool_name)
            if tool_name in required:
                missing.append(tool_name)
            if result.get("reason"):
                risks.append(str(result["reason"]))
            continue
        observations.append({"tool_name": tool_name, "target": result.get("target", ""), "data": data})
        records = data.get("records") if isinstance(data, dict) else None
        item_records = records if isinstance(records, list) and records else [data]
        for record in item_records[:20]:
            if len(evidence_items) >= 50:
                break
            record = record if isinstance(record, dict) else {}
            evidence_kind = str(data.get("evidence_kind") or infer_evidence_kind(tool_name))
            evidence_items.append(
                {
                    "evidence_id": f"E{len(evidence_items) + 1}",
                    "tool_name": tool_name,
                    "target": str(result.get("target") or ""),
                    "source": str((result.get("sources") or [data.get("source") or ""])[0]),
                    "as_of": _effective_as_of(result, data, record),
                    "evidence_kind": evidence_kind,
                    "cache_hit": bool(data.get("cache_hit")) if isinstance(data, dict) else False,
                    "stale": bool(data.get("stale")) if isinstance(data, dict) else False,
                    "status": status,
                    "trust_state": normalize_trust_state(
                        status,
                        stale=bool(data.get("stale")) if isinstance(data, dict) else False,
                    ),
                    "fetched_at": str(
                        result.get("fetched_at")
                        or (data.get("fetched_at") if isinstance(data, dict) else "")
                        or ""
                    ),
                    "market_session": str(
                        result.get("market_session")
                        or (data.get("market_session") if isinstance(data, dict) else "")
                        or ""
                    ),
                    "freshness": str(
                        result.get("freshness")
                        or (data.get("freshness") if isinstance(data, dict) else "")
                        or "unknown"
                    ),
                    "completeness": _float_or_zero(
                        result.get("completeness")
                        or (data.get("completeness") if isinstance(data, dict) else 0.0)
                    ),
                    "fallback_used": bool(
                        result.get("fallback_used")
                        or (data.get("fallback_used") if isinstance(data, dict) else False)
                    ),
                    "record": record,
                }
            )
        if isinstance(data, dict):
            for key in ("final_score", "score", "professional_score", "change_pct", "pct_20d", "amount_yi", "regime"):
                if key in data and key not in metrics:
                    metrics[key] = data[key]
                if key in data:
                    metric_values.setdefault(key, []).append(
                        {"tool_name": tool_name, "value": data[key]}
                    )
            quotes = data.get("quotes") or {}
            first_quote = next(iter(quotes.values()), {}) if isinstance(quotes, dict) else {}
            if isinstance(first_quote, dict):
                for key in (
                    "price",
                    "change_pct",
                    "open",
                    "high",
                    "low",
                    "volume",
                    "amount",
                    "turnover_pct",
                    "pe_ttm",
                    "pb",
                    "market_cap",
                ):
                    if key in first_quote and key not in metrics:
                        metrics[key] = first_quote[key]
                if first_quote.get("source"):
                    sources.append(str(first_quote["source"]))

    if data_status in {"stale", "failed"}:
        risks.append(f"数据状态为 {data_status}，不适合输出正常分析。")
    elif data_status == "degraded":
        risks.append("数据状态为 degraded，结论需降级阅读。")

    quotes = realtime_data.get("quotes") or {}
    first_quote = next(iter(quotes.values()), {}) if isinstance(quotes, dict) else {}
    quote_time = str(first_quote.get("latest_quote_time") or realtime_data.get("latest_quote_time") or "") if isinstance(first_quote, dict) else ""
    fetch_time = str(first_quote.get("fetched_at") or realtime_data.get("fetched_at") or "") if isinstance(first_quote, dict) else ""
    latest = str(data_trust.get("latest_trade_date") or (quote_time[:10] if quote_time else "") or (sorted(latest_dates)[-1] if latest_dates else ""))
    daily_available = str(daily_basis.get("status") or "") == "ok"
    intraday_available = str(intraday_overlay.get("status") or "") in {"ok", "stale"}
    if daily_available and intraday_available:
        evidence_mode = "historical_plus_intraday"
    elif daily_available:
        evidence_mode = "historical_only"
    elif intraday_available:
        evidence_mode = "intraday_only"
    else:
        evidence_mode = "unavailable"

    if data_status in {"stale", "failed"} and not daily_available:
        confidence = "low"
    elif daily_available and not intraday_available:
        confidence = "medium"
    elif missing:
        confidence = "medium" if daily_available or intraday_available else "low"
    elif data_status == "degraded" or any(str(result.get("status")) != "ok" for result in results):
        confidence = "medium"
    else:
        confidence = "high"

    positive: list[dict[str, Any]] = []
    negative: list[dict[str, Any]] = []
    for key in ("final_score", "professional_score", "score", "pct_20d", "change_pct"):
        for item in metric_values.get(key, []):
            try:
                number = float(item["value"])
            except (TypeError, ValueError):
                continue
            contribution = {"factor": key, "value": number, "source_tool": item["tool_name"]}
            if key in {"final_score", "professional_score", "score"}:
                (positive if number >= 60 else negative).append(contribution)
            elif number >= 0:
                positive.append(contribution)
            else:
                negative.append(contribution)
    for result in results:
        data = result.get("data") or {}
        if not isinstance(data, dict):
            continue
        for key in ("risk_flags", "avoid_reason"):
            value = data.get(key)
            if value not in (None, "", [], {}):
                negative.append({"factor": key, "value": value, "source_tool": result.get("tool_name")})
    conflicts: list[dict[str, Any]] = []
    for key, values in metric_values.items():
        distinct = {str(item["value"]) for item in values}
        if len(distinct) > 1:
            conflicts.append({"metric": key, "values": values})
    cache_hit_count = sum(
        bool((result.get("data") or {}).get("cache_hit"))
        for result in results
        if isinstance(result.get("data") or {}, dict)
    )
    stale_count = sum(
        bool((result.get("data") or {}).get("stale"))
        for result in results
        if isinstance(result.get("data") or {}, dict)
    )
    temporal = assess_temporal_compatibility(evidence_items)
    if temporal.warnings:
        risks.extend(temporal.warnings)

    return {
        "question": str(question or ""),
        "intent": str(intent or ""),
        "target": str(target or ""),
        "data_status": data_status,
        "latest_trade_date": latest,
        "sources": _dedupe(sources),
        "observations": observations,
        "evidence_items": evidence_items,
        "normalized_evidence": normalize_tool_results(tool_results),
        "temporal_assessment": temporal.to_dict(),
        "incompatible_evidence": list(temporal.incompatible_evidence_ids),
        "blocked_claim_types": list(temporal.blocked_claim_types),
        "resolved_target": dict(entity or {}),
        "entity_confidence": entity_confidence if entity_confidence is not None else (entity or {}).get("confidence"),
        "factor_contributions": {
            "positive": positive,
            "negative": negative,
            "missing": _dedupe(failed_tools),
        },
        "conflicts": conflicts,
        "cache_state": {
            "hit_count": cache_hit_count,
            "miss_count": max(0, len(observations) - cache_hit_count),
            "stale_count": stale_count,
        },
        "metrics": metrics,
        "daily_basis": daily_basis or {
            "status": "missing",
            "confirmed": False,
            "temporary": False,
            "as_of": str((data_trust.get("daily_cache") or {}).get("effective_trade_date") or latest),
            "reason": "可信历史日线暂不可用。",
        },
        "intraday_overlay": intraday_overlay,
        "evidence_mode": evidence_mode,
        "risks": _dedupe(risks),
        "missing_evidence": _dedupe(missing),
        "confidence": confidence,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "market_session": str(realtime_data.get("market_session") or first_quote.get("market_session") or "") if isinstance(first_quote, dict) else "",
        "quote_time": quote_time,
        "fetch_time": fetch_time,
        "stale": bool(first_quote.get("stale")) if isinstance(first_quote, dict) else data_status == "stale",
        "fallback_used": bool(first_quote.get("fallback_used")) if isinstance(first_quote, dict) else False,
    }
