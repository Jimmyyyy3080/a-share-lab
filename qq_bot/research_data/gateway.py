"""Cached, failure-isolated gateway for all research-domain adapters."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from qq_bot.research_data.announcements import AnnouncementsAdapter
from qq_bot.research_data.base import DomainEvidence
from qq_bot.research_data.cache import AtomicResearchCache
from qq_bot.research_data.capital_flow import CapitalFlowAdapter
from qq_bot.research_data.concept_hit import ConceptHitAdapter
from qq_bot.research_data.corporate_events import CorporateEventsAdapter
from qq_bot.research_data.dragon_tiger import DragonTigerAdapter
from qq_bot.research_data.dragon_tiger_detail import DragonTigerDetailAdapter
from qq_bot.research_data.endpoint_coverage import build_endpoint_coverage
from qq_bot.research_data.financials import FinancialsAdapter
from qq_bot.research_data.industry import IndustryAdapter
from qq_bot.research_data.investor_interaction import InvestorInteractionAdapter
from qq_bot.research_data.limit_up_sentiment import LimitUpSentimentAdapter
from qq_bot.research_data.market_heat import MarketHeatAdapter
from qq_bot.research_data.news import GlobalNewsAdapter, StockNewsAdapter
from qq_bot.research_data.northbound import NorthboundAdapter
from qq_bot.research_data.rate_limit import EastmoneyRequester
from qq_bot.research_data.reports import ReportsAdapter
from qq_bot.research_data.sector_flow import SectorFlowAdapter, filter_sector_flow_records
from qq_bot.research_data.strong_stocks import StrongStocksAdapter


DEFAULT_TTLS = {
    "announcements": 1800,
    "financials": 86400,
    "capital_flow": 1800,
    "industry": 1800,
    "reports": 21600,
    "sector_flow": 180,
    "northbound": 180,
    "dragon_tiger": 1800,
    "dragon_tiger_detail": 1800,
    "strong_stocks": 600,
    "limit_up_sentiment": 120,
    "market_heat": 120,
    "investor_interaction": 1800,
    "concept_hit": 1800,
    "stock_events": 21600,
    "stock_news": 1800,
    "global_news": 180,
}

DEFAULT_STALE_LIMITS = {
    # Stale cache remains dated evidence, not a substitute for a fresh quote.
    # The usable horizon follows the domain's information half-life so a brief
    # source outage does not erase already collected announcements, financials
    # and research records from the answer.
    "announcements": 2_592_000,       # 30 days
    "financials": 10_368_000,         # 120 days (quarterly data)
    "capital_flow": 864_000,          # 10 days
    "industry": 2_592_000,            # 30 days
    "reports": 2_592_000,             # 30 days
    "sector_flow": 864_000,           # 10 days
    "northbound": 864_000,            # 10 days
    "dragon_tiger": 2_592_000,        # 30 days
    "dragon_tiger_detail": 2_592_000, # 30 days
    "strong_stocks": 432_000,         # 5 days
    "limit_up_sentiment": 432_000,    # 5 days
    "market_heat": 259_200,            # 3 days
    "investor_interaction": 2_592_000,# 30 days
    "concept_hit": 2_592_000,         # 30 days
    "stock_events": 7_776_000,        # 90 days
    "stock_news": 1_209_600,          # 14 days
    "global_news": 259_200,            # 3 days
}


class ResearchDataGateway:
    def __init__(
        self,
        *,
        adapters: dict[str, Any],
        cache: AtomicResearchCache,
        ttl_seconds: dict[str, int] | None = None,
        stale_limit_seconds: dict[str, int] | None = None,
        query_version: str = "v1",
        eastmoney_requester: EastmoneyRequester | None = None,
    ) -> None:
        self.adapters = dict(adapters)
        self.cache = cache
        self.ttl_seconds = {**DEFAULT_TTLS, **(ttl_seconds or {})}
        self.stale_limit_seconds = {**DEFAULT_STALE_LIMITS, **(stale_limit_seconds or {})}
        self.query_version = query_version
        self.eastmoney_requester = eastmoney_requester

    def _stale_is_usable(self, evidence: DomainEvidence, domain: str) -> bool:
        try:
            fetched = datetime.fromisoformat(evidence.fetched_at.replace("Z", "+00:00"))
            if fetched.tzinfo is None:
                fetched = fetched.replace(tzinfo=timezone.utc)
            now = self.cache.now_fn()
            if now.tzinfo is None:
                now = now.replace(tzinfo=timezone.utc)
            age = (now.astimezone(timezone.utc) - fetched.astimezone(timezone.utc)).total_seconds()
            return age <= int(self.stale_limit_seconds.get(domain, self.ttl_seconds.get(domain, 0) * 24))
        except ValueError:
            return False

    @staticmethod
    def _fetched_at_timestamp(evidence: DomainEvidence) -> float:
        try:
            fetched = datetime.fromisoformat(evidence.fetched_at.replace("Z", "+00:00"))
            if fetched.tzinfo is None:
                fetched = fetched.replace(tzinfo=timezone.utc)
            return fetched.astimezone(timezone.utc).timestamp()
        except ValueError:
            return float("-inf")

    def _shared_cache_target(
        self,
        domain: str,
        target: str,
        *,
        ttl_seconds: int,
        allow_stale: bool,
        stale_flag: str,
    ) -> DomainEvidence | None:
        if domain != "sector_flow" or target == "all":
            return None
        shared = self.cache.get(
            domain,
            "all",
            self.query_version,
            ttl_seconds=ttl_seconds,
            allow_stale=allow_stale,
        )
        if shared.evidence is None or shared.status not in {"fresh", "stale"}:
            return None
        if shared.status == "stale" and not self._stale_is_usable(shared.evidence, domain):
            return None
        records = filter_sector_flow_records(shared.evidence.records, target)
        if not records:
            return None
        flags = set(shared.evidence.quality_flags) | {"shared_all_cache"}
        is_stale = shared.status == "stale"
        if is_stale:
            flags.add(stale_flag)
        return replace(
            shared.evidence,
            target=target,
            status="degraded" if is_stale else shared.evidence.status,
            records=records,
            stale=is_stale,
            cache_hit=True,
            quality_flags=sorted(flags),
            metadata={
                **shared.evidence.metadata,
                "derived_from_cache_target": "all",
                "requested_target": target,
            },
        )

    def _with_local_membership(
        self,
        domain: str,
        target: str,
        evidence: DomainEvidence | None = None,
    ) -> DomainEvidence | None:
        if domain != "industry" or target == "all":
            return evidence
        adapter = self.adapters.get(domain)
        loader = getattr(adapter, "local_membership", None)
        if not callable(loader):
            return evidence
        try:
            membership = loader(target)
        except Exception:
            membership = {}
        if not isinstance(membership, dict) or not membership.get("boards"):
            return evidence
        if evidence is not None and any(
            row.get("record_type") == "stock_membership"
            for row in evidence.records
            if isinstance(row, dict)
        ):
            return evidence
        flags = set(evidence.quality_flags if evidence is not None else [])
        flags.add("local_membership_fallback")
        if evidence is not None:
            return replace(
                evidence,
                status="degraded",
                records=[membership, *evidence.records],
                quality_flags=sorted(flags),
            )
        fetched_at = str(membership.get("fetched_at") or "")
        return DomainEvidence(
            domain,
            target,
            "degraded",
            records=[membership],
            source=str(membership.get("source") or "local_membership_artifact"),
            as_of=fetched_at[:10],
            fetched_at=fetched_at,
            quality_flags=sorted(flags),
        )

    def query(self, domain: str, target: str = "", *, force_refresh: bool = False) -> DomainEvidence:
        normalized_domain = str(domain or "").strip().lower()
        normalized_target = str(target or "").strip() or "all"
        adapter = self.adapters.get(normalized_domain)
        if adapter is None:
            return DomainEvidence(
                normalized_domain or "unknown",
                normalized_target,
                "unavailable",
                error=f"Research domain {normalized_domain or 'unknown'} is not enabled.",
                quality_flags=["deferred_endpoint"],
            )
        ttl = int(self.ttl_seconds.get(normalized_domain, 3600))
        if not force_refresh:
            cached = self.cache.get(normalized_domain, normalized_target, self.query_version, ttl_seconds=ttl)
            if cached.status == "fresh" and cached.evidence is not None:
                return cached.evidence
            shared_fresh = self._shared_cache_target(
                normalized_domain,
                normalized_target,
                ttl_seconds=ttl,
                allow_stale=False,
                stale_flag="source_failed_stale_fallback",
            )
            if shared_fresh is not None:
                return shared_fresh
        stale_read = self.cache.get(
            normalized_domain,
            normalized_target,
            self.query_version,
            ttl_seconds=ttl,
            allow_stale=True,
        )
        try:
            evidence = adapter.fetch(normalized_target if normalized_target != "all" else "")
        except Exception as exc:
            evidence = DomainEvidence(normalized_domain, normalized_target, "failed", error=str(exc))
        if evidence.status in {"ok", "empty", "degraded"}:
            cache_evidence = evidence
            if len(evidence.records) > self.cache.max_records:
                flags = sorted(set(evidence.quality_flags) | {"cache_truncated"})
                evidence = replace(evidence, quality_flags=flags)
                cache_evidence = replace(
                    evidence,
                    records=evidence.records[: self.cache.max_records],
                )
            try:
                self.cache.put(normalized_domain, normalized_target, self.query_version, cache_evidence)
            except ValueError:
                evidence = replace(
                    evidence,
                    status="degraded" if evidence.records else evidence.status,
                    quality_flags=sorted(set(evidence.quality_flags) | {"cache_write_failed"}),
                )
            return evidence
        if (
            stale_read.status == "stale"
            and stale_read.evidence is not None
            and self._stale_is_usable(stale_read.evidence, normalized_domain)
        ):
            flags = sorted(set(stale_read.evidence.quality_flags) | {"source_failed_stale_fallback"})
            return replace(stale_read.evidence, status="degraded", stale=True, cache_hit=True, quality_flags=flags)
        shared_stale = self._shared_cache_target(
            normalized_domain,
            normalized_target,
            ttl_seconds=ttl,
            allow_stale=True,
            stale_flag="source_failed_stale_fallback",
        )
        if shared_stale is not None:
            return shared_stale
        return evidence

    def query_cached(self, domain: str, target: str = "") -> DomainEvidence:
        """Read usable cached evidence without refreshing a remote source."""
        normalized_domain = str(domain or "").strip().lower()
        normalized_target = str(target or "").strip() or "all"
        if normalized_domain not in self.adapters:
            return DomainEvidence(
                normalized_domain or "unknown",
                normalized_target,
                "unavailable",
                error=f"Research domain {normalized_domain or 'unknown'} is not enabled.",
            )
        ttl = int(self.ttl_seconds.get(normalized_domain, 3600))
        cached = self.cache.get(
            normalized_domain,
            normalized_target,
            self.query_version,
            ttl_seconds=ttl,
        )
        if cached.status == "fresh" and cached.evidence is not None:
            return self._with_local_membership(
                normalized_domain,
                normalized_target,
                cached.evidence,
            ) or cached.evidence
        shared_fresh = self._shared_cache_target(
            normalized_domain,
            normalized_target,
            ttl_seconds=ttl,
            allow_stale=False,
            stale_flag="cache_only_stale",
        )
        if shared_fresh is not None:
            return shared_fresh
        stale = self.cache.get(
            normalized_domain,
            normalized_target,
            self.query_version,
            ttl_seconds=ttl,
            allow_stale=True,
        )
        exact_stale: DomainEvidence | None = None
        if (
            stale.status == "stale"
            and stale.evidence is not None
            and self._stale_is_usable(stale.evidence, normalized_domain)
        ):
            flags = sorted(set(stale.evidence.quality_flags) | {"cache_only_stale"})
            exact_stale = replace(
                stale.evidence,
                status="degraded",
                stale=True,
                cache_hit=True,
                quality_flags=flags,
            )
        shared = self._shared_cache_target(
            normalized_domain,
            normalized_target,
            ttl_seconds=ttl,
            allow_stale=True,
            stale_flag="cache_only_stale",
        )
        stale_candidates = [item for item in (exact_stale, shared) if item is not None]
        if stale_candidates:
            selected = max(stale_candidates, key=self._fetched_at_timestamp)
            return self._with_local_membership(
                normalized_domain,
                normalized_target,
                selected,
            ) or selected
        local_membership = self._with_local_membership(
            normalized_domain,
            normalized_target,
        )
        if local_membership is not None:
            return local_membership
        return DomainEvidence(
            normalized_domain,
            normalized_target,
            "unavailable",
            error=f"No usable cached evidence for {normalized_domain}.",
            quality_flags=["cache_miss"],
        )

    def health(self) -> dict[str, Any]:
        return {
            "enabled_domains": sorted(self.adapters),
            "cache_root": str(self.cache.root),
            "eastmoney": self.eastmoney_requester.health() if self.eastmoney_requester else {"source": "eastmoney", "status": "not_configured"},
            "endpoint_coverage": build_endpoint_coverage(set(self.adapters)),
        }


def create_default_gateway() -> ResearchDataGateway:
    import requests

    from qq_bot.config import (
        OUTPUTS_DIR,
        RESEARCH_DATA_CACHE_DIR,
        RESEARCH_DATA_CACHE_MAX_RECORDS,
        RESEARCH_DATA_EASTMONEY_COOLDOWN_SECONDS,
        RESEARCH_DATA_EASTMONEY_MIN_INTERVAL_SECONDS,
        RESEARCH_DATA_EASTMONEY_STATE_PATH,
        RESEARCH_DATA_LOCK_WAIT_SECONDS,
        RESEARCH_DATA_RETRY_ATTEMPTS,
        RESEARCH_DATA_TIMEOUT_SECONDS,
    )

    session = requests.Session()
    requester = EastmoneyRequester(
        session=session,
        state_path=RESEARCH_DATA_EASTMONEY_STATE_PATH,
        min_interval=RESEARCH_DATA_EASTMONEY_MIN_INTERVAL_SECONDS,
        timeout_seconds=RESEARCH_DATA_TIMEOUT_SECONDS,
        retries=RESEARCH_DATA_RETRY_ATTEMPTS,
        cooldown_seconds=RESEARCH_DATA_EASTMONEY_COOLDOWN_SECONDS,
        lock_wait_seconds=RESEARCH_DATA_LOCK_WAIT_SECONDS,
    )
    adapters = {
        "announcements": AnnouncementsAdapter(session, timeout_seconds=RESEARCH_DATA_TIMEOUT_SECONDS),
        "financials": FinancialsAdapter(session, timeout_seconds=RESEARCH_DATA_TIMEOUT_SECONDS),
        "capital_flow": CapitalFlowAdapter(requester),
        "industry": IndustryAdapter(
            requester,
            local_fallback_path=OUTPUTS_DIR / "eastmoney_concept_board_summary.csv",
            local_membership_path=OUTPUTS_DIR / "eastmoney_concept_membership.csv",
        ),
        "reports": ReportsAdapter(requester),
        "sector_flow": SectorFlowAdapter(requester),
        "northbound": NorthboundAdapter(session, timeout_seconds=RESEARCH_DATA_TIMEOUT_SECONDS),
        "dragon_tiger": DragonTigerAdapter(requester),
        "dragon_tiger_detail": DragonTigerDetailAdapter(requester),
        "strong_stocks": StrongStocksAdapter(session, timeout_seconds=RESEARCH_DATA_TIMEOUT_SECONDS),
        "limit_up_sentiment": LimitUpSentimentAdapter(
            requester,
            session,
            timeout_seconds=RESEARCH_DATA_TIMEOUT_SECONDS,
        ),
        "market_heat": MarketHeatAdapter(
            requester,
            session,
            timeout_seconds=RESEARCH_DATA_TIMEOUT_SECONDS,
        ),
        "investor_interaction": InvestorInteractionAdapter(
            session,
            timeout_seconds=RESEARCH_DATA_TIMEOUT_SECONDS,
        ),
        "concept_hit": ConceptHitAdapter(
            requester,
            session,
            timeout_seconds=RESEARCH_DATA_TIMEOUT_SECONDS,
            local_mapping_path=OUTPUTS_DIR / "stock_concept_mapping.json",
        ),
        "stock_events": CorporateEventsAdapter(requester),
        "stock_news": StockNewsAdapter(requester),
        "global_news": GlobalNewsAdapter(requester),
    }
    return ResearchDataGateway(
        adapters=adapters,
        cache=AtomicResearchCache(
            RESEARCH_DATA_CACHE_DIR,
            max_records=RESEARCH_DATA_CACHE_MAX_RECORDS,
        ),
        eastmoney_requester=requester,
    )
