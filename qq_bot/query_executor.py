"""Execute every unit in a Query Contract and enforce answer coverage."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from qq_bot.compliance import PAID_SERVICE_DISCLAIMER, finalize_output
from qq_bot.config import DISCLAIMER
from qq_bot.coverage_validator import CoverageValidation, validate_coverage
from qq_bot.query_contract import QueryContract, query_unit_to_structured_query


ReplyBuilder = Callable[..., str | Mapping[str, Any]]


@dataclass(frozen=True)
class ContractReply:
    text: str
    outcomes: dict[str, str]
    coverage: CoverageValidation
    structured_queries: tuple[dict[str, Any], ...]


def _without_disclaimers(value: Any) -> str:
    text = str(value or "").strip()
    for disclaimer in (PAID_SERVICE_DISCLAIMER, DISCLAIMER):
        text = text.replace(disclaimer, "")
    return text.strip()


def _looks_degraded(text: str) -> bool:
    return any(
        marker in text
        for marker in (
            "证据不足",
            "数据不足",
            "数据不可用",
            "来源不可用",
            "暂时无法",
            "研究超时",
        )
    )


def build_contract_reply(
    contract: QueryContract,
    *,
    reply_builder: ReplyBuilder | None = None,
    actor_key: str = "",
) -> ContractReply:
    """Execute all query units; no unit may disappear because another failed."""

    if reply_builder is None:
        from qq_bot.llm_summarizer import build_agent_reply

        reply_builder = build_agent_reply
    from qq_bot.response_templates import format_agent_clarification

    outcomes: dict[str, str] = {}
    coverage_outcomes: dict[str, str | Mapping[str, Any]] = {}
    blocks: list[str] = []
    answer_payloads: list[dict[str, Any]] = []
    structured_queries: list[dict[str, Any]] = []
    show_question_headers = len(contract.query_units) > 1

    for index, unit in enumerate(contract.query_units, start=1):
        query = query_unit_to_structured_query(unit)
        structured_queries.append(query)
        label = unit.subject.name or unit.subject.code or "待确认对象"
        header = f"【问题{index}：{label}】\n" if show_question_headers else ""

        if query.get("intent") == "clarification":
            text = _without_disclaimers(format_agent_clarification(query))
            outcomes[unit.id] = "clarification_required"
            coverage_outcomes[unit.id] = "clarification_required"
            blocks.append(f"{header}{text}".strip())
            continue

        try:
            builder_kwargs: dict[str, Any] = {"actor_key": actor_key}
            if (
                getattr(reply_builder, "__module__", "") == "qq_bot.llm_summarizer"
                and getattr(reply_builder, "__name__", "") == "build_agent_reply"
            ):
                builder_kwargs["return_metadata"] = True
            raw_reply = reply_builder(query, **builder_kwargs)
        except Exception:
            outcomes[unit.id] = "degraded"
            coverage_outcomes[unit.id] = "degraded"
            blocks.append(
                (
                    f"{header}【降级说明】\n"
                    f"{label}本次研究超时或数据工具暂时不可用，其他已识别问题继续回答。"
                ).strip()
            )
            continue

        structured_reply = isinstance(raw_reply, Mapping)
        text = _without_disclaimers(
            raw_reply.get("text")
            if structured_reply
            else raw_reply
        )

        if not text:
            outcomes[unit.id] = "degraded"
            coverage_outcomes[unit.id] = "degraded"
            blocks.append(
                (
                    f"{header}【降级说明】\n"
                    f"{label}本次没有取得可验证证据，暂不扩展结论。"
                ).strip()
            )
            continue
        status = (
            str(raw_reply.get("status") or "")
            if structured_reply
            else ""
        ) or ("degraded" if _looks_degraded(text) else "answered")
        outcomes[unit.id] = status
        payload = raw_reply.get("answer_payload") if structured_reply else None
        if isinstance(payload, Mapping) and payload.get("kind"):
            answer_payloads.append(dict(payload))
        coverage_outcomes[unit.id] = (
            {**raw_reply, "status": status, "text": text}
            if structured_reply
            else status
        )
        blocks.append(f"{header}{text}".strip())

    coverage = validate_coverage(contract, coverage_outcomes)
    if (
        len(contract.query_units) >= 2
        and len(answer_payloads) == len(contract.query_units)
        and all(payload.get("kind") == "sector_capital" for payload in answer_payloads)
    ):
        from qq_bot.research_pro.writer import render_multi_sector_capital_research

        blocks = [render_multi_sector_capital_research(answer_payloads)]
    if not coverage.valid:
        missing = "、".join(coverage.missing_unit_ids) or "未知子问题"
        blocks.append(f"【覆盖检查】\n仍有问题未完成：{missing}。")
    text = finalize_output("\n\n".join(block for block in blocks if block).strip())
    return ContractReply(
        text=text,
        outcomes=outcomes,
        coverage=coverage,
        structured_queries=tuple(structured_queries),
    )
