"""Local-first tool registry for QQ bot agent workflows."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from qq_bot import data_service as ds
from qq_bot.data_contracts import normalize_trust_state
from qq_bot.config import OUTPUTS_DIR
from qq_bot.config import QQ_BOT_MARKET_NEWS_CACHE_PATH, QQ_BOT_RESEARCH_DATA_ENABLED
from qq_bot.hybrid_market_data import create_hybrid_market_data_service
from qq_bot.quant_feature_engine import build_market_sentiment
from qq_bot.realtime_adapters import create_realtime_adapter
from qq_bot.research_data.gateway import create_default_gateway
from qq_bot.sector_evidence import (
    build_sector_realtime_snapshot,
    load_sector_definition,
    load_sector_news_context,
)


@dataclass
class ToolResult:
    tool_name: str
    target: str = ""
    status: str = "empty"
    data: dict[str, Any] = field(default_factory=dict)
    sources: list[str] = field(default_factory=list)
    latest_trade_date: str = ""
    reason: str = ""
    fetched_at: str = ""
    market_session: str = ""
    freshness: str = "unknown"
    completeness: float = 0.0
    fallback_used: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class LocalTool:
    def __init__(self, name: str, handler: Callable[[str], ToolResult]):
        self.name = name
        self.handler = handler

    def run(self, target: str = "") -> ToolResult:
        try:
            result = self.handler(target)
        except Exception as exc:
            return ToolResult(self.name, target, "failed", reason=str(exc))
        result.tool_name = self.name
        if target and not result.target:
            result.target = target
        return result


class SnapshottingTool:
    """Persist successful tool results and provide a trusted local fallback."""

    def __init__(self, tool: LocalTool, store: Any):
        self.tool = tool
        self.store = store
        self.name = tool.name

    def run(self, target: str = "") -> ToolResult:
        result = self.tool.run(target)
        if result.status in {"ok", "degraded"} and result.data:
            meta = {
                "sources": list(result.sources),
                "as_of": result.latest_trade_date,
                "fetched_at": result.fetched_at,
                "market_session": result.market_session,
                "trust_state": normalize_trust_state(result.status),
                "freshness": result.freshness,
                "completeness": result.completeness,
            }
            try:
                self.store.write(self.name, target, result.data, meta)
            except (OSError, TypeError, ValueError):
                pass
            return result

        snapshot = self.store.read_latest(self.name, target)
        if not snapshot:
            return result
        payload = snapshot.get("payload") or {}
        meta = snapshot.get("meta") or {}
        sources = meta.get("sources") or []
        if isinstance(sources, str):
            sources = [sources]
        return ToolResult(
            tool_name=self.name,
            target=target,
            status="degraded",
            data=dict(payload),
            sources=[str(source) for source in sources if source],
            latest_trade_date=str(meta.get("as_of") or ""),
            reason="实时数据不可用，已使用最近可信快照。",
            fetched_at=str(meta.get("fetched_at") or ""),
            market_session=str(meta.get("market_session") or ""),
            freshness="stale",
            completeness=float(meta.get("completeness") or 0.0),
            fallback_used=True,
        )


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, LocalTool] = {}

    def register(self, tool: LocalTool) -> None:
        self._tools[tool.name] = tool

    def run(self, name: str, target: str = "") -> ToolResult:
        tool = self._tools.get(name)
        if not tool:
            return ToolResult(name, target, "failed", reason=f"工具未注册：{name}")
        return tool.run(target)

    def names(self) -> list[str]:
        return sorted(self._tools)


def _sources_from(data: dict[str, Any], fallback: str) -> list[str]:
    sources = data.get("sources") or [fallback]
    return sorted({str(source) for source in sources if source})


def _latest_from(data: dict[str, Any]) -> str:
    return str(data.get("latest_trade_date") or data.get("report_date") or "")


def _result(name: str, target: str, data: dict[str, Any] | None, fallback_source: str) -> ToolResult:
    payload = data or {}
    status = "ok" if payload else "empty"
    reason = "" if payload else "本地数据为空或未命中。"
    return ToolResult(
        tool_name=name,
        target=target,
        status=status,
        data=payload,
        sources=_sources_from(payload, fallback_source) if payload else [fallback_source],
        latest_trade_date=_latest_from(payload),
        reason=reason,
    )


def _data_trust_tool(_: str = "") -> ToolResult:
    data = ds.query_data_trust_status()
    return ToolResult(
        "data_trust",
        "",
        "ok" if data else "failed",
        data,
        _sources_from(data, "data_freshness"),
        _latest_from(data),
        str(data.get("reason") or ""),
    )


def _stock_profile_tool(target: str) -> ToolResult:
    return _result("stock_profile", target, ds.query_stock(target) or {}, "agent_stock_pool")


def _stock_deep_factors_tool(target: str) -> ToolResult:
    return _result("stock_deep_factors", target, ds.query_deep_analysis(target) or {}, "professional_signals")


def _stock_research_snapshot_tool(target: str) -> ToolResult:
    profile = ds.query_stock(target) or {}
    factors = ds.query_deep_analysis(target) or {}
    daily_basis = ds.query_stock_daily_basis(target)
    if not profile and not factors and daily_basis.get("status") != "ok":
        return ToolResult(
            "stock_research_snapshot",
            target,
            "empty",
            reason="本地股票资料和量化因子为空。",
        )
    latest = str(daily_basis.get("as_of") or profile.get("latest_trade_date") or factors.get("latest_trade_date") or "")
    sources = ["agent_stock_pool", "professional_signals"]
    if daily_basis.get("status") == "ok":
        sources.append("full_market_recent_price_cache")
    return ToolResult(
        "stock_research_snapshot",
        target,
        "ok",
        {"profile": profile, "factors": factors, "daily_basis": daily_basis},
        sources,
        latest,
    )


def _market_status_tool(_: str = "") -> ToolResult:
    return _result("market_status", "", ds.query_market_index() or {}, "visual_dashboard_data")


def _sector_topic_tool(target: str) -> ToolResult:
    return _result("sector_topic", target, ds.query_sector_topic(target) or {}, "eastmoney_concept_board_summary")


def _watch_pool_tool(_: str = "") -> ToolResult:
    items = ds.query_rocket_candidates()
    data = {
        "count": len(items),
        "items": items,
        "latest_trade_date": ds.query_data_trust_status().get("latest_trade_date", ""),
        "sources": sorted({str(item.get("source") or "professional_signals") for item in items}) or ["professional_signals"],
    }
    return ToolResult("watch_pool", "", "ok" if items else "empty", data, data["sources"], data["latest_trade_date"])


def _daily_report_tool(_: str = "") -> ToolResult:
    candidates = sorted(OUTPUTS_DIR.glob("a_share_daily_report*.md"), reverse=True)
    path: Path | None = candidates[0] if candidates else None
    if not path:
        return ToolResult("daily_report", "", "empty", sources=["outputs"], reason="未找到本地日报 Markdown。")
    try:
        body = path.read_text(encoding="utf-8")[:1800]
    except Exception as exc:
        return ToolResult("daily_report", "", "failed", sources=["outputs"], reason=str(exc))
    return ToolResult(
        "daily_report",
        "",
        "ok",
        {"path": str(path), "body": body, "sources": ["daily_report"], "latest_trade_date": ""},
        ["daily_report"],
        "",
    )


def _realtime_quote_tool(target: str, market_service: Any) -> ToolResult:
    data = market_service.quotes([target])
    quotes = data.get("quotes") or {}
    sources = sorted({str(item.get("source")) for item in quotes.values() if item.get("source")})
    latest_times = sorted(str(item.get("latest_quote_time") or "") for item in quotes.values() if item.get("latest_quote_time"))
    status = "ok" if quotes else str(data.get("status") or "empty")
    return ToolResult(
        "realtime_quote",
        target,
        status,
        data,
        sources or [str(data.get("source") or "a-stock-data/hybrid")],
        latest_times[-1][:10] if latest_times else "",
        str(data.get("reason") or ""),
    )


def _order_book_tool(target: str, market_service: Any) -> ToolResult:
    data = market_service.order_book(target)
    status = str(data.get("status") or "empty")
    return ToolResult(
        "order_book",
        target,
        status,
        data,
        [str(data.get("source") or "a-stock-data/mootdx")],
        str(data.get("latest_quote_time") or "")[:10],
        str(data.get("reason") or ""),
    )


def _sector_realtime_snapshot_tool(target: str, adapter: Any) -> ToolResult:
    definition = load_sector_definition(target)
    data = build_sector_realtime_snapshot(
        canonical_name=definition.name,
        aliases=list(definition.aliases),
        source_names=list(definition.source_names),
        adapter=adapter,
    )
    status = str(data.get("status") or "empty")
    sources = _sources_from(data, str(data.get("source") or "realtime_sector"))
    return ToolResult(
        "sector_realtime_snapshot",
        target,
        status,
        data if status in {"ok", "degraded"} else {},
        sources,
        str(data.get("latest_quote_time") or "")[:10],
        str(data.get("reason") or ""),
    )


def _sector_news_context_tool(target: str) -> ToolResult:
    definition = load_sector_definition(target)
    data = load_sector_news_context(
        QQ_BOT_MARKET_NEWS_CACHE_PATH,
        definition.name,
        list(definition.aliases),
        list(definition.source_names),
    )
    status = str(data.get("status") or "empty")
    item_sources = [
        str(item.get("source_id") or "")
        for item in data.get("items") or []
        if isinstance(item, dict) and item.get("source_id")
    ]
    return ToolResult(
        "sector_news_context",
        target,
        status,
        data,
        sorted(set(item_sources)) or [str(data.get("source") or "market_news_cache")],
        str(data.get("target_date") or ""),
        str(data.get("reason") or ""),
    )


def _market_sentiment_tool(_: str = "") -> ToolResult:
    raw = ds.query_limit_up_down() or {}
    rows: list[dict[str, Any]] = []
    for item in raw.get("limit_up") or []:
        rows.append({**dict(item), "is_limit_up": True, "hit_limit_up": True})
    for item in raw.get("failed_limit") or raw.get("failed_limit_up") or []:
        rows.append({**dict(item), "is_limit_up": False, "hit_limit_up": True})
    for item in raw.get("limit_down") or []:
        rows.append({**dict(item), "is_limit_down": True})
    for item in raw.get("previous_limit_up") or []:
        rows.append({**dict(item), "prior_limit_up": True})
    data = build_market_sentiment(rows)
    data.update(
        {
            "latest_trade_date": str(raw.get("latest_trade_date") or ""),
            "sources": list(raw.get("sources") or ["daily_strategy_observation"]),
        }
    )
    return _result("market_sentiment", "", data, "daily_strategy_observation")


def _research_tool(
    tool_name: str,
    domain: str,
    target: str,
    gateway: Any | None,
    *,
    cache_only: bool = False,
) -> ToolResult:
    if gateway is None:
        return ToolResult(tool_name, target, "unavailable", reason=f"研究数据域未启用：{domain}")
    if cache_only:
        query_cached = getattr(gateway, "query_cached", None)
        if not callable(query_cached):
            return ToolResult(
                tool_name,
                target,
                "unavailable",
                reason=f"研究缓存接口未启用：{domain}",
            )
        evidence = query_cached(domain, target)
    else:
        evidence = gateway.query(domain, target)
    data = evidence.to_dict()
    return ToolResult(
        tool_name,
        target,
        evidence.status,
        data,
        [evidence.source] if evidence.source else [],
        evidence.as_of,
        evidence.error,
    )


def _limit_up_sentiment_tool(
    target: str,
    gateway: Any | None,
    *,
    cache_only: bool = False,
) -> ToolResult:
    result = _research_tool(
        "limit_up_sentiment",
        "limit_up_sentiment",
        target,
        gateway,
        cache_only=cache_only,
    )
    if result.status not in {"ok", "degraded"}:
        return result
    envelope = dict(result.data)
    metadata = envelope.get("metadata") if isinstance(envelope.get("metadata"), dict) else {}
    metrics = metadata.get("metrics") if isinstance(metadata.get("metrics"), dict) else {}
    result.data = {
        **dict(metrics),
        "records": list(envelope.get("records") or []),
        "latest_trade_date": str(envelope.get("as_of") or result.latest_trade_date),
        "source": str(envelope.get("source") or ""),
        "sources": [str(envelope.get("source") or "")],
        "status": str(envelope.get("status") or result.status),
        "stale": bool(envelope.get("stale")),
        "quality_flags": list(envelope.get("quality_flags") or []),
    }
    return result


def _market_attention_context_tool(
    target: str,
    gateway: Any | None,
    *,
    cache_only: bool = False,
) -> ToolResult:
    if gateway is None:
        return ToolResult("market_attention_context", target, "unavailable", reason="市场关注度数据域未启用。")
    payload: dict[str, Any] = {}
    sources: list[str] = []
    dates: list[str] = []
    statuses: list[str] = []
    for domain in ("market_heat", "investor_interaction", "concept_hit"):
        query_method = getattr(gateway, "query_cached", None) if cache_only else gateway.query
        if not callable(query_method):
            continue
        evidence = query_method(domain, target)
        payload[domain] = evidence.to_dict()
        statuses.append(evidence.status)
        if evidence.source:
            sources.append(evidence.source)
        if evidence.as_of:
            dates.append(evidence.as_of)
    usable = any(status in {"ok", "degraded"} for status in statuses)
    status = "ok" if usable and all(value in {"ok", "empty"} for value in statuses) else "degraded" if usable else "failed"
    return ToolResult(
        "market_attention_context",
        target,
        status,
        payload,
        sorted(set(sources)),
        max(dates, default=""),
        "" if usable else "市场热度、互动与概念数据均不可用。",
    )


def _enrich_industry_with_sector_flow(
    industry: ToolResult,
    gateway: Any | None,
) -> ToolResult:
    query_cached = getattr(gateway, "query_cached", None)
    if not callable(query_cached):
        return industry
    records = industry.data.get("records")
    if not isinstance(records, list):
        return industry
    membership = next(
        (
            item
            for item in records
            if isinstance(item, dict) and item.get("record_type") == "stock_membership"
        ),
        None,
    )
    if not isinstance(membership, dict):
        return industry
    boards = membership.get("boards")
    if not isinstance(boards, list) or not boards:
        return industry
    primary_name = str(
        membership.get("primary_theme")
        or next(
            (
                item.get("name")
                for item in boards
                if isinstance(item, dict) and item.get("name")
            ),
            "",
        )
        or ""
    ).strip()
    if not primary_name:
        return industry
    try:
        sector_evidence = query_cached("sector_flow", primary_name)
    except Exception:
        return industry
    if sector_evidence.status not in {"ok", "degraded"}:
        return industry

    def normalized(value: Any) -> str:
        return (
            str(value or "")
            .strip()
            .replace("板块", "")
            .replace("概念", "")
            .replace("指数", "")
        )

    candidates = [
        item
        for item in sector_evidence.records
        if isinstance(item, dict)
        and (
            str(item.get("sector") or item.get("name") or "").strip() == primary_name
            or normalized(item.get("sector") or item.get("name")) == normalized(primary_name)
        )
    ]
    if not candidates:
        return industry
    flow = candidates[0]
    primary = next(
        (
            item
            for item in boards
            if isinstance(item, dict) and str(item.get("name") or "").strip() == primary_name
        ),
        None,
    )
    if not isinstance(primary, dict):
        return industry
    field_map = {
        "change_pct": "change_pct",
        "main_net_yuan": "main_net_yuan",
        "advancing_count": "up_count",
        "declining_count": "down_count",
        "leader": "lead_stock",
    }
    for source_key, target_key in field_map.items():
        value = flow.get(source_key)
        if value is not None and value != "":
            primary[target_key] = value
    primary["as_of"] = sector_evidence.as_of
    primary["flow_source"] = sector_evidence.source
    if sector_evidence.source:
        industry.sources = sorted(set(industry.sources + [sector_evidence.source]))
    if sector_evidence.as_of:
        industry.latest_trade_date = max(industry.latest_trade_date, sector_evidence.as_of)
    return industry


def _stock_industry_context_tool(
    target: str,
    gateway: Any | None,
    *,
    cache_only: bool = False,
) -> ToolResult:
    industry = _research_tool(
        "stock_industry",
        "industry",
        target,
        gateway,
        cache_only=cache_only,
    )
    if industry.status not in {"ok", "degraded"}:
        return industry
    _enrich_industry_with_sector_flow(industry, gateway)
    attention = _market_attention_context_tool(target, gateway, cache_only=cache_only)
    attention_records: list[dict[str, Any]] = []
    if attention.status in {"ok", "degraded"}:
        for domain, limit in (("market_heat", 1), ("investor_interaction", 3), ("concept_hit", 8)):
            envelope = attention.data.get(domain)
            records = envelope.get("records") if isinstance(envelope, dict) else []
            values = [dict(item) for item in records if isinstance(item, dict)] if isinstance(records, list) else []
            if domain == "investor_interaction":
                answered = [item for item in values if item.get("answered")]
                values = answered or values
            if domain == "concept_hit":
                values.sort(key=lambda item: -float(item.get("heat") or 0))
            for item in values[:limit]:
                item.setdefault("record_type", domain)
                attention_records.append(item)
        existing_records = industry.data.get("records")
        base_records = [dict(item) for item in existing_records if isinstance(item, dict)] if isinstance(existing_records, list) else []
        industry.data.update(attention.data)
        industry.data["records"] = attention_records + base_records
        industry.sources = sorted(set(industry.sources + attention.sources))
        industry.latest_trade_date = max(industry.latest_trade_date, attention.latest_trade_date)
        if attention.status == "degraded" and industry.status == "ok":
            industry.status = "degraded"
    sentiment = _limit_up_sentiment_tool("", gateway, cache_only=cache_only)
    if sentiment.status in {"ok", "degraded"}:
        industry.data["limit_up_sentiment"] = dict(sentiment.data)
        sentiment_summary = {
            "record_type": "limit_up_sentiment",
            **{
                key: sentiment.data.get(key)
                for key in (
                    "limit_up_count",
                    "open_board_count",
                    "open_board_rate_pct",
                    "limit_down_count",
                    "previous_promotion_rate_pct",
                    "leading_themes",
                    "leading_stocks",
                    "board_quality",
                )
            },
        }
        industry.data.setdefault("records", []).insert(len(attention_records), sentiment_summary)
        industry.sources = sorted(set(industry.sources + sentiment.sources))
    return industry


def _sector_topic_context_tool(target: str, gateway: Any | None) -> ToolResult:
    result = _sector_topic_tool(target)
    sentiment = _limit_up_sentiment_tool("", gateway, cache_only=True)
    if sentiment.status in {"ok", "degraded"}:
        result.data["limit_up_sentiment"] = dict(sentiment.data)
        result.sources = sorted(set(result.sources + sentiment.sources))
    return result


def create_default_registry(
    *,
    market_service: Any | None = None,
    research_gateway: Any | None = None,
    sector_adapter: Any | None = None,
    cache_only_research: bool = False,
) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(LocalTool("data_trust", _data_trust_tool))
    registry.register(LocalTool("stock_profile", _stock_profile_tool))
    registry.register(LocalTool("stock_deep_factors", _stock_deep_factors_tool))
    registry.register(LocalTool("stock_research_snapshot", _stock_research_snapshot_tool))
    registry.register(LocalTool("market_status", _market_status_tool))
    registry.register(LocalTool("sector_topic", _sector_topic_tool))
    registry.register(LocalTool("watch_pool", _watch_pool_tool))
    registry.register(LocalTool("daily_report", _daily_report_tool))
    service = market_service or create_hybrid_market_data_service()
    registry.register(LocalTool("realtime_quote", lambda target: _realtime_quote_tool(target, service)))
    registry.register(LocalTool("order_book", lambda target: _order_book_tool(target, service)))
    realtime_sector_adapter = sector_adapter or create_realtime_adapter()
    registry.register(
        LocalTool(
            "sector_realtime_snapshot",
            lambda target: _sector_realtime_snapshot_tool(target, realtime_sector_adapter),
        )
    )
    registry.register(LocalTool("sector_news_context", _sector_news_context_tool))
    registry.register(LocalTool("market_sentiment", _market_sentiment_tool))
    gateway = research_gateway
    if gateway is None and QQ_BOT_RESEARCH_DATA_ENABLED:
        gateway = create_default_gateway()
    for tool_name, domain in (
        ("stock_announcements", "announcements"),
        ("stock_financials", "financials"),
        ("stock_capital_flow", "capital_flow"),
        ("stock_reports", "reports"),
        ("sector_flow", "sector_flow"),
        ("northbound_flow", "northbound"),
        ("dragon_tiger", "dragon_tiger"),
        ("stock_dragon_tiger_detail", "dragon_tiger_detail"),
        ("strong_stocks", "strong_stocks"),
        ("market_heat", "market_heat"),
        ("investor_interaction", "investor_interaction"),
        ("concept_hit", "concept_hit"),
        ("stock_events", "stock_events"),
        ("stock_news", "stock_news"),
        ("global_news", "global_news"),
    ):
        registry.register(
            LocalTool(
                tool_name,
                lambda target, name=tool_name, value=domain: _research_tool(
                    name,
                    value,
                    target,
                    gateway,
                    cache_only=cache_only_research,
                ),
            )
        )
    registry.register(
        LocalTool(
            "stock_industry",
            lambda target: _stock_industry_context_tool(
                target,
                gateway,
                cache_only=cache_only_research,
            ),
        )
    )
    registry.register(LocalTool("sector_topic", lambda target: _sector_topic_context_tool(target, gateway)))
    registry.register(
        LocalTool(
            "limit_up_sentiment",
            lambda target: _limit_up_sentiment_tool(
                target,
                gateway,
                cache_only=cache_only_research,
            ),
        )
    )
    registry.register(
        LocalTool(
            "market_attention_context",
            lambda target: _market_attention_context_tool(
                target,
                gateway,
                cache_only=cache_only_research,
            ),
        )
    )
    return registry
