"""Bounded two-round orchestration for the QQ research agent."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import time
from typing import Any, Callable

from qq_bot.agent_planner import EXTERNAL_TOOLS, build_tool_plan, validate_additional_tool_requests
from qq_bot.claim_verifier import verify_research_result
from qq_bot.config import (
    QQ_BOT_QA_TIMEOUT_SECONDS,
    QQ_BOT_RESEARCH_MAX_ROUNDS,
    QQ_BOT_RESEARCH_MAX_TOOL_CALLS,
    QQ_BOT_RESEARCH_MEMORY_DIR,
)
from qq_bot.evidence import build_evidence_pack
from qq_bot.llm_provider import create_llm_provider
from qq_bot.research_pro.evidence_pack import build_sector_evidence_pack, build_stock_evidence_pack
from qq_bot.research_pro.cross_section import compare_research_targets
from qq_bot.research_pro.scenario_engine import build_scenarios
from qq_bot.research_pro.scorecard import build_formal_scorecard
from qq_bot.research_pro.scoring import score_sector_pack, score_stock_pack, score_stock_pack_v2
from qq_bot.research_memory import ResearchMemoryStore
from qq_bot.research_reasoner import ResearchReasoner, empty_research_result
from qq_bot.tools import ToolRegistry, ToolResult, create_default_registry


NO_TARGET_TOOLS = {
    "data_trust",
    "market_status",
    "watch_pool",
    "daily_report",
    "market_sentiment",
    "northbound_flow",
    "dragon_tiger",
    "strong_stocks",
    "limit_up_sentiment",
    "global_news",
}

COMPARISON_TARGET_TOOLS = {"stock_profile", "stock_deep_factors"}


def _maybe_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _breadth_value(row: dict[str, Any]) -> float | None:
    breadth = row.get("breadth")
    if isinstance(breadth, dict):
        return _maybe_float(breadth.get("up_count"))
    return _maybe_float(breadth if breadth is not None else row.get("up_count"))


def _main_flow_yi(row: dict[str, Any]) -> float | None:
    if row.get("main_flow_1d_yi") is not None:
        return _maybe_float(row.get("main_flow_1d_yi"))
    for key in ("main_net_1d_yuan", "main_net_inflow", "main_flow_1d_yuan"):
        if row.get(key) is not None:
            value = _maybe_float(row.get(key))
            return value / 100000000 if value is not None else None
    return None


def _leader_count(row: dict[str, Any]) -> int | None:
    for key in ("leader_count", "leaders_count"):
        if row.get(key) is not None:
            value = _maybe_float(row.get(key))
            return int(value) if value is not None else None
    if row.get("leader") or row.get("lead_stock"):
        return 1
    return None


def _build_comparison_rows(pack: dict[str, Any], target: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    membership = pack.get("sector_membership") if isinstance(pack.get("sector_membership"), dict) else {}
    memberships = membership.get("memberships") if isinstance(membership.get("memberships"), list) else []
    noise_tokens = (
        "板块",
        "标准普尔",
        "富时",
        "MSCI",
        "深股通",
        "深证",
        "融资融券",
        "HS300",
        "大盘股",
        "大盘成长",
        "新高",
        "昨日",
        "热股",
        "最近多板",
        "题材股",
        "趋势股",
    )
    for row in memberships:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or row.get("industry") or row.get("concept") or "").strip()
        if not name or name in seen or any(token in name for token in noise_tokens):
            continue
        seen.add(name)
        rows.append(
            {
                "name": name,
                "change_pct": row.get("change_pct") if row.get("change_pct") is not None else row.get("pct_chg"),
                "main_flow_1d_yi": _main_flow_yi(row),
                "breadth": _breadth_value(row),
                "leader_count": _leader_count(row),
            }
        )
        if len(rows) >= 8:
            break
    if rows:
        return rows[:8]
    primary = ((pack.get("sector_context") or {}).get("primary") or {})
    main_flow_1d = ((pack.get("capital_flow") or {}).get("periods") or {}).get("1d")
    main_flow_value = _maybe_float(main_flow_1d)
    return [
        {
            "name": primary.get("name") or (pack.get("target") or {}).get("name") or target,
            "change_pct": primary.get("change_pct") if primary.get("change_pct") is not None else (pack.get("quote") or {}).get("change_pct"),
            "main_flow_1d_yi": main_flow_value / 100000000 if main_flow_value is not None else None,
            "breadth": primary.get("up_count"),
            "leader_count": 1 if primary else None,
        }
    ]


def _first_number(*values: Any) -> float | None:
    for value in values:
        number = _maybe_float(value)
        if number is not None:
            return number
    return None


def _first_text(*values: Any) -> str:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _comparison_subjects(query: dict[str, Any], target: str) -> list[dict[str, str]]:
    subjects: list[dict[str, str]] = []
    seen: set[str] = set()
    raw_entities = query.get("comparison_entities")
    entities = raw_entities if isinstance(raw_entities, list) else []
    for raw in entities:
        if not isinstance(raw, dict):
            continue
        code = _first_text(raw.get("code"), raw.get("canonical_id"), raw.get("id"))
        name = _first_text(raw.get("name"), raw.get("canonical_name"), code)
        if not code or code in seen:
            continue
        seen.add(code)
        subjects.append({"code": code, "name": name})
    if subjects:
        return subjects
    for raw_target in str(target or "").split(","):
        code = raw_target.strip()
        if code and code not in seen:
            seen.add(code)
            subjects.append({"code": code, "name": code})
    return subjects


def _build_stock_comparison_pack(
    query: dict[str, Any],
    results: list[ToolResult],
) -> dict[str, Any]:
    target = str(query.get("target") or query.get("topic") or "")
    subjects = _comparison_subjects(query, target)
    profiles = {
        result.target: result
        for result in results
        if result.tool_name == "stock_profile" and result.target
    }
    factors = {
        result.target: result
        for result in results
        if result.tool_name == "stock_deep_factors" and result.target
    }
    trust_result = next((result for result in results if result.tool_name == "data_trust"), None)
    trust_data = trust_result.data if trust_result and isinstance(trust_result.data, dict) else {}
    market_as_of = _first_text(
        trust_data.get("latest_trade_date"),
        ((trust_data.get("daily_cache") or {}).get("trusted_effective_date") if isinstance(trust_data.get("daily_cache"), dict) else ""),
        trust_result.latest_trade_date if trust_result else "",
    )
    trust_status = _first_text(trust_data.get("status"), trust_result.status if trust_result else "")
    trust_reason = _first_text(trust_data.get("reason"), trust_result.reason if trust_result else "")
    rows: list[dict[str, Any]] = []
    limitations: list[str] = []
    for subject in subjects:
        code = subject["code"]
        profile_result = profiles.get(code)
        factor_result = factors.get(code)
        profile = profile_result.data if profile_result and isinstance(profile_result.data, dict) else {}
        factor = factor_result.data if factor_result and isinstance(factor_result.data, dict) else {}
        stock = factor.get("stock") if isinstance(factor.get("stock"), dict) else {}
        akquant = factor.get("akquant") if isinstance(factor.get("akquant"), dict) else {}
        technical = factor.get("technical") if isinstance(factor.get("technical"), dict) else {}
        professional = factor.get("professional") if isinstance(factor.get("professional"), dict) else {}
        as_of = _first_text(
            profile_result.latest_trade_date if profile_result else "",
            factor_result.latest_trade_date if factor_result else "",
            profile.get("latest_trade_date"),
            stock.get("latest_trade_date"),
            technical.get("data_date"),
            professional.get("data_date"),
        )
        row = {
            "code": code,
            "name": _first_text(profile.get("name"), factor.get("name"), stock.get("name"), subject["name"], code),
            "as_of": as_of,
            "price": _first_number(profile.get("price"), profile.get("close"), stock.get("price"), stock.get("close"), technical.get("close")),
            "pct_20d": _first_number(profile.get("pct_20d"), stock.get("pct_20d"), akquant.get("pct_20d"), technical.get("pct_20d"), professional.get("pct_20d")),
            "pct_60d": _first_number(profile.get("pct_60d"), stock.get("pct_60d"), akquant.get("pct_60d"), technical.get("pct_60d"), professional.get("pct_60d")),
            "drawdown_20d": _first_number(
                akquant.get("drawdown_20d"),
                akquant.get("drawdown_20d_pct"),
                technical.get("drawdown_20d"),
                technical.get("drawdown_20d_pct"),
                technical.get("distance_to_20d_high_pct"),
            ),
            "volatility_20d": _first_number(
                akquant.get("volatility_20d"),
                technical.get("volatility_20d"),
                technical.get("atr14_pct"),
            ),
            "rps20": _first_number(profile.get("rps20"), stock.get("rps20"), akquant.get("rps20"), technical.get("rps20"), professional.get("rps20")),
            "rps60": _first_number(profile.get("rps60"), stock.get("rps60"), akquant.get("rps60"), technical.get("rps60"), professional.get("rps60")),
            "final_score": _first_number(profile.get("final_score"), stock.get("final_score"), factor.get("final_score")),
            "grade": _first_text(profile.get("grade"), stock.get("grade")),
            "advantages": [],
        }
        if not profile:
            limitations.append(f"{row['name']}缺少股票概览数据。")
        if not factor:
            limitations.append(f"{row['name']}缺少深度因子数据。")
        if not as_of:
            limitations.append(f"{row['name']}的证据日期缺失。")
        rows.append(row)

    metric_specs = (
        ("pct_20d", "20日趋势", True),
        ("pct_60d", "60日趋势", True),
        ("drawdown_20d", "回撤控制", True),
        ("volatility_20d", "波动控制", False),
        ("rps20", "RPS20", True),
        ("rps60", "RPS60", True),
        ("final_score", "综合评分", True),
    )
    wins = {row["code"]: 0 for row in rows}
    decisive_metric_count = 0
    comparable_metrics: list[str] = []
    for key, label, higher_is_better in metric_specs:
        available = [(row, _maybe_float(row.get(key))) for row in rows]
        available = [(row, value) for row, value in available if value is not None]
        if len(available) < 2:
            continue
        comparable_metrics.append(key)
        best = (max if higher_is_better else min)(value for _, value in available)
        winners = [row for row, value in available if abs(value - best) < 1e-9]
        if len(winners) != 1:
            continue
        decisive_metric_count += 1
        winner = winners[0]
        winner["advantages"].append(label)
        wins[winner["code"]] += 1

    leader_code = ""
    if wins:
        highest = max(wins.values())
        leaders = [code for code, count in wins.items() if count == highest and highest > 0]
        if len(leaders) == 1:
            leader_code = leaders[0]
    dates = sorted({str(row.get("as_of") or "") for row in rows if row.get("as_of")})
    if len(dates) > 1:
        limitations.append("各对象的证据日期不完全一致，横向结论已降级。")
    if market_as_of and dates and max(dates) < market_as_of:
        limitations.append(
            f"个股可比因子截至 {max(dates)}，早于本地市场数据可信日 {market_as_of}，不能当作当前实时强弱。"
        )
    if trust_status in {"stale", "failed", "unavailable"} and trust_reason:
        limitations.append(trust_reason)
    if len(rows) < 2:
        limitations.append("可比较对象不足两个，不能形成横向结论。")
    if not comparable_metrics:
        limitations.append("当前没有至少覆盖两个对象的同口径指标。")
    return {
        "condition_text": str(query.get("condition_text") or "").strip(),
        "market_as_of": market_as_of,
        "trust_status": trust_status,
        "subjects": rows,
        "leader_code": leader_code,
        "decisive_metric_count": decisive_metric_count,
        "comparable_metrics": comparable_metrics,
        "limitations": list(dict.fromkeys(limitations)),
    }


@dataclass(frozen=True)
class OrchestrationOutcome:
    evidence: dict[str, Any]
    research_result: dict[str, Any]
    rounds: int
    tool_calls: int
    fallback_used: bool
    fallback_text: str
    audit: dict[str, Any]


class ResearchOrchestrator:
    def __init__(
        self,
        *,
        registry: ToolRegistry | None = None,
        reasoner: Any | None = None,
        memory_store: ResearchMemoryStore | Any | None = None,
        max_rounds: int = QQ_BOT_RESEARCH_MAX_ROUNDS,
        max_tool_calls: int = QQ_BOT_RESEARCH_MAX_TOOL_CALLS,
        timeout_seconds: float = QQ_BOT_QA_TIMEOUT_SECONDS,
        time_fn: Callable[[], float] | None = None,
    ) -> None:
        self.registry = registry or create_default_registry(cache_only_research=True)
        self.reasoner = reasoner or ResearchReasoner(create_llm_provider())
        self.memory_store = memory_store or ResearchMemoryStore(QQ_BOT_RESEARCH_MEMORY_DIR)
        self.max_rounds = min(2, max(1, int(max_rounds)))
        self.max_tool_calls = min(8, max(1, int(max_tool_calls)))
        self.timeout_seconds = max(0.1, float(timeout_seconds))
        self.time_fn = time_fn or time.monotonic

    @staticmethod
    def _fallback_text(evidence: dict[str, Any]) -> str:
        from qq_bot.llm_summarizer import format_evidence_reply
        from qq_bot.qq_message_renderer import render_stock_analysis

        if str(evidence.get("intent") or "") == "compare" and isinstance(
            evidence.get("research_pro_comparison"), dict
        ):
            from qq_bot.research_pro.writer import render_comparison_research_pro

            return render_comparison_research_pro(evidence)

        if str(evidence.get("intent") or "") == "stock_deep_analysis":
            return render_stock_analysis(empty_research_result(), evidence)

        return format_evidence_reply(evidence)

    @staticmethod
    def _target_for(tool_name: str, default_target: str) -> str:
        return "" if tool_name in NO_TARGET_TOOLS else default_target

    @staticmethod
    def _initial_tool_calls(
        query: dict[str, Any],
        tools: list[str],
        target: str,
    ) -> list[tuple[str, str]]:
        if str(query.get("intent") or "") != "compare":
            return [(tool_name, ResearchOrchestrator._target_for(tool_name, target)) for tool_name in tools]
        subjects = _comparison_subjects(query, target)
        calls: list[tuple[str, str]] = []
        for tool_name in tools:
            if tool_name in COMPARISON_TARGET_TOOLS and subjects:
                calls.extend((tool_name, subject["code"]) for subject in subjects)
            else:
                calls.append((tool_name, ResearchOrchestrator._target_for(tool_name, target)))
        return calls

    def _run_tool(
        self,
        tool_name: str,
        target: str,
        *,
        started: float,
    ) -> ToolResult:
        if self.time_fn() - started >= self.timeout_seconds:
            return ToolResult(
                tool_name,
                target,
                "failed",
                reason=f"工具总预算 {self.timeout_seconds:.1f}s 已耗尽。",
            )
        return self.registry.run(tool_name, target)

    @staticmethod
    def _execution_status(result: ToolResult) -> str:
        reason = str(result.reason or "").lower()
        if result.status in {"ok", "degraded", "empty"}:
            return "succeeded"
        if "timeout" in reason or "timed out" in reason or "超时" in reason or "预算" in reason:
            return "timed_out"
        return "failed"

    def _execute_with_audit(
        self,
        tool_name: str,
        target: str,
        *,
        started: float,
        stage: str,
        required: bool,
    ) -> tuple[ToolResult, dict[str, Any]]:
        call_started = self.time_fn()
        result = self._run_tool(tool_name, target, started=started)
        latency_ms = max(0.0, (self.time_fn() - call_started) * 1000.0)
        return result, {
            "tool_name": tool_name,
            "target": target,
            "stage": stage,
            "required": required,
            "status": self._execution_status(result),
            "source_status": result.status,
            "latency_ms": round(latency_ms, 3),
            "source_as_of": result.latest_trade_date,
            "reason": result.reason,
        }

    def _build_evidence(
        self,
        query: dict[str, Any],
        results: list[ToolResult],
        required_tools: list[str],
        *,
        actor_key: str,
    ) -> dict[str, Any]:
        target = str(query.get("target") or query.get("topic") or "")
        evidence = build_evidence_pack(
            question=str(query.get("raw") or ""),
            intent=str(query.get("intent") or ""),
            target=target,
            tool_results=results,
            required_tools=required_tools,
            entity=query.get("entity") or {},
            entity_confidence=query.get("entity_confidence"),
        )
        evidence["available_tools"] = self.registry.names()[:100]
        evidence["requested_intents"] = list(query.get("requested_intents") or [])
        evidence["query_unit_id"] = str(query.get("query_unit_id") or "")
        evidence["facets"] = list(query.get("facets") or [])
        evidence["comparison_entities"] = list(query.get("comparison_entities") or [])
        evidence["research_preferences"] = (
            self.memory_store.build_prompt_context(actor_key) if actor_key else {}
        )
        if str(query.get("intent") or "") == "stock_deep_analysis":
            from qq_bot.stock_research_digest import build_stock_research_digest

            evidence["stock_digest"] = build_stock_research_digest(evidence)
            evidence["research_pro_pack"] = build_stock_evidence_pack(evidence)
            evidence["research_pro_score"] = score_stock_pack(evidence["research_pro_pack"])
            pack = evidence["research_pro_pack"]
            score_v2 = score_stock_pack_v2(pack)
            comparison = compare_research_targets(_build_comparison_rows(pack, target))
            scorecard = build_formal_scorecard(pack, score_v2)
            evidence["research_pro_score_v2"] = score_v2
            evidence["research_pro_scorecard"] = scorecard
            evidence["research_pro_comparison"] = comparison
            evidence["research_pro_scenarios"] = build_scenarios(pack, score_v2, comparison, scorecard)
        elif str(query.get("intent") or "") in {
            "sector_topic",
            "sector_move_reason",
            "sector_analysis",
            "sector_movement_reason",
            "sector_intraday_alert",
        }:
            evidence["research_pro_pack"] = build_sector_evidence_pack(evidence)
            evidence["research_pro_score"] = score_sector_pack(evidence["research_pro_pack"])
        elif str(query.get("intent") or "") == "compare":
            evidence["research_pro_comparison"] = _build_stock_comparison_pack(query, results)
        return evidence

    def _remember(self, actor_key: str, research_result: dict[str, Any]) -> None:
        raw_summary = research_result.get("summary")
        if isinstance(raw_summary, dict):
            raw_summary = raw_summary.get("text")
        summary = str(raw_summary or "").strip()[:500]
        if not actor_key or not summary:
            return
        current = self.memory_store.load(actor_key)
        summaries = list(current.get("research_summaries") or []) if isinstance(current, dict) else []
        self.memory_store.update(actor_key, {"research_summaries": (summaries + [summary])[-20:]})

    def run(
        self,
        query: dict[str, Any],
        *,
        actor_key: str = "",
    ) -> OrchestrationOutcome:
        started = self.time_fn()
        plan = build_tool_plan(query, max_external_calls=self.max_tool_calls)
        required_tools = list(plan["required_tools"])
        initial_tools = list(plan["tools"])
        target = str(query.get("target") or query.get("topic") or "")
        initial_calls = self._initial_tool_calls(query, initial_tools, target)
        # `max_tool_calls` is the external-source budget used by the planner.
        # Local/cache evidence collectors must not consume those slots, otherwise
        # broad research silently drops financials/reports after scheduling the
        # inexpensive trust, quote and snapshot tools.
        local_initial_calls = sum(
            tool_name not in EXTERNAL_TOOLS
            for tool_name, _ in initial_calls
        )
        total_call_limit = self.max_tool_calls + local_initial_calls
        scheduled_calls = initial_calls[:total_call_limit]
        dropped_total_budget = initial_calls[total_call_limit:]
        results: list[ToolResult] = []
        tool_executions: list[dict[str, Any]] = []
        executed_pairs: set[tuple[str, str]] = set()
        rejected: list[dict[str, str]] = []
        rounds = 1

        try:
            for tool_name, tool_target in scheduled_calls:
                result, execution = self._execute_with_audit(
                    tool_name,
                    tool_target,
                    started=started,
                    stage="initial",
                    required=tool_name in required_tools,
                )
                results.append(result)
                tool_executions.append(execution)
                executed_pairs.add((tool_name, tool_target))

            for tool_name, tool_target in dropped_total_budget:
                required = tool_name in required_tools
                tool_executions.append(
                    {
                        "tool_name": tool_name,
                        "target": tool_target,
                        "stage": "initial",
                        "required": required,
                        "status": "skipped_budget_required" if required else "skipped_budget",
                        "source_status": "not_executed",
                        "latency_ms": 0.0,
                        "source_as_of": "",
                        "reason": (
                            "必需工具超出总调用预算，证据将按缺失处理。"
                            if required
                            else "可选工具超出总调用预算。"
                        ),
                    }
                )
            for tool_name in plan.get("dropped_optional") or []:
                tool_executions.append(
                    {
                        "tool_name": tool_name,
                        "target": self._target_for(tool_name, target),
                        "stage": "initial",
                        "required": False,
                        "status": "skipped_budget",
                        "source_status": "not_executed",
                        "latency_ms": 0.0,
                        "source_as_of": "",
                        "reason": "可选工具超出外部调用预算。",
                    }
                )

            evidence = self._build_evidence(
                query,
                results,
                required_tools,
                actor_key=actor_key,
            )
            research_result = self.reasoner.reason(evidence)
            if research_result.get("fallback_used"):
                raise RuntimeError("reasoner_fallback")

            requested = list(research_result.get("additional_tool_requests") or [])
            if requested and self.max_rounds > 1 and len(results) < total_call_limit:
                accepted, rejected = validate_additional_tool_requests(
                    requested,
                    used_calls=len(results),
                    max_calls=total_call_limit,
                )
                unique: list[dict[str, str]] = []
                for item in accepted:
                    pair = (item["tool"], self._target_for(item["tool"], item["target"]))
                    if pair in executed_pairs:
                        rejected.append(
                            {"tool": item["tool"], "target": item["target"], "reason": "duplicate_executed"}
                        )
                    else:
                        unique.append(item)
                        executed_pairs.add(pair)
                for item in unique:
                    if len(results) >= total_call_limit:
                        break
                    tool_target = self._target_for(item["tool"], item["target"])
                    result, execution = self._execute_with_audit(
                        item["tool"],
                        tool_target,
                        started=started,
                        stage="follow_up",
                        required=False,
                    )
                    results.append(result)
                    tool_executions.append(execution)
                rounds = 2
                evidence = self._build_evidence(
                    query,
                    results,
                    required_tools,
                    actor_key=actor_key,
                )
                research_result = self.reasoner.reason(evidence)
                if research_result.get("fallback_used"):
                    raise RuntimeError("reasoner_fallback")
                if research_result.get("additional_tool_requests"):
                    rejected.extend(
                        {
                            "tool": str(item.get("tool") or ""),
                            "target": str(item.get("target") or ""),
                            "reason": "round_limit",
                        }
                        for item in research_result.get("additional_tool_requests") or []
                        if isinstance(item, dict)
                    )
                    research_result["additional_tool_requests"] = []

            verified = verify_research_result(research_result, evidence)
            self._remember(actor_key, verified)
            status_counts = dict(Counter(result.status for result in results))
            return OrchestrationOutcome(
                evidence=evidence,
                research_result=verified,
                rounds=rounds,
                tool_calls=len(results),
                fallback_used=False,
                fallback_text="",
                audit={
                    "tool_status_counts": status_counts,
                    "tool_executions": tool_executions,
                    "tool_plan": {
                        "required": required_tools,
                        "selected_optional": list(plan.get("optional_tools") or []),
                        "dropped_optional": list(plan.get("dropped_optional") or []),
                        "dropped_total_budget": [name for name, _ in dropped_total_budget],
                    },
                    "rejected_tool_requests": rejected,
                    "claim_verification": verified.get("verification_action", "allow"),
                },
            )
        except Exception as exc:
            evidence = self._build_evidence(
                query,
                results,
                required_tools,
                actor_key=actor_key,
            )
            return OrchestrationOutcome(
                evidence=evidence,
                research_result=empty_research_result(caveat="模型研究流程不可用。"),
                rounds=rounds,
                tool_calls=len(results),
                fallback_used=True,
                fallback_text=self._fallback_text(evidence),
                audit={
                    "tool_status_counts": dict(Counter(result.status for result in results)),
                    "tool_executions": tool_executions,
                    "tool_plan": {
                        "required": required_tools,
                        "selected_optional": list(plan.get("optional_tools") or []),
                        "dropped_optional": list(plan.get("dropped_optional") or []),
                        "dropped_total_budget": [name for name, _ in dropped_total_budget],
                    },
                    "rejected_tool_requests": rejected,
                    "reasoner_status": type(exc).__name__,
                },
            )
