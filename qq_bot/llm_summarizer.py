"""Evidence-bounded summarization for the B2 QQ research agent."""

from __future__ import annotations

import time
from typing import Any, Protocol

from qq_bot.agent_planner import build_tool_plan
from qq_bot.agent_guardrails import evaluate_agent_output
from qq_bot.compliance import finalize_output
from qq_bot.config import (
    QQ_BOT_LLM_ENABLED,
    QQ_BOT_QA_MAX_EXTERNAL_CALLS,
    QQ_BOT_QA_TIMEOUT_SECONDS,
    QQ_BOT_RESEARCH_AGENT_V2_CANARY_ACTORS,
    QQ_BOT_RESEARCH_AGENT_V2_ENABLED,
    QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT,
    QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT_EXPLICIT,
)
from qq_bot.evidence import build_evidence_pack
from qq_bot.llm_provider import LlmProvider, create_llm_provider
from qq_bot.qq_message_renderer import render_sections, render_sector_anomaly, render_stock_analysis, render_theme_query
from qq_bot.response_templates import format_agent_evidence_sections
from qq_bot.rollout import choose_research_path
from qq_bot.tools import ToolRegistry, create_default_registry


class SummarizerClient(Protocol):
    def summarize(self, evidence: dict[str, Any]) -> str:
        ...


class LlmSummarizer:
    def __init__(
        self,
        client: SummarizerClient | None = None,
        *,
        provider: LlmProvider | None = None,
        enabled: bool | None = None,
    ):
        self.client = client
        self.provider = provider
        self.enabled = QQ_BOT_LLM_ENABLED if enabled is None else bool(enabled)

    def summarize(self, evidence: dict[str, Any]) -> str:
        if not self.enabled:
            return format_evidence_reply(evidence)
        if self.provider is not None:
            try:
                result = self.provider.summarize(evidence)
            except Exception:
                return format_evidence_reply(evidence)
            if not result.get("ok") or not result.get("text"):
                return format_evidence_reply(evidence)
            evaluation = evaluate_agent_output(str(result.get("text") or ""), evidence)
            safe_text = str(evaluation.get("safe_text") or format_evidence_reply(evidence))
            if evaluation.get("allowed"):
                safe_text = _append_realtime_metadata(safe_text, evidence)
                safe_text = _append_evidence_sections(safe_text, evidence)
            return safe_text
        if self.client is None:
            self.provider = create_llm_provider()
            return self.summarize(evidence)
        try:
            text = self.client.summarize(evidence)
        except Exception:
            return format_evidence_reply(evidence)
        if not text:
            return format_evidence_reply(evidence)
        evaluation = evaluate_agent_output(text, evidence)
        safe_text = str(evaluation.get("safe_text") or format_evidence_reply(evidence))
        if evaluation.get("allowed"):
            safe_text = _append_realtime_metadata(safe_text, evidence)
            safe_text = _append_evidence_sections(safe_text, evidence)
        return safe_text


def _first_observation(evidence: dict[str, Any], tool_name: str) -> dict[str, Any]:
    for item in evidence.get("observations") or []:
        if item.get("tool_name") == tool_name:
            data = item.get("data") or {}
            return data if isinstance(data, dict) else {}
    return {}


def _target_name(evidence: dict[str, Any]) -> str:
    stock = _first_observation(evidence, "stock_profile")
    if not stock:
        snapshot = _first_observation(evidence, "stock_research_snapshot")
        profile = snapshot.get("profile") or {}
        stock = profile if isinstance(profile, dict) else {}
    if not stock:
        realtime = _first_observation(evidence, "realtime_quote")
        quotes = realtime.get("quotes") or {}
        target = str(evidence.get("target") or "")
        quote = quotes.get(target) if isinstance(quotes, dict) else None
        stock = quote if isinstance(quote, dict) else {}
    return str(stock.get("name") or evidence.get("target") or evidence.get("topic") or "研究对象")


def _format_quote_number(value: Any, *, digits: int = 2) -> str:
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "--"


def _render_realtime_quote(evidence: dict[str, Any]) -> str:
    metrics = evidence.get("metrics") or {}
    target = str(evidence.get("target") or "标的")
    name = _target_name(evidence)
    quote_time = str(evidence.get("quote_time") or "--")
    sources = "、".join(evidence.get("sources") or ["未知"])
    session = "交易中" if evidence.get("market_session") == "open" else "已休市"
    stale = bool(evidence.get("stale") or evidence.get("data_status") == "stale")
    price = metrics.get("price")
    change_pct = metrics.get("change_pct")
    amount = metrics.get("amount")
    try:
        amount_text = f"成交额 {float(amount) / 100_000_000:.2f} 亿元" if amount is not None else "成交额暂未取得"
    except (TypeError, ValueError):
        amount_text = "成交额暂未取得"

    if price is None:
        conclusion = "暂未取得可核验的实时报价，请稍后重试。"
    else:
        conclusion = f"截至 {quote_time}，现价 {_format_quote_number(price)} 元"
        if change_pct is not None:
            conclusion += f"，涨跌幅 {_format_quote_number(change_pct)}%"
        conclusion += "。"

    return finalize_output(
        "\n".join(
            [
                f"📡 实时行情｜{name}（{target}）",
                "",
                "【结论】",
                conclusion,
                "",
                "【盘面表现】",
                "；".join(
                    [
                        f"开盘 {_format_quote_number(metrics.get('open'))} 元",
                        f"最高 {_format_quote_number(metrics.get('high'))} 元",
                        f"最低 {_format_quote_number(metrics.get('low'))} 元",
                    ]
                ),
                f"{amount_text}；换手率 {_format_quote_number(metrics.get('turnover_pct'))}%",
                "",
                "【数据核验】",
                f"行情时间：{quote_time}",
                f"数据来源：{sources}",
                f"市场状态：{session}；过期判断：{'是' if stale else '否'}",
                "",
                "【后续观察】",
                "关注价格、成交额与换手率是否继续同步变化。",
            ]
        )
    )


def _append_realtime_metadata(text: str, evidence: dict[str, Any]) -> str:
    if str(evidence.get("intent") or "") not in {"realtime_quote", "order_book"}:
        return text
    sources = "、".join(evidence.get("sources") or ["未知"])
    session = "交易中" if evidence.get("market_session") == "open" else "已休市"
    stale = "是" if evidence.get("stale") or evidence.get("data_status") == "stale" else "否"
    metadata = [
        f"数据来源：{sources}",
        f"行情时间：{evidence.get('quote_time') or '--'}",
        f"过期判断：{stale}",
        f"市场状态：{session}",
    ]
    return f"{text.rstrip()}\n\n" + "\n".join(metadata)


def _append_evidence_sections(text: str, evidence: dict[str, Any]) -> str:
    sections: list[str] = []
    if str(evidence.get("intent") or "") == "sector_move_reason":
        sections.append(_format_sector_move_sections(evidence))
    if evidence.get("evidence_items"):
        sections.append(format_agent_evidence_sections(evidence))
    if not sections:
        return text
    return f"{text.rstrip()}\n\n" + "\n\n".join(sections)


def _format_sector_move_sections(evidence: dict[str, Any]) -> str:
    snapshot = _first_observation(evidence, "sector_realtime_snapshot")
    news = _first_observation(evidence, "sector_news_context")
    facts: list[str] = []
    if snapshot.get("change_pct") is not None:
        facts.append(f"涨幅 {snapshot['change_pct']}%")
    if snapshot.get("up_count") is not None and snapshot.get("down_count") is not None:
        facts.append(f"上涨/下跌家数 {snapshot['up_count']}/{snapshot['down_count']}")
    if snapshot.get("breadth_ratio") is not None:
        try:
            facts.append(f"上涨广度 {float(snapshot['breadth_ratio']) * 100:.1f}%")
        except (TypeError, ValueError):
            pass
    leaders = [str(item) for item in snapshot.get("leaders") or [] if str(item)]
    if leaders:
        facts.append(f"领涨股 {'、'.join(leaders[:5])}")
    fact_text = "；".join(facts) if facts else "本次未取到板块涨跌幅、扩散度和前排个股的实时记录。"

    catalysts = []
    for item in news.get("items") or []:
        if not isinstance(item, dict) or item.get("causality_status") != "candidate_catalyst":
            continue
        title = str(item.get("title") or item.get("summary") or "").strip()
        if title:
            catalysts.append(title)
    if catalysts:
        catalyst_text = "；".join(catalysts[:3]) + "。以上仅为同期相关背景，未证明因果关系。"
    else:
        catalyst_text = next(
            (str(item) for item in evidence.get("risks") or [] if "新闻催化" in str(item)),
            "未找到可确认的新闻催化",
        )
    return "\n".join(
        [
            f"观察事实：{fact_text}",
            f"可能催化：{catalyst_text}",
            "证据限制：板块同步上涨与同期新闻相关不等于已证明因果，需人工复核。",
        ]
    )


def format_evidence_reply(evidence: dict[str, Any]) -> str:
    intent = str(evidence.get("intent") or "")
    if isinstance(evidence.get("research_pro_pack"), dict):
        if intent in {
            "sector_move_reason",
            "sector_topic",
            "sector_analysis",
            "sector_movement_reason",
            "sector_intraday_alert",
        }:
            from qq_bot.research_pro.writer import render_sector_research_pro

            return render_sector_research_pro(evidence)
        if intent == "stock_deep_analysis":
            from qq_bot.research_pro.writer import render_stock_research_pro

            return render_stock_research_pro(evidence)
    title = {
        "stock_deep_analysis": f"🤖 【AI研究助手】{_target_name(evidence)}深度观察",
        "sector_topic": f"🤖 【AI研究助手】{evidence.get('target') or '主题'}方向观察",
        "market_status": "🤖 【AI研究助手】市场状态观察",
        "watch_pool": "🤖 【AI研究助手】观察池摘要",
        "compare": "🤖 【AI研究助手】标的对比观察",
        "realtime_quote": f"📡 【实时行情】{evidence.get('target') or '标的'}",
        "order_book": f"📖 【五档盘口】{evidence.get('target') or '标的'}",
        "sector_move_reason": f"🤖 【AI研究助手】{evidence.get('target') or '板块'}板块上涨原因观察",
    }.get(intent, "🤖 【AI研究助手】研究观察")
    sources = "、".join(evidence.get("sources") or ["本地证据包"])
    lines = [
        title,
        f"行情有效日：{evidence.get('latest_trade_date') or '--'}",
        f"数据状态：{evidence.get('data_status') or 'unknown'}",
        f"证据置信度：{evidence.get('confidence') or 'low'}",
        f"证据来源：{sources}",
    ]
    if intent in {"realtime_quote", "order_book"}:
        session_label = "交易中" if evidence.get("market_session") == "open" else "已休市"
        stale_label = "是" if evidence.get("stale") or evidence.get("data_status") == "stale" else "否"
        lines.insert(1, f"市场状态：{session_label}")
        lines.insert(2, f"行情时间：{evidence.get('quote_time') or '--'}")
        lines.insert(3, f"过期判断：{stale_label}")
    if evidence.get("missing_evidence"):
        lines.append(f"缺失证据：{'、'.join(evidence['missing_evidence'])}")
    metrics = evidence.get("metrics") or {}
    if metrics:
        metric_text = "；".join(f"{key}={value}" for key, value in list(metrics.items())[:5])
        lines.append(f"关键指标：{metric_text}")
    risks = evidence.get("risks") or []
    if risks:
        lines.append(f"风险与限制：{'；'.join(risks[:3])}")
    else:
        lines.append("风险与限制：仅基于当前证据包，需结合人工复核。")
    if intent == "sector_move_reason":
        lines.append(_format_sector_move_sections(evidence))
    if evidence.get("evidence_items"):
        lines.append(format_agent_evidence_sections(evidence))
    return finalize_output("\n".join(lines))


def build_agent_reply(
    query: dict[str, Any],
    *,
    registry: ToolRegistry | None = None,
    summarizer: LlmSummarizer | None = None,
    orchestrator: Any | None = None,
    actor_key: str = "",
    return_metadata: bool = False,
) -> str | dict[str, Any]:
    rollout_mode = QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT
    if (
        QQ_BOT_RESEARCH_AGENT_V2_ENABLED
        and not QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT_EXPLICIT
        and rollout_mode == "off"
    ):
        rollout_mode = "on"
    rollout = choose_research_path(
        rollout_mode,
        actor_key,
        QQ_BOT_RESEARCH_AGENT_V2_CANARY_ACTORS,
    )
    if rollout.run_v2:
        if orchestrator is None:
            from qq_bot.research_orchestrator import ResearchOrchestrator

            orchestrator = ResearchOrchestrator(registry=registry)
        outcome = orchestrator.run(query, actor_key=actor_key)
        if rollout.send_v2:
            if outcome.fallback_used:
                text = outcome.fallback_text
            else:
                text = finalize_output(
                    _render_verified_outcome(query, outcome.research_result, outcome.evidence)
                )
            return _reply_with_coverage(query, text, outcome.evidence) if return_metadata else text

    registry = registry or create_default_registry(cache_only_research=True)
    plan = build_tool_plan(query, max_external_calls=QQ_BOT_QA_MAX_EXTERNAL_CALLS)
    tools = list(plan["tools"])
    timeout_seconds = min(float(plan["timeout_seconds"]), float(QQ_BOT_QA_TIMEOUT_SECONDS))
    started = time.monotonic()
    target = str(query.get("target") or query.get("topic") or "")
    results = []
    if query.get("intent") == "compare" and "," in target:
        left, right = [part.strip() for part in target.split(",", 1)]
        results.append(registry.run("data_trust"))
        results.append(registry.run("stock_profile", left))
        results.append(registry.run("stock_deep_factors", left))
        results.append(registry.run("stock_profile", right))
        results.append(registry.run("stock_deep_factors", right))
    else:
        for tool_name in tools:
            if time.monotonic() - started >= timeout_seconds:
                from qq_bot.tools import ToolResult

                results.append(
                    ToolResult(
                        tool_name,
                        target,
                        "failed",
                        reason=f"工具总预算 {timeout_seconds:.1f}s 已耗尽。",
                    )
                )
                continue
            tool_target = target if tool_name not in {"data_trust", "market_status", "watch_pool", "daily_report"} else ""
            results.append(registry.run(tool_name, tool_target))
    evidence = build_evidence_pack(
        question=str(query.get("raw") or ""),
        intent=str(query.get("intent") or ""),
        target=target,
        tool_results=results,
        required_tools=list(plan["required_tools"]),
        entity=query.get("entity") or {},
        entity_confidence=query.get("entity_confidence"),
    )
    evidence["tool_plan"] = {
        "required_tools": list(plan["required_tools"]),
        "optional_tools": list(plan["optional_tools"]),
        "dropped_optional": list(plan["dropped_optional"]),
        "external_call_count": plan["external_call_count"],
        "timeout_seconds": timeout_seconds,
    }
    text = (summarizer or LlmSummarizer()).summarize(evidence)
    return _reply_with_coverage(query, text, evidence) if return_metadata else text


def _reply_with_coverage(
    query: dict[str, Any],
    text: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    response_text = str(text or "").strip()
    subject_ids: list[str] = []
    comparison_entities = query.get("comparison_entities")
    for item in comparison_entities if isinstance(comparison_entities, list) else []:
        if not isinstance(item, dict):
            continue
        value = str(item.get("canonical_id") or item.get("code") or item.get("name") or "").strip()
        if value and value not in subject_ids:
            subject_ids.append(value)
    if not subject_ids:
        entity = query.get("entity") if isinstance(query.get("entity"), dict) else {}
        value = str(
            entity.get("canonical_id")
            or entity.get("code")
            or query.get("target")
            or query.get("topic")
            or ""
        ).strip()
        if value:
            subject_ids.append(value)
    evidence_ids = [
        str(item.get("evidence_id"))
        for item in evidence.get("evidence_items") or []
        if isinstance(item, dict) and item.get("evidence_id")
    ]
    hard_failure_markers = (
        "研究超时",
        "查询超时",
        "核心证据尚未汇齐",
        "模型研究流程不可用",
    )
    evidence_status = str(evidence.get("data_status") or "").strip().lower()
    has_usable_evidence = bool(
        evidence_ids
        or evidence.get("observations")
        or evidence_status in {"ok", "fresh", "degraded", "stale"}
    )
    status = (
        "degraded"
        if (
            not response_text
            or any(marker in response_text for marker in hard_failure_markers)
            or not has_usable_evidence
        )
        else "answered"
    )
    requested = [
        str(value)
        for value in (query.get("answer_requirements") or query.get("requested_intents") or [])
        if str(value)
    ]
    answer_payload: dict[str, Any] = {}
    pack = evidence.get("research_pro_pack") if isinstance(evidence.get("research_pro_pack"), dict) else {}
    if "capital_flow" in requested and str(evidence.get("intent") or query.get("intent") or "") in {
        "sector_topic",
        "sector_move_reason",
        "sector_analysis",
        "sector_movement_reason",
        "sector_intraday_alert",
    }:
        sector = pack.get("sector") if isinstance(pack.get("sector"), dict) else {}
        market = pack.get("market") if isinstance(pack.get("market"), dict) else {}
        capital = pack.get("capital_flow") if isinstance(pack.get("capital_flow"), dict) else {}
        periods = capital.get("periods") if isinstance(capital.get("periods"), dict) else {}
        evidence_dates = sorted(
            {
                str(item.get("as_of") or "").strip()
                for item in evidence.get("evidence_items") or []
                if isinstance(item, dict) and str(item.get("as_of") or "").strip()
            },
            reverse=True,
        )
        answer_payload = {
            "kind": "sector_capital",
            "name": str(sector.get("name") or query.get("topic") or "").strip(),
            "as_of": evidence_dates[0] if evidence_dates else str(evidence.get("latest_trade_date") or ""),
            "change_pct": market.get("change_pct"),
            "periods": dict(periods),
        }
    return {
        "text": str(text or ""),
        "status": status,
        "subject_id": subject_ids[0] if len(subject_ids) == 1 else "",
        "subject_ids": subject_ids,
        "answered_intents": requested if status == "answered" else [],
        "evidence_ids": evidence_ids,
        "answer_payload": answer_payload,
    }


def _research_texts(result: dict[str, Any], key: str) -> list[str]:
    values = result.get(key) or []
    texts: list[str] = []
    for item in values:
        value = item.get("text") if isinstance(item, dict) else item
        if str(value or "").strip():
            texts.append(str(value).strip())
    return texts


def _renderer_context(evidence: dict[str, Any]) -> dict[str, Any]:
    context = dict(evidence.get("metrics") or {})
    for observation in evidence.get("observations") or []:
        data = observation.get("data") if isinstance(observation, dict) else None
        if not isinstance(data, dict):
            continue
        for key, value in data.items():
            if key not in context and not isinstance(value, (dict, list)):
                context[key] = value
    return context


def _render_verified_outcome(
    query: dict[str, Any],
    result: dict[str, Any],
    evidence: dict[str, Any],
) -> str:
    intent = str(evidence.get("intent") or query.get("intent") or "")
    if intent == "compare" and isinstance(evidence.get("research_pro_comparison"), dict):
        from qq_bot.research_pro.writer import render_comparison_research_pro

        return render_comparison_research_pro(evidence, research_result=result)
    if isinstance(evidence.get("research_pro_pack"), dict):
        if intent == "stock_deep_analysis":
            from qq_bot.research_pro.writer import render_stock_research_pro

            return render_stock_research_pro(evidence, research_result=result)
        if intent in {
            "sector_topic",
            "sector_move_reason",
            "sector_analysis",
            "sector_movement_reason",
            "sector_intraday_alert",
        }:
            from qq_bot.research_pro.writer import render_sector_research_pro

            return render_sector_research_pro(evidence, research_result=result)
    target = str(evidence.get("target") or query.get("target") or query.get("topic") or "研究对象")
    context = _renderer_context(evidence)
    interpretations = _research_texts(result, "interpretations")
    facts = _research_texts(result, "confirmed_facts")
    watch_points = _research_texts(result, "watch_points")
    summary = str(result.get("summary") or "本次未取到形成结论所需的关键市场记录，先保持观察。")
    judgment = "；".join(interpretations) or summary

    if intent == "realtime_quote":
        return _render_realtime_quote(evidence)

    if intent == "sector_topic":
        context.update(
            {
                "theme": target,
                "as_of": evidence.get("latest_trade_date") or context.get("as_of"),
                "trust_text": {
                    "high": "数据已校验",
                    "medium": "部分数据已校验",
                    "low": "数据证据有限",
                }.get(str(evidence.get("confidence") or "low"), "可信度待确认"),
                "conclusion": summary,
                "judgment": judgment,
                "watch_points": watch_points,
            }
        )
        return render_theme_query(context)

    if intent == "sector_move_reason":
        up_count = context.get("advancing_count", context.get("up_count"))
        down_count = context.get("down_count")
        member_count = context.get("member_count")
        if member_count in (None, "") and up_count is not None and down_count is not None:
            try:
                member_count = int(float(up_count)) + int(float(down_count))
            except (TypeError, ValueError):
                member_count = 0
        context.update(
            {
                "sector": target,
                "advancing_count": up_count,
                "member_count": member_count,
                "leaders": context.get("leaders") or [],
                "catalysts": context.get("catalysts") or [],
                "judgment": judgment,
                "watch_points": watch_points,
            }
        )
        return render_sector_anomaly(context)

    if intent == "stock_deep_analysis":
        return render_stock_analysis(result, evidence)

    return render_sections(
        title=f"🔎 研究观察｜{target}",
        conclusion=summary,
        evidence_lines=facts or ["当前没有更多通过校验的事实证据。"],
        judgment=judgment,
        watch_lines=watch_points or ["等待新增数据后再复核"],
        evidence_label="【确认事实】",
    )
