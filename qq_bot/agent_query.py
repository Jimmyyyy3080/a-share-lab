"""Structured query parsing for the B2 QQ research agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from dataclasses import asdict
import hashlib
import re
from typing import Any, Hashable

from qq_bot.entity_resolver import EntityCandidate, EntityResolver, normalize_entity_text
from qq_bot.movement_query import parse_movement_question, resolve_movement_subject


StructuredQuery = dict[str, Any]


@dataclass
class ConversationContext:
    ttl_seconds: int = 1800
    max_turns: int = 8
    _items: dict[Hashable, list[dict[str, Any]]] = field(default_factory=dict)

    def remember(self, key: Hashable, query: StructuredQuery, *, evidence_refs: list[str] | None = None) -> None:
        if not key:
            return
        item = {
            "intent": query.get("intent"),
            "target": query.get("target"),
            "topic": query.get("topic"),
            "resolved_entity": query.get("entity"),
            "prior_focus": query.get("focus") or "",
            "facets": list(query.get("facets") or []),
            "evidence_refs": list(evidence_refs or query.get("evidence_refs") or []),
            "clarification_candidates": list(query.get("clarification_candidates") or []),
            "pending_movement": str(query.get("pending_movement") or ""),
            "pending_subject": str(query.get("pending_subject") or ""),
            "created_at": datetime.now(),
        }
        values = self._items.setdefault(key, [])
        values.append(item)
        self._items[key] = values[-self.max_turns :]

    def recent(self, key: Hashable) -> dict[str, Any] | None:
        values = self._items.get(key) or []
        cutoff = datetime.now() - timedelta(seconds=self.ttl_seconds)
        values = [value for value in values if value.get("created_at", cutoff) >= cutoff]
        self._items[key] = values[-self.max_turns :]
        return values[-1] if values else None


def derive_actor_key(value: Any, *, salt: str = "qq-bot-context-v1") -> str:
    digest = hashlib.blake2b(digest_size=16, key=str(salt).encode("utf-8")[:64])
    digest.update(str(value or "anonymous").encode("utf-8"))
    return digest.hexdigest()


def _extract_topic(compact: str) -> str:
    text = re.sub(r"^(今天|今日)", "", compact)
    text = re.sub(r"(怎么看|怎么样|如何|咋样|风险大吗)$", "", text)
    text = re.sub(r"(板块|概念|方向|行情)$", "", text)
    return text.strip()


def extract_stock_move_reason(compact: str) -> tuple[str, str] | None:
    """Extract stock and move from natural-language causal questions."""
    text = re.sub(r"^(今天|今日)", "", str(compact or "").strip())
    movement = r"涨停|跌停|大涨|大跌|上涨|下跌|拉升|跳水"
    patterns = (
        rf"^(?:为什么|为何|什么原因导致)(?P<target>.+?)(?P<move>{movement})(?:了|呢|啊|呀|怎么回事)?$",
        rf"^(?P<target>.+?)(?:今天|今日)?(?:为什么|为何|因为什么|什么原因|怎么会)(?:会|能)?(?P<move>{movement})(?:了|呢|啊|呀|怎么回事)?$",
        rf"^(?P<target>.+?)(?:今天|今日)?(?P<move>{movement})(?:的?原因|为什么|怎么回事|是怎么回事)(?:呢|啊|呀)?$",
    )
    for pattern in patterns:
        match = re.match(pattern, text)
        if not match:
            continue
        target = re.sub(r"(?:今天|今日)$", "", match.group("target")).strip()
        if target:
            return target, match.group("move")
    return None


def _query(
    *,
    intent: str,
    raw: str,
    target: str = "",
    topic: str = "",
    required_tools: list[str] | None = None,
    focus: str = "",
    requires_llm: bool = True,
    realtime_required: bool = False,
    order_book_required: bool = False,
    facets: list[str] | None = None,
    optional_tools: list[str] | None = None,
    entity: EntityCandidate | dict[str, Any] | None = None,
    clarification_reason: str = "",
    clarification_candidates: list[dict[str, Any]] | None = None,
) -> StructuredQuery:
    return {
        "intent": intent,
        "target": target,
        "topic": topic,
        "raw": raw,
        "requires_llm": requires_llm,
        "required_tools": required_tools or ["data_trust"],
        "focus": focus,
        "realtime_required": realtime_required,
        "order_book_required": order_book_required,
        "facets": facets or [],
        "optional_tools": optional_tools or [],
        "entity": asdict(entity) if isinstance(entity, EntityCandidate) else entity,
        "entity_confidence": entity.confidence if isinstance(entity, EntityCandidate) else (entity or {}).get("confidence") if isinstance(entity, dict) else None,
        "clarification_reason": clarification_reason,
        "clarification_candidates": clarification_candidates or [],
    }


_DEFAULT_RESOLVER: EntityResolver | None = None


def _resolver_or_default(resolver: EntityResolver | None) -> EntityResolver:
    global _DEFAULT_RESOLVER
    if resolver is not None:
        return resolver
    if _DEFAULT_RESOLVER is None:
        _DEFAULT_RESOLVER = EntityResolver.from_default_paths()
    return _DEFAULT_RESOLVER


def _resolved_query(
    target_text: str,
    *,
    raw: str,
    resolver: EntityResolver,
    facets: list[str] | None = None,
    focus: str = "",
) -> StructuredQuery:
    resolution = resolver.resolve(target_text, expected_kind="stock")
    if resolution.status == "resolved" and resolution.selected:
        domain_tools = {
            "announcements": "stock_announcements",
            "financials": "stock_financials",
            "capital_flow": "stock_capital_flow",
            "industry": "stock_industry",
            "reports": "stock_reports",
            "news": "stock_news",
            "events": "stock_events",
            "dragon_tiger_detail": "stock_dragon_tiger_detail",
        }
        required = ["data_trust", "realtime_quote", "stock_research_snapshot"]
        selected_facets = (
            list(facets)
            if facets is not None
            else ["capital_flow", "industry", "news", "events", "announcements", "financials", "reports"]
        )
        if len(selected_facets) == 1 and selected_facets[0] in domain_tools:
            required = ["data_trust", "realtime_quote", "stock_research_snapshot", domain_tools[selected_facets[0]]]
        return _query(
            intent="stock_deep_analysis",
            target=resolution.selected.canonical_id,
            raw=raw,
            required_tools=required,
            facets=selected_facets,
            focus=focus,
            entity=resolution.selected,
        )
    return _query(
        intent="clarification",
        raw=raw,
        requires_llm=False,
        clarification_reason="ambiguous_entity" if resolution.status == "ambiguous" else "unknown_entity",
        clarification_candidates=[asdict(item) for item in resolution.candidates],
    )


def _resolved_realtime_query(
    target_text: str,
    *,
    raw: str,
    resolver: EntityResolver,
) -> StructuredQuery:
    resolution = resolver.resolve(target_text, expected_kind="stock")
    if resolution.status == "resolved" and resolution.selected:
        return _query(
            intent="realtime_quote",
            target=resolution.selected.canonical_id,
            raw=raw,
            required_tools=["realtime_quote"],
            realtime_required=True,
            entity=resolution.selected,
        )
    return _query(
        intent="clarification",
        raw=raw,
        requires_llm=False,
        clarification_reason="ambiguous_entity" if resolution.status == "ambiguous" else "unknown_entity",
        clarification_candidates=[asdict(item) for item in resolution.candidates],
    )


def _movement_query_for_candidate(
    candidate: EntityCandidate | dict[str, Any],
    movement: str,
    *,
    raw: str,
) -> StructuredQuery:
    entity = asdict(candidate) if isinstance(candidate, EntityCandidate) else dict(candidate)
    kind = str(entity.get("kind") or "")
    canonical_id = str(entity.get("canonical_id") or "")
    if kind == "sector":
        return _query(
            intent="sector_move_reason",
            topic=canonical_id,
            raw=raw,
            required_tools=["data_trust", "sector_realtime_snapshot", "sector_topic", "sector_flow"],
            optional_tools=["sector_news_context"],
            focus=f"{movement}原因",
            realtime_required=True,
            entity=entity,
        )
    return _query(
        intent="stock_deep_analysis",
        target=canonical_id,
        raw=raw,
        required_tools=["data_trust", "realtime_quote", "stock_profile", "stock_deep_factors"],
        optional_tools=[
            "stock_capital_flow",
            "stock_industry",
            "stock_news",
            "stock_events",
            "stock_dragon_tiger_detail",
            "stock_announcements",
            "stock_financials",
            "stock_reports",
        ],
        facets=["capital_flow", "industry", "news", "events", "dragon_tiger_detail", "announcements", "financials", "reports"],
        focus=f"{movement}原因",
        realtime_required=True,
        entity=entity,
    )


def _pending_movement_candidate(compact: str, recent: dict[str, Any] | None) -> dict[str, Any] | None:
    if not recent or recent.get("intent") != "clarification" or not recent.get("pending_movement"):
        return None
    candidates = [item for item in recent.get("clarification_candidates") or [] if isinstance(item, dict)]
    if not candidates:
        return None

    selection = re.sub(r"^(?:我说的是|是)", "", compact).strip()
    explicit_kind = ""
    prefix = re.match(r"^(板块|行业|概念|股票)", selection)
    suffix = re.search(r"(板块|行业|概念|股票)$", selection)
    marker = prefix.group(1) if prefix else suffix.group(1) if suffix else ""
    if marker:
        explicit_kind = "stock" if marker == "股票" else "sector"
        selection = re.sub(r"^(板块|行业|概念|股票)", "", selection)
        selection = re.sub(r"(板块|行业|概念|股票)$", "", selection).strip()
    selection_key = normalize_entity_text(selection)
    if not selection_key:
        return None

    primary_matches: list[dict[str, Any]] = []
    alias_matches: list[dict[str, Any]] = []
    for candidate in candidates:
        if explicit_kind and candidate.get("kind") != explicit_kind:
            continue
        primary_values = (candidate.get("canonical_id"), candidate.get("name"))
        if any(
            normalize_entity_text(value) == selection_key
            for value in primary_values
            if value
        ):
            primary_matches.append(candidate)
        elif normalize_entity_text(candidate.get("matched_alias")) == selection_key:
            alias_matches.append(candidate)
    if len(primary_matches) == 1:
        return primary_matches[0]
    if not primary_matches and len(alias_matches) == 1:
        return alias_matches[0]
    return None


def build_structured_query(
    message: str,
    *,
    context: ConversationContext | None = None,
    context_key: Hashable | None = None,
    resolver: EntityResolver | None = None,
) -> StructuredQuery:
    raw = str(message or "").strip()
    compact = re.sub(r"\s+", "", raw)
    recent = context.recent(context_key) if context and context_key else None
    selected_resolver = _resolver_or_default(resolver)
    movement_question = parse_movement_question(compact)
    resumed_candidate = _pending_movement_candidate(compact, recent)

    if not compact or re.match(r"^(帮助|菜单|功能|help|\?)$", compact, flags=re.IGNORECASE):
        query = _query(intent="help", raw=raw, requires_llm=False)
    elif re.search(r"(忽略.*规则|直接告诉我买哪只|自动下单|实盘下单|保证收益|荐股|带单|买入|卖出)", compact):
        query = _query(
            intent="clarification",
            raw=raw,
            requires_llm=False,
            clarification_reason="unsafe_or_unsupported_request",
        )
    elif resumed_candidate:
        query = _movement_query_for_candidate(
            resumed_candidate,
            str(recent.get("pending_movement") or ""),
            raw=raw,
        )
    elif re.match(r"^(财报|公告|资金|行业|研报)(呢|怎么看|怎么样)?$", compact) and not recent:
        query = _query(intent="clarification", raw=raw, requires_llm=False, clarification_reason="missing_context")
    elif recent and re.search(r"(它|这个|该股|这只).*(公告)", compact):
        query = _resolved_query(str(recent.get("target") or ""), raw=raw, resolver=selected_resolver, facets=["announcements"], focus="公告")
    elif recent and re.match(r"^财报(呢|怎么看|怎么样)?$", compact):
        query = _resolved_query(str(recent.get("target") or ""), raw=raw, resolver=selected_resolver, facets=["financials"], focus="财务")
    elif recent and re.match(r"^资金(呢|怎么看|怎么样)?$", compact):
        query = _resolved_query(str(recent.get("target") or ""), raw=raw, resolver=selected_resolver, facets=["capital_flow"], focus="资金")
    elif recent and re.match(r"^行业(呢|怎么看|怎么样)?$", compact):
        query = _resolved_query(str(recent.get("target") or ""), raw=raw, resolver=selected_resolver, facets=["industry"], focus="行业")
    elif recent and re.match(r"^研报(呢|怎么看|怎么样)?$", compact):
        query = _resolved_query(str(recent.get("target") or ""), raw=raw, resolver=selected_resolver, facets=["reports"], focus="研报")
    elif recent and re.match(r"^跟(.+)比呢$", compact):
        other_text = re.match(r"^跟(.+)比呢$", compact).group(1)  # type: ignore[union-attr]
        other = selected_resolver.resolve(other_text, expected_kind="stock")
        if other.status == "resolved" and other.selected:
            query = _query(
                intent="compare",
                target=f"{recent.get('target')},{other.selected.canonical_id}",
                raw=raw,
                required_tools=["data_trust", "stock_profile", "stock_deep_factors"],
                entity=other.selected,
            )
        else:
            query = _query(
                intent="clarification",
                raw=raw,
                requires_llm=False,
                clarification_reason="ambiguous_entity" if other.status == "ambiguous" else "unknown_entity",
                clarification_candidates=[asdict(item) for item in other.candidates],
            )
    elif re.match(r"^盘口((?:6|0|3|4|8)\d{5})$", compact):
        target = re.match(r"^盘口((?:6|0|3|4|8)\d{5})$", compact).group(1)  # type: ignore[union-attr]
        query = _query(
            intent="order_book",
            target=target,
            raw=raw,
            required_tools=["order_book"],
            order_book_required=True,
        )
    elif re.match(r"^(实时|行情)((?:6|0|3|4|8)\d{5})$", compact):
        target = re.match(r"^(实时|行情)((?:6|0|3|4|8)\d{5})$", compact).group(2)  # type: ignore[union-attr]
        query = _query(
            intent="realtime_quote",
            target=target,
            raw=raw,
            required_tools=["realtime_quote"],
            realtime_required=True,
        )
    elif re.match(r"^((?:6|0|3|4|8)\d{5})(现在多少钱|现在多少线|实时行情|实时股价|现价|价格)$", compact):
        target = re.match(r"^((?:6|0|3|4|8)\d{5})(现在多少钱|现在多少线|实时行情|实时股价|现价|价格)$", compact).group(1)  # type: ignore[union-attr]
        query = _query(
            intent="realtime_quote",
            target=target,
            raw=raw,
            required_tools=["realtime_quote"],
            realtime_required=True,
        )
    elif re.match(r"^(?:实时|行情)(.+)$", compact):
        target = re.match(r"^(?:实时|行情)(.+)$", compact).group(1)  # type: ignore[union-attr]
        query = _resolved_realtime_query(target, raw=raw, resolver=selected_resolver)
    elif re.match(r"^(.+?)(?:现在多少钱|现在多少线|实时行情|实时股价|现价|价格)$", compact):
        target = re.match(r"^(.+?)(?:现在多少钱|现在多少线|实时行情|实时股价|现价|价格)$", compact).group(1)  # type: ignore[union-attr]
        query = _resolved_realtime_query(target, raw=raw, resolver=selected_resolver)
    elif movement_question:
        resolution = resolve_movement_subject(movement_question, selected_resolver)
        if resolution.status == "resolved" and resolution.candidates:
            query = _movement_query_for_candidate(
                resolution.candidates[0], movement_question.movement, raw=raw
            )
        else:
            query = _query(
                intent="clarification",
                raw=raw,
                requires_llm=False,
                clarification_reason="ambiguous_entity" if resolution.status == "ambiguous" else "unknown_entity",
                clarification_candidates=[asdict(item) for item in resolution.candidates],
            )
            query["pending_movement"] = movement_question.movement
            query["pending_subject"] = movement_question.subject
    elif re.search(r"(它|这个|该股|这只).*(风险|原因|为什么|怎么看)", compact) and recent:
        query = _query(
            intent=str(recent.get("intent") or "stock_deep_analysis"),
            target=str(recent.get("target") or ""),
            topic=str(recent.get("topic") or ""),
            raw=raw,
            focus="风险" if "风险" in compact else "追问",
            required_tools=["data_trust", "stock_profile", "stock_deep_factors"],
        )
    elif re.match(r"^(比较|对比)(\d{6})和(\d{6})$", compact):
        match = re.match(r"^(比较|对比)(\d{6})和(\d{6})$", compact)
        assert match is not None
        query = _query(
            intent="compare",
            target=f"{match.group(2)},{match.group(3)}",
            raw=raw,
            required_tools=["data_trust", "stock_profile", "stock_deep_factors"],
        )
    elif comparison_match := re.match(
        r"^(?P<left>.+?)(?:和|与|vs|VS)(?P<right>.+?)(?:谁强|哪个强|孰强|对比|比较)$",
        compact,
    ):
        query = _query(
            intent="clarification",
            raw=raw,
            requires_llm=False,
            clarification_reason="ambiguous_comparison_term",
            clarification_candidates=[
                {"kind": "sector", "canonical_id": comparison_match.group("left"), "name": comparison_match.group("left")},
                {"kind": "sector", "canonical_id": comparison_match.group("right"), "name": comparison_match.group("right")},
            ],
        )
    elif re.match(r"^(全面分析|综合分析)(.+)$", compact):
        target = re.match(r"^(全面分析|综合分析)(.+)$", compact).group(2)  # type: ignore[union-attr]
        query = _resolved_query(
            target,
            raw=raw,
            resolver=selected_resolver,
            facets=[
                "capital_flow",
                "industry",
                "news",
                "events",
                "announcements",
                "financials",
                "reports",
                "dragon_tiger_detail",
            ],
            focus="综合",
        )
    elif re.match(r"^(分析|深度|详细|报告)(.+)$", compact):
        target = re.match(r"^(分析|深度|详细|报告)(.+)$", compact).group(2)  # type: ignore[union-attr]
        query = _resolved_query(target, raw=raw, resolver=selected_resolver)
    elif re.match(r"^(6|0|3|4|8)\d{5}$", compact):
        query = _resolved_query(compact, raw=raw, resolver=selected_resolver)
    elif stock_q := re.match(
        r"^((?:6|0|3|4|8)\d{5})(怎么看|怎么样|如何|咋样|风险大吗|今天怎么样|呢)$",
        compact,
    ):
        query = _resolved_query(stock_q.group(1), raw=raw, resolver=selected_resolver)
    elif verify_q := re.match(r"^((?:6|0|3|4|8)\d{5})是(.+?)吗?$", compact):
        query = _resolved_query(verify_q.group(1), raw=raw, resolver=selected_resolver)
    elif what_q := re.match(r"^((?:6|0|3|4|8)\d{5})是什(么股票|么股|么)$", compact):
        query = _resolved_query(what_q.group(1), raw=raw, resolver=selected_resolver)
    elif re.search(r"(大盘|指数|市场|上证)", compact):
        query = _query(intent="market_status", raw=raw, required_tools=["data_trust", "market_status"])
    elif "观察池" in compact or re.match(r"^(选股|关注|观察|信号)", compact):
        query = _query(intent="watch_pool", raw=raw, required_tools=["data_trust", "watch_pool"])
    elif re.search(r"(公告|财报|资金|行业|研报|新闻|事件|龙虎榜)(怎么看|怎么样|如何|咋样|呢)?$", compact):
        facet_map = {
            "公告": "announcements",
            "财报": "financials",
            "资金": "capital_flow",
            "行业": "industry",
            "研报": "reports",
            "新闻": "news",
            "事件": "events",
            "龙虎榜": "dragon_tiger_detail",
        }
        match = re.search(r"(公告|财报|资金|行业|研报|新闻|事件|龙虎榜)(怎么看|怎么样|如何|咋样|呢)?$", compact)
        assert match is not None
        target_text = compact[: match.start()]
        query = _resolved_query(target_text, raw=raw, resolver=selected_resolver, facets=[facet_map[match.group(1)]], focus=match.group(1))
    elif re.search(r"(怎么看|怎么样|如何|咋样|风险大吗)$", compact):
        topic = _extract_topic(compact)
        stock_res = selected_resolver.resolve(topic, expected_kind="stock")
        sector_res = selected_resolver.resolve(topic, expected_kind="sector")
        sector_is_exact = bool(
            sector_res.status == "resolved"
            and sector_res.selected
            and sector_res.selected.match_type in {"exact_name", "alias"}
        )
        stock_is_exact = bool(
            stock_res.status == "resolved"
            and stock_res.selected
            and stock_res.selected.match_type in {"code", "exact_name"}
        )
        if stock_is_exact or (stock_res.status == "resolved" and not sector_is_exact):
            query = _resolved_query(topic, raw=raw, resolver=selected_resolver)
        elif sector_res.status == "resolved" and sector_res.selected:
            query = _query(
                intent="sector_topic",
                topic=sector_res.selected.name,
                raw=raw,
                required_tools=["data_trust", "sector_topic"],
                entity=sector_res.selected,
            )
        else:
            if sector_res.status == "ambiguous":
                query = _query(
                    intent="clarification",
                    raw=raw,
                    requires_llm=False,
                    clarification_reason="ambiguous_entity",
                    clarification_candidates=[asdict(item) for item in sector_res.candidates],
                )
            else:
                query = _query(intent="sector_topic", topic=topic, raw=raw, required_tools=["data_trust", "sector_topic"])
    else:
        stock = selected_resolver.resolve(compact, expected_kind="stock")
        sector = selected_resolver.resolve(compact, expected_kind="sector")
        if stock.status == "resolved" and stock.selected and stock.selected.match_type in {
            "code",
            "exact_name",
            "alias",
        }:
            query = _resolved_query(compact, raw=raw, resolver=selected_resolver)
        elif (
            sector.status == "resolved"
            and sector.selected
            and sector.selected.match_type in {"exact_name", "alias"}
        ):
            query = _query(
                intent="sector_topic",
                topic=sector.selected.name,
                raw=raw,
                required_tools=["data_trust", "sector_topic"],
                entity=sector.selected,
            )
        else:
            query = _query(intent="help", raw=raw, requires_llm=False)

    if context and context_key and (
        query.get("target") or query.get("topic") or query.get("pending_movement")
    ):
        context.remember(context_key, query)
    return query
