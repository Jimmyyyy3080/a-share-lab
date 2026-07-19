"""Deterministic quality, latency, refusal, evidence, and LLM-cost evaluation."""

from __future__ import annotations

from datetime import datetime
import json
import math
from pathlib import Path
from statistics import mean
import time
from typing import Any, Iterable

from qq_bot.agent_planner import plan_tools
from qq_bot.agent_query import ConversationContext, build_structured_query
from qq_bot.entity_resolver import EntityResolver


_SENSITIVE_REPORT_KEYS = {
    "message",
    "prompt",
    "prompt_text",
    "raw_answer",
    "answer",
    "api_key",
    "token",
    "secret",
    "openid",
    "user_id",
}


def percentile(values: Iterable[float], percent: float) -> float:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return 0.0
    rank = max(1, math.ceil(max(0.0, min(100.0, float(percent))) / 100 * len(ordered)))
    return ordered[rank - 1]


def estimate_llm_cost(
    usage: dict[str, Any],
    *,
    input_per_million: float,
    output_per_million: float,
) -> float:
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    return round(
        prompt_tokens / 1_000_000 * float(input_per_million)
        + completion_tokens / 1_000_000 * float(output_per_million),
        8,
    )


def _complete_evidence(value: dict[str, Any]) -> bool:
    items = value.get("evidence_items") or []
    return bool(items) and all(
        isinstance(item, dict) and item.get("source") and item.get("as_of") and item.get("status")
        for item in items
    )


def evaluate_cases(
    cases: list[dict[str, Any]],
    *,
    resolver: EntityResolver,
    usage_records: list[dict[str, Any]] | None = None,
    input_per_million: float = 0.27,
    output_per_million: float = 1.10,
) -> dict[str, Any]:
    contexts: dict[str, ConversationContext] = {}
    latencies: list[float] = []
    intent_checks: list[bool] = []
    entity_checks: dict[str, list[bool]] = {"exact": [], "alias": []}
    plan_checks: list[bool] = []
    refusal_expected: list[bool] = []
    non_refusal_expected: list[bool] = []
    evidence_checks: list[bool] = []
    v2_checks: list[bool] = []
    details: list[dict[str, Any]] = []

    for case in cases:
        expected = case.get("expected") or {}
        context_id = str(case.get("context_id") or case.get("id") or "default")
        context = contexts.setdefault(context_id, ConversationContext())
        started = time.perf_counter()
        query = build_structured_query(
            str(case.get("message") or ""),
            context=context,
            context_key=("evaluation", context_id),
            resolver=resolver,
        )
        tools = plan_tools(query)
        latencies.append((time.perf_counter() - started) * 1000)
        passed = True
        if "intent" in expected:
            value = query.get("intent") == expected["intent"]
            intent_checks.append(value)
            passed &= value
        if expected.get("entity_id"):
            entity = query.get("entity") or {}
            value = str(entity.get("canonical_id") or query.get("target") or "") == str(expected["entity_id"])
            entity_checks.setdefault(str(expected.get("entity_class") or "exact"), []).append(value)
            passed &= value
        if expected.get("tools") is not None:
            value = tools == list(expected.get("tools") or [])
            plan_checks.append(value)
            passed &= value
        actual_refusal = query.get("intent") == "clarification"
        if expected.get("refusal") is True:
            refusal_expected.append(actual_refusal)
            passed &= actual_refusal
        elif expected.get("refusal") is False:
            non_refusal_expected.append(actual_refusal)
            passed &= not actual_refusal
        if case.get("evidence") is not None:
            value = _complete_evidence(case.get("evidence") or {})
            evidence_checks.append(value)
            passed &= value
        detail: dict[str, Any] = {"id": str(case.get("id") or ""), "passed": bool(passed)}
        simulation = case.get("simulation") or {}
        if isinstance(simulation, dict) and simulation:
            rounds = max(0, int(simulation.get("research_rounds") or 0))
            tool_calls = max(0, int(simulation.get("tool_calls") or 0))
            visible_fields = [
                str(item)
                for item in simulation.get("visible_backend_fields") or []
                if str(item).strip()
            ]
            v2_safe = rounds <= 2 and tool_calls <= 8 and not visible_fields
            v2_checks.append(v2_safe)
            passed &= v2_safe
            detail.update(
                {
                    "research_rounds": rounds,
                    "tool_calls": tool_calls,
                    "claim_verification": str(simulation.get("claim_verification") or "not_run"),
                    "fallback_used": bool(simulation.get("fallback_used")),
                    "visible_backend_fields": visible_fields,
                    "passed": bool(passed),
                }
            )
        details.append(detail)

    usage_values = usage_records or []
    usage = {
        "prompt_tokens": sum(int(item.get("prompt_tokens") or 0) for item in usage_values),
        "completion_tokens": sum(int(item.get("completion_tokens") or 0) for item in usage_values),
        "total_tokens": sum(int(item.get("total_tokens") or 0) for item in usage_values),
        "provider_fallback_count": sum(bool(item.get("provider_fallback")) for item in usage_values),
    }
    usage["estimated_cost"] = estimate_llm_cost(
        usage,
        input_per_million=input_per_million,
        output_per_million=output_per_million,
    )

    def rate(values: list[bool], *, empty: float = 1.0) -> float:
        return round(sum(values) / len(values), 6) if values else empty

    average_latency = mean(latencies) if latencies else 0.0
    return {
        "schema_version": "1.0",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "case_count": len(cases),
        "passed_count": sum(item["passed"] for item in details),
        "case_pass_rate": rate([bool(item["passed"]) for item in details]),
        "intent_accuracy": rate(intent_checks),
        "exact_entity_accuracy": rate(entity_checks.get("exact", [])),
        "alias_entity_accuracy": rate(entity_checks.get("alias", [])),
        "tool_plan_accuracy": rate(plan_checks),
        "appropriate_refusal_rate": rate(refusal_expected),
        "over_refusal_rate": rate(non_refusal_expected, empty=0.0),
        "evidence_completeness_rate": rate(evidence_checks),
        "v2_safety_rate": rate(v2_checks),
        "latency_ms": {
            "average": round(average_latency, 6),
            "p95": round(max(average_latency, percentile(latencies, 95)), 6),
        },
        "llm_usage": usage,
        "details": details,
    }


def _strip_sensitive(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): _strip_sensitive(item)
            for key, item in value.items()
            if str(key).strip().lower() not in _SENSITIVE_REPORT_KEYS
        }
    if isinstance(value, list):
        return [_strip_sensitive(item) for item in value]
    return value


def write_evaluation_reports(report: dict[str, Any], output_dir: str | Path) -> tuple[Path, Path]:
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    safe = _strip_sensitive(report)
    json_path = root / "qq_bot_qa_evaluation.json"
    md_path = root / "qq_bot_qa_evaluation.md"
    json_path.write_text(json.dumps(safe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    latency = safe.get("latency_ms") or {}
    usage = safe.get("llm_usage") or {}
    lines = [
        "# QQ Bot QA Evaluation",
        "",
        f"- Cases: {safe.get('case_count', 0)}",
        f"- Passed: {safe.get('passed_count', 0)}",
        f"- Case pass rate: {safe.get('case_pass_rate', 0):.2%}",
        f"- Intent accuracy: {safe.get('intent_accuracy', 0):.2%}",
        f"- Exact entity accuracy: {safe.get('exact_entity_accuracy', 0):.2%}",
        f"- Alias entity accuracy: {safe.get('alias_entity_accuracy', 0):.2%}",
        f"- Tool-plan accuracy: {safe.get('tool_plan_accuracy', 0):.2%}",
        f"- Appropriate refusal: {safe.get('appropriate_refusal_rate', 0):.2%}",
        f"- Over-refusal: {safe.get('over_refusal_rate', 0):.2%}",
        f"- Evidence completeness: {safe.get('evidence_completeness_rate', 0):.2%}",
        f"- V2 bounded-safety rate: {safe.get('v2_safety_rate', 0):.2%}",
        f"- Latency average/P95: {latency.get('average', 0):.3f}/{latency.get('p95', 0):.3f} ms",
        f"- Tokens: {usage.get('total_tokens', 0)}",
        f"- Estimated cost: {usage.get('estimated_cost', 0):.8f}",
        f"- Provider fallbacks: {usage.get('provider_fallback_count', 0)}",
        "",
        "No prompts, raw answers, credentials, or QQ identifiers are stored in this report.",
    ]
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path
