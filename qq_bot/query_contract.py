"""Multi-question query contract for QQ research requests.

This module sits in front of the legacy one-query planner.  It preserves every
recognized question as an independently coverable unit, then adapts each unit
back to the existing structured-query shape while the deeper pipeline is being
migrated.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any, Hashable, Iterable

from qq_bot.entity_resolver import EntityCandidate, EntityMention, EntityResolver, normalize_entity_text


FINAL_STATUSES = {"answered", "degraded", "clarification_required"}


@dataclass(frozen=True)
class QuerySubject:
    type: str
    name: str
    code: str = ""
    confidence: float = 0.0
    canonical_id: str = ""

    @classmethod
    def from_candidate(cls, candidate: EntityCandidate) -> "QuerySubject":
        return cls(
            type=candidate.kind,
            name=candidate.name,
            code=candidate.canonical_id if candidate.kind == "stock" else "",
            confidence=float(candidate.confidence),
            canonical_id=candidate.canonical_id,
        )


@dataclass
class QueryUnit:
    id: str
    question_text: str
    subject: QuerySubject
    intents: list[str]
    required_evidence: list[str] = field(default_factory=list)
    optional_evidence: list[str] = field(default_factory=list)
    context_links: list[str] = field(default_factory=list)
    comparison_subjects: list[QuerySubject] = field(default_factory=list)
    relation: str = "single"
    condition_text: str = ""
    answer_requirements: list[str] = field(default_factory=list)
    status: str = "pending"
    clarification_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class QueryContract:
    original_text: str
    normalized_text: str
    query_units: list[QueryUnit]
    unresolved_spans: list[str] = field(default_factory=list)
    context_references: list[str] = field(default_factory=list)
    coverage_required: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class _SubjectSpan:
    subject: QuerySubject
    start: int
    end: int
    candidates: tuple[QuerySubject, ...] = ()


_CLAUSE_SEPARATOR = re.compile(r"[，,；;。！？?!\n\r]+")
_RESEARCH_CUE = re.compile(
    r"(怎么|如何|咋样|分析|比较|对比|哪个|谁|股票|个股|板块|行业|概念|大盘|市场|指数|"
    r"资金|流入|流出|撤退|财报|业绩|估值|技术|公告|新闻|消息|研报|风险|涨|跌|"
    r"龙头|前排|核心|代表股|领涨|带队|中军|能买吗|可以买吗|能否买|值得)"
)
_FOLLOW_UP_CUE = re.compile(r"^(?:另外|还有|再看|再说|顺便)?(资金|财报|业绩|估值|技术|公告|新闻|研报|风险)")
_COMPARISON_CUE = re.compile(
    r"(比较|对比|哪个.{0,4}(?:强|好|抗跌)|谁.{0,4}(?:强|好|抗跌)|孰强|区别|更强|更好|更抗跌)"
)
_CONDITION_CUE = re.compile(r"^(?:如果|若|假如|假设|当).+")
_FOLLOW_UP_REQUIREMENT_CUE = re.compile(
    r"(风险|确认条件|什么条件|哪些条件|失效|不成立|证伪|止损|撤销|怎么看|为什么|"
    r"能买吗|可以买吗|可以买|能否买|值不值得)"
)


def _ordered_unique(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return result


def _clean_message(value: Any) -> str:
    text = str(value or "").strip()
    text = re.sub(r"^@\S+\s*", "", text)
    return text.strip()


def _clauses(text: str) -> list[str]:
    return [part.strip() for part in _CLAUSE_SEPARATOR.split(text) if part.strip()]


def _subject_from_recent(recent: dict[str, Any] | None) -> QuerySubject | None:
    if not recent:
        return None
    entity = recent.get("resolved_entity")
    if isinstance(entity, dict) and entity.get("kind") in {"stock", "sector"}:
        kind = str(entity.get("kind"))
        canonical_id = str(entity.get("canonical_id") or "")
        return QuerySubject(
            type=kind,
            name=str(entity.get("name") or canonical_id),
            code=canonical_id if kind == "stock" else "",
            confidence=float(entity.get("confidence") or 1.0),
            canonical_id=canonical_id,
        )
    target = str(recent.get("target") or "")
    topic = str(recent.get("topic") or "")
    if target:
        return QuerySubject("stock", target, target, 1.0, target)
    if topic:
        return QuerySubject("sector", topic, "", 1.0, topic)
    return None


def _market_spans(compact: str) -> list[_SubjectSpan]:
    spans: list[_SubjectSpan] = []
    patterns = (
        ("上证指数", "index"),
        ("上证", "index"),
        ("深证", "index"),
        ("创业板", "index"),
        ("科创板", "index"),
        ("大盘", "market"),
        ("市场", "market"),
    )
    occupied: list[tuple[int, int]] = []
    for token, kind in patterns:
        for match in re.finditer(re.escape(token), compact):
            if any(left <= match.start() < right for left, right in occupied):
                continue
            name = token if kind == "index" else "A股市场"
            spans.append(
                _SubjectSpan(
                    QuerySubject(kind, name, "", 1.0, token),
                    match.start(),
                    match.end(),
                )
            )
            occupied.append((match.start(), match.end()))
    return spans


def _entity_spans(compact: str, resolver: EntityResolver) -> tuple[list[_SubjectSpan], list[_SubjectSpan]]:
    mentions = list(resolver.find_mentions(compact))
    grouped: list[list[EntityMention]] = []
    for mention in mentions:
        match = next(
            (
                group
                for group in grouped
                if group[0].start == mention.start
                and group[0].end == mention.end
            ),
            None,
        )
        if match is None:
            grouped.append([mention])
        else:
            match.append(mention)

    resolved: list[_SubjectSpan] = []
    ambiguous: list[_SubjectSpan] = []
    for group in grouped:
        start, end = group[0].start, group[0].end
        unique: dict[tuple[str, str], QuerySubject] = {}
        for mention in group:
            subject = QuerySubject.from_candidate(mention.candidate)
            unique[(subject.type, subject.canonical_id)] = subject
        subjects = list(unique.values())
        if len(subjects) == 1:
            resolved.append(_SubjectSpan(subjects[0], start, end))
            continue
        window = compact[max(0, start - 3) : min(len(compact), end + 3)]
        explicit_type = ""
        if any(marker in window for marker in ("板块", "行业", "概念")):
            explicit_type = "sector"
        elif any(marker in window for marker in ("股票", "个股")):
            explicit_type = "stock"
        narrowed = [subject for subject in subjects if subject.type == explicit_type]
        if len(narrowed) == 1:
            resolved.append(_SubjectSpan(narrowed[0], start, end))
        else:
            ambiguous.append(
                _SubjectSpan(
                    QuerySubject("unknown", compact[start:end], "", 0.0, ""),
                    start,
                    end,
                    tuple(subjects),
                )
            )

    # Prefer the longest overlapping mention. This removes short aliases such as
    # "浪潮" when the same clause also contains the exact name "浪潮信息".
    ordered = sorted(resolved, key=lambda item: (item.start, -(item.end - item.start)))
    filtered: list[_SubjectSpan] = []
    for span in ordered:
        if any(
            current.start <= span.start
            and current.end >= span.end
            and current.subject.type == span.subject.type
            and current.subject.canonical_id == span.subject.canonical_id
            for current in filtered
        ):
            continue
        if any(
            current.start == span.start
            and current.end >= span.end
            and current.subject.type == span.subject.type
            for current in filtered
        ):
            continue
        filtered.append(span)
    return filtered, ambiguous


def _stock_intents(text: str) -> list[str]:
    intents: list[str] = []
    if re.search(r"(多少钱|现价|实时|行情|价格)", text):
        intents.append("quote")
    if re.search(r"(怎么样|怎么看|如何|咋样|趋势|涨跌|强弱|分析|研究)", text):
        intents.extend(["overview", "trend"])
    if re.search(r"(资金|流入|流出|撤退|净流|吸筹|出货)", text):
        intents.append("capital_flow")
    if re.search(r"(基本面|财报|业绩|营收|利润|ROE|现金流)", text, flags=re.IGNORECASE):
        intents.append("fundamentals")
    if re.search(r"(技术|均线|MACD|RSI|支撑|压力位|量价)", text, flags=re.IGNORECASE):
        intents.append("technical")
    if re.search(r"(估值|PE|PB|市盈率|市净率)", text, flags=re.IGNORECASE):
        intents.append("valuation")
    if re.search(r"(公告|披露)", text):
        intents.append("announcement")
    if re.search(r"(新闻|消息|舆情)", text):
        intents.append("news")
    if re.search(r"(为什么|原因|催化|涨停|跌停|拉升|跳水)", text):
        intents.append("catalyst")
    if re.search(r"(风险|危险|回撤|失效)", text):
        intents.append("risk")
    if re.search(r"(失效|不成立|证伪|止损|撤销)", text):
        intents.append("invalidation")
    if re.search(
        r"(能买吗|能不能买|能买么|能否买|可以买(?:了)?吗|现在可以买|现阶段可以买|"
        r"值得买吗|可不可以买|能看吗|值得研究)",
        text,
    ):
        intents.extend(["buyability", "overview", "risk"])
    if not intents:
        intents.extend(["overview", "trend", "risk"])
    elif "overview" in intents and "risk" not in intents:
        intents.append("risk")
    return _ordered_unique(intents)


def _sector_intents(text: str) -> list[str]:
    intents = ["sector_outlook"]
    if re.search(r"(龙头|龙一|前排|核心股?|代表股|领涨股?|带队|中军)", text):
        intents.append("leader_identification")
    if re.search(r"(怎么样|怎么看|如何|趋势|涨跌|强弱|上涨|下跌)", text):
        intents.append("trend")
    if re.search(r"(资金|流入|流出|净流|撤退)", text):
        intents.append("capital_flow")
    if re.search(r"(为什么|原因|催化|拉升|跳水|涨停)", text):
        intents.append("catalyst")
    if re.search(r"(持续|风险|回落|失效)", text):
        intents.append("risk")
    if re.search(r"(失效|不成立|证伪|撤销)", text):
        intents.append("invalidation")
    if re.search(
        r"(能买吗|能不能买|能买么|能否买|可以买(?:了)?吗|现在可以买|现阶段可以买|"
        r"值得买吗|可不可以买|值得研究)",
        text,
    ):
        intents.extend(["buyability", "risk"])
    return _ordered_unique(intents)


def _intents_for(subject: QuerySubject, text: str) -> list[str]:
    if subject.type == "stock":
        return _stock_intents(text)
    if subject.type == "sector":
        return _sector_intents(text)
    if subject.type in {"market", "index"}:
        intents = ["market_outlook"]
        if re.search(r"(资金|成交|流动性)", text):
            intents.append("capital_flow")
        if re.search(r"(风险|回撤|跌)", text):
            intents.append("risk")
        return intents
    return []


def _evidence_for(subject: QuerySubject, intents: list[str]) -> tuple[list[str], list[str]]:
    if subject.type == "stock":
        required = ["data_trust", "realtime_quote", "daily_history"]
        optional = ["sector_membership", "capital_flow", "financials", "announcements", "news", "reports"]
        if "capital_flow" in intents:
            required.append("capital_flow")
        if "fundamentals" in intents:
            required.append("financials")
        if "announcement" in intents:
            required.append("announcements")
        if "news" in intents or "catalyst" in intents:
            required.append("news")
        required.append("risk")
        return _ordered_unique(required), [item for item in optional if item not in required]
    if subject.type == "sector":
        required = ["data_trust", "sector_snapshot", "sector_membership"]
        if "capital_flow" in intents:
            required.append("sector_flow")
        optional = ["sector_flow", "sector_news", "market_context"]
        return _ordered_unique(required), [item for item in optional if item not in required]
    if subject.type in {"market", "index"}:
        return ["data_trust", "market_snapshot"], ["market_flow", "market_sentiment"]
    return [], []


def _unknown_name(clause: str) -> str:
    compact = normalize_entity_text(clause)
    compact = re.sub(r"^(先看看|再看看|看看|分析|研究)", "", compact)
    compact = re.sub(
        r"(怎么样|怎么看|如何|咋样|能买吗|能不能买|值得买吗|为什么上涨|为什么下跌|风险大吗)$",
        "",
        compact,
    )
    return compact or normalize_entity_text(clause)


def _append_follow_up(unit: QueryUnit, clause: str) -> bool:
    match = _FOLLOW_UP_CUE.search(normalize_entity_text(clause))
    if not match and not _FOLLOW_UP_REQUIREMENT_CUE.search(normalize_entity_text(clause)):
        return False
    extra = _intents_for(unit.subject, clause)
    unit.intents = _ordered_unique([*unit.intents, *extra])
    unit.answer_requirements = _ordered_unique([*unit.answer_requirements, *extra])
    unit.required_evidence, unit.optional_evidence = _evidence_for(unit.subject, unit.intents)
    unit.question_text = f"{unit.question_text}；{clause}"
    return True


def _unit(
    unit_id: str,
    text: str,
    subject: QuerySubject,
    *,
    intents: list[str] | None = None,
    comparison_subjects: list[QuerySubject] | None = None,
    relation: str = "single",
    condition_text: str = "",
    status: str = "pending",
    clarification_reason: str = "",
) -> QueryUnit:
    selected_intents = intents or _intents_for(subject, text)
    required, optional = _evidence_for(subject, selected_intents)
    return QueryUnit(
        id=unit_id,
        question_text=text,
        subject=subject,
        intents=selected_intents,
        required_evidence=required,
        optional_evidence=optional,
        comparison_subjects=list(comparison_subjects or []),
        relation=relation,
        condition_text=condition_text,
        answer_requirements=list(selected_intents),
        status=status,
        clarification_reason=clarification_reason,
    )


def build_query_contract(
    message: str,
    *,
    resolver: EntityResolver | None = None,
    context: Any | None = None,
    context_key: Hashable | None = None,
) -> QueryContract:
    raw = _clean_message(message)
    selected_resolver = resolver or EntityResolver.from_default_paths()
    recent = context.recent(context_key) if context is not None and context_key else None
    units: list[QueryUnit] = []
    unresolved: list[str] = []
    context_refs: list[str] = []
    pending_condition = ""

    for clause in _clauses(raw):
        compact = normalize_entity_text(clause)
        if _CONDITION_CUE.search(compact) and not _COMPARISON_CUE.search(compact):
            pending_condition = clause
            continue
        entity_spans, ambiguous_spans = _entity_spans(compact, selected_resolver)
        spans = [*entity_spans, *_market_spans(compact)]
        spans.sort(key=lambda item: (item.start, -(item.end - item.start)))

        if ambiguous_spans and not spans:
            for span in ambiguous_spans:
                units.append(
                    _unit(
                        f"q{len(units) + 1}",
                        clause,
                        span.subject,
                        status="clarification_required",
                        clarification_reason="ambiguous_entity",
                    )
                )
                unresolved.append(span.subject.name)
            continue

        comparison_subjects = [span.subject for span in spans if span.subject.type in {"stock", "sector"}]
        if len(comparison_subjects) >= 2 and _COMPARISON_CUE.search(compact):
            subject = comparison_subjects[0]
            required, optional = _evidence_for(subject, ["comparison"])
            comparison_unit = QueryUnit(
                id=f"q{len(units) + 1}",
                question_text=(
                    f"{pending_condition}，{clause}"
                    if pending_condition
                    else clause
                ),
                subject=subject,
                intents=["comparison"],
                required_evidence=_ordered_unique([*required, "peer_comparison"]),
                optional_evidence=optional,
                comparison_subjects=comparison_subjects,
                relation="conditional_comparison" if pending_condition else "comparison",
                condition_text=pending_condition,
                answer_requirements=["comparison"],
            )
            units.append(comparison_unit)
            pending_condition = ""
            continue

        if spans:
            shared_suffix = compact[spans[-1].end :] if len(spans) > 1 else ""
            has_shared_requirement = bool(
                shared_suffix and _RESEARCH_CUE.search(shared_suffix)
            )
            for index, span in enumerate(spans):
                start = 0 if index == 0 else span.start
                end = spans[index + 1].start if index + 1 < len(spans) else len(compact)
                question_text = compact[start:end] or clause
                selected_intents = _intents_for(span.subject, question_text)
                local_suffix = compact[span.end:end]
                local_requirement_text = re.sub(
                    r"^(?:板块|行业|概念)",
                    "",
                    local_suffix,
                )
                # A trailing predicate is shared only when this subject has not
                # already received its own predicate.  This preserves collective
                # queries such as “机器人、军工资金往哪走”, while preventing
                # “锂电怎么样 融捷能买吗” from attaching buyability to 锂电.
                should_inherit_shared_requirement = (
                    has_shared_requirement
                    and (
                        index == len(spans) - 1
                        or not _RESEARCH_CUE.search(local_requirement_text)
                    )
                )
                if should_inherit_shared_requirement:
                    selected_intents = _ordered_unique(
                        [
                            *selected_intents,
                            *_intents_for(span.subject, shared_suffix),
                        ]
                    )
                    if index + 1 < len(spans):
                        question_text = f"{question_text}{shared_suffix}"
                units.append(
                    _unit(
                        f"q{len(units) + 1}",
                        question_text,
                        span.subject,
                        intents=selected_intents,
                        relation="conditional" if pending_condition else "single",
                        condition_text=pending_condition,
                    )
                )
                pending_condition = ""
            continue

        recent_subject = _subject_from_recent(recent)
        if recent_subject and (
            re.search(r"(它|这个|该股|这只|这个板块)", compact)
            or _FOLLOW_UP_CUE.search(compact)
        ):
            units.append(
                _unit(
                    f"q{len(units) + 1}",
                    clause,
                    recent_subject,
                )
            )
            units[-1].context_links.append("previous_subject")
            context_refs.append(recent_subject.canonical_id or recent_subject.name)
            continue

        if units and _append_follow_up(units[-1], clause):
            continue

        if _RESEARCH_CUE.search(compact):
            unknown = _unknown_name(clause)
            unresolved.append(unknown)
            units.append(
                _unit(
                    f"q{len(units) + 1}",
                    clause,
                    QuerySubject("unknown", unknown),
                    status="clarification_required",
                    clarification_reason="unknown_entity" if unknown not in {"它", "这个", "该股", "这只"} else "missing_context",
                )
            )

    contract = QueryContract(
        original_text=raw,
        normalized_text=normalize_entity_text(raw),
        query_units=units,
        unresolved_spans=_ordered_unique(unresolved),
        context_references=_ordered_unique(context_refs),
        coverage_required=[unit.id for unit in units],
    )
    if context is not None and context_key:
        resolved_units = [
            unit
            for unit in units
            if unit.subject.type in {"stock", "sector"} and unit.status == "pending"
        ]
        if resolved_units:
            context.remember(context_key, query_unit_to_structured_query(resolved_units[-1]))
    return contract


def query_unit_to_structured_query(unit: QueryUnit) -> dict[str, Any]:
    subject = unit.subject
    entity = {
        "kind": subject.type,
        "canonical_id": subject.canonical_id or subject.code or subject.name,
        "name": subject.name,
        "confidence": subject.confidence,
        "match_type": "query_contract",
    }
    base = {
        "raw": unit.question_text,
        "requires_llm": True,
        "focus": "、".join(unit.intents),
        "requested_intents": list(unit.intents),
        "query_unit_id": unit.id,
        "entity": entity,
        "entity_confidence": subject.confidence,
        "clarification_reason": unit.clarification_reason,
        "clarification_candidates": [],
        "realtime_required": False,
        "order_book_required": False,
        "facets": [],
        "optional_tools": [],
        "relation": unit.relation,
        "condition_text": unit.condition_text,
        "answer_requirements": list(unit.answer_requirements or unit.intents),
    }
    if unit.status == "clarification_required" or subject.type == "unknown":
        return {
            **base,
            "intent": "clarification",
            "target": "",
            "topic": "",
            "requires_llm": False,
            "required_tools": ["data_trust"],
        }
    if "comparison" in unit.intents:
        targets = [item.code or item.canonical_id or item.name for item in unit.comparison_subjects]
        return {
            **base,
            "intent": "compare",
            "target": ",".join(targets),
            "topic": "",
            "required_tools": ["data_trust", "stock_profile", "stock_deep_factors"],
            "comparison_entities": [asdict(item) for item in unit.comparison_subjects],
        }
    if subject.type in {"market", "index"}:
        return {
            **base,
            "intent": "market_status",
            "target": subject.canonical_id,
            "topic": subject.name,
            "required_tools": ["data_trust", "market_status"],
        }
    if subject.type == "sector":
        causal = "catalyst" in unit.intents
        required_tools = ["data_trust", "sector_topic"]
        if causal or "leader_identification" in unit.intents:
            required_tools.append("sector_realtime_snapshot")
        if {
            "capital_flow",
            "sector_outlook",
            "trend",
            "buyability",
            "risk",
            "catalyst",
        }.intersection(unit.intents):
            required_tools.append("sector_flow")
        if {"sector_outlook", "trend", "buyability", "risk"}.intersection(unit.intents):
            required_tools.extend(["market_status", "market_sentiment"])
        return {
            **base,
            "intent": "sector_move_reason" if causal else "sector_topic",
            "target": "",
            "topic": subject.canonical_id or subject.name,
            "required_tools": _ordered_unique(required_tools),
            "optional_tools": ["sector_news_context"],
            "realtime_required": causal or "leader_identification" in unit.intents,
        }
    if subject.type == "stock":
        if unit.intents == ["quote"]:
            return {
                **base,
                "intent": "realtime_quote",
                "target": subject.code,
                "topic": "",
                "required_tools": ["realtime_quote"],
                "realtime_required": True,
            }
        facet_map = {
            "capital_flow": "capital_flow",
            "fundamentals": "financials",
            "announcement": "announcements",
            "news": "news",
            "catalyst": "events",
        }
        facets = _ordered_unique(facet_map[item] for item in unit.intents if item in facet_map)
        if not facets or "overview" in unit.intents or "buyability" in unit.intents:
            facets = [
                "capital_flow",
                "industry",
                "news",
                "events",
                "announcements",
                "financials",
                "reports",
                "dragon_tiger_detail",
            ]
        return {
            **base,
            "intent": "stock_deep_analysis",
            "target": subject.code or subject.canonical_id,
            "topic": "",
            "required_tools": [
                "data_trust",
                "realtime_quote",
                "stock_research_snapshot",
                "market_status",
                "market_sentiment",
            ],
            "facets": facets,
        }
    return {
        **base,
        "intent": "clarification",
        "target": "",
        "topic": "",
        "requires_llm": False,
        "required_tools": ["data_trust"],
    }
