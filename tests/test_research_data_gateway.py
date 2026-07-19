from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from qq_bot.research_data.base import DomainEvidence
from qq_bot.research_data.cache import AtomicResearchCache
from qq_bot.research_data.gateway import ResearchDataGateway, create_default_gateway
from qq_bot.agent_planner import plan_tools
from qq_bot.evidence import build_evidence_pack
from qq_bot.tools import ToolResult, create_default_registry
from scripts.qq_bot_research_data_check import run_check


class ResearchDataGatewayTest(unittest.TestCase):
    def test_default_gateway_cache_can_retain_full_sector_universe(self) -> None:
        gateway = create_default_gateway()

        self.assertGreaterEqual(gateway.cache.max_records, 1000)

    def test_evidence_envelope_has_normalized_contract_and_sanitized_error(self) -> None:
        evidence = DomainEvidence(
            domain="announcements",
            target="300390",
            status="ok",
            records=[{"title": "年度报告", "date": "2026-06-26"}],
            source="cninfo",
            as_of="2026-06-26",
            fetched_at="2026-06-28T12:00:00+08:00",
            stale=False,
            cache_hit=False,
            quality_flags=["metadata_only"],
            error="request failed with token=abcdef1234567890",
        ).to_dict()

        self.assertEqual(evidence["schema_version"], "1.0")
        self.assertEqual(evidence["records"][0]["date"], "2026-06-26")
        self.assertNotIn("abcdef", evidence["error"])
        self.assertIn("[REDACTED]", evidence["error"])

    def test_cache_supports_fresh_hit_and_stale_fallback(self) -> None:
        with TemporaryDirectory() as tmp:
            now = datetime(2026, 6, 28, 12, tzinfo=timezone.utc)
            cache = AtomicResearchCache(Path(tmp), now_fn=lambda: now)
            evidence = DomainEvidence(
                domain="financials",
                target="300390",
                status="ok",
                records=[{"period": "2026-03-31", "eps": 0.5}],
                source="mootdx_finance",
                as_of="2026-03-31",
                fetched_at=(now - timedelta(minutes=10)).isoformat(),
            )
            cache.put("financials", "300390", "v1", evidence)

            fresh = cache.get("financials", "300390", "v1", ttl_seconds=3600)
            stale = cache.get("financials", "300390", "v1", ttl_seconds=60, allow_stale=True)

            self.assertEqual(fresh.status, "fresh")
            self.assertTrue(fresh.evidence.cache_hit)
            self.assertFalse(fresh.evidence.stale)
            self.assertEqual(stale.status, "stale")
            self.assertTrue(stale.evidence.stale)
            self.assertIn("stale_cache", stale.evidence.quality_flags)

    def test_corrupt_cache_is_quarantined_and_secret_keys_are_rejected(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = AtomicResearchCache(root, max_records=2, max_bytes=2048)
            path = cache.path_for("reports", "300390", "v1")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{broken", encoding="utf-8")

            result = cache.get("reports", "300390", "v1", ttl_seconds=60)

            self.assertEqual(result.status, "corrupt")
            self.assertFalse(path.exists())
            self.assertTrue(list(path.parent.glob(path.name + ".corrupt.*")))

            with self.assertRaisesRegex(ValueError, "sensitive"):
                cache.put(
                    "reports",
                    "300390",
                    "v1",
                    DomainEvidence(
                        domain="reports",
                        target="300390",
                        status="ok",
                        records=[{"title": "x", "api_key": "should-never-persist"}],
                        source="fixture",
                    ),
                )

    def test_cache_enforces_record_limit(self) -> None:
        with TemporaryDirectory() as tmp:
            cache = AtomicResearchCache(Path(tmp), max_records=2)
            evidence = DomainEvidence(
                domain="industry",
                target="all",
                status="ok",
                records=[{"name": str(index)} for index in range(3)],
                source="fixture",
            )
            with self.assertRaisesRegex(ValueError, "record limit"):
                cache.put("industry", "all", "v1", evidence)

    def test_gateway_hits_fresh_cache_and_uses_stale_on_source_failure(self) -> None:
        class Adapter:
            domain = "reports"

            def __init__(self) -> None:
                self.calls = 0
                self.fail = False

            def fetch(self, target: str) -> DomainEvidence:
                self.calls += 1
                if self.fail:
                    return DomainEvidence("reports", target, "failed", source="eastmoney", error="timeout")
                return DomainEvidence(
                    "reports",
                    target,
                    "ok",
                    records=[{"title": "研报", "publish_date": "2026-06-26"}],
                    source="eastmoney",
                    as_of="2026-06-26",
                    fetched_at="2026-06-28T12:00:00+00:00",
                )

        with TemporaryDirectory() as tmp:
            now = [datetime(2026, 6, 28, 12, 10, tzinfo=timezone.utc)]
            adapter = Adapter()
            gateway = ResearchDataGateway(
                adapters={"reports": adapter},
                cache=AtomicResearchCache(Path(tmp), now_fn=lambda: now[0]),
                ttl_seconds={"reports": 3600},
            )

            first = gateway.query("reports", "300390")
            second = gateway.query("reports", "300390")
            self.assertFalse(first.cache_hit)
            self.assertTrue(second.cache_hit)
            self.assertEqual(adapter.calls, 1)

            now[0] = datetime(2026, 6, 28, 14, 0, tzinfo=timezone.utc)
            adapter.fail = True
            stale = gateway.query("reports", "300390")
            self.assertEqual(stale.status, "degraded")
            self.assertTrue(stale.stale)
            self.assertTrue(stale.cache_hit)
            self.assertIn("source_failed_stale_fallback", stale.quality_flags)

    def test_cache_only_query_uses_usable_stale_evidence_without_calling_source(self) -> None:
        class Adapter:
            def __init__(self) -> None:
                self.calls = 0

            def fetch(self, target: str) -> DomainEvidence:
                self.calls += 1
                raise AssertionError("cache-only query must not call the remote source")

        with TemporaryDirectory() as tmp:
            now = datetime(2026, 7, 17, 6, 0, tzinfo=timezone.utc)
            adapter = Adapter()
            cache = AtomicResearchCache(Path(tmp), now_fn=lambda: now)
            cache.put(
                "limit_up_sentiment",
                "all",
                "v1",
                DomainEvidence(
                    "limit_up_sentiment",
                    "all",
                    "ok",
                    records=[{"limit_up_count": 42}],
                    source="cached_fixture",
                    as_of="2026-07-16",
                    fetched_at=(now - timedelta(hours=1)).isoformat(),
                ),
            )
            gateway = ResearchDataGateway(
                adapters={"limit_up_sentiment": adapter},
                cache=cache,
                ttl_seconds={"limit_up_sentiment": 60},
                stale_limit_seconds={"limit_up_sentiment": 86400},
            )

            result = gateway.query_cached("limit_up_sentiment")

        self.assertEqual(adapter.calls, 0)
        self.assertEqual(result.status, "degraded")
        self.assertTrue(result.stale)
        self.assertTrue(result.cache_hit)
        self.assertIn("cache_only_stale", result.quality_flags)

    def test_cache_only_query_keeps_slow_changing_domain_evidence_with_dates(self) -> None:
        class Adapter:
            def fetch(self, target: str) -> DomainEvidence:
                raise AssertionError("cache-only query must not call the remote source")

        with TemporaryDirectory() as tmp:
            now = datetime(2026, 7, 18, 6, 0, tzinfo=timezone.utc)
            cache = AtomicResearchCache(Path(tmp), now_fn=lambda: now)
            cache.put(
                "announcements",
                "002192",
                "v1",
                DomainEvidence(
                    "announcements",
                    "002192",
                    "ok",
                    records=[
                        {
                            "title": "关于生产经营情况的公告",
                            "publish_date": "2026-07-08",
                        }
                    ],
                    source="cninfo",
                    as_of="2026-07-08",
                    fetched_at=(now - timedelta(days=10)).isoformat(),
                ),
            )
            gateway = ResearchDataGateway(
                adapters={"announcements": Adapter()},
                cache=cache,
                ttl_seconds={"announcements": 60},
            )

            result = gateway.query_cached("announcements", "002192")

        self.assertEqual(result.status, "degraded")
        self.assertEqual(result.as_of, "2026-07-08")
        self.assertEqual(len(result.records), 1)
        self.assertTrue(result.stale)
        self.assertIn("cache_only_stale", result.quality_flags)

    def test_cache_only_industry_query_uses_local_membership_artifact_without_remote_cache(self) -> None:
        class Adapter:
            def fetch(self, target: str) -> DomainEvidence:
                raise AssertionError("cache-only query must not call the remote source")

            def local_membership(self, target: str) -> dict:
                return {
                    "record_type": "stock_membership",
                    "stock_code": target,
                    "boards": [
                        {"name": "锂电池", "board_code": "BK0574"},
                        {"name": "能源金属", "board_code": "BK1015"},
                    ],
                    "source": "local-membership",
                    "fetched_at": "2026-07-16 21:19:17",
                }

        with TemporaryDirectory() as tmp:
            gateway = ResearchDataGateway(
                adapters={"industry": Adapter()},
                cache=AtomicResearchCache(Path(tmp)),
            )

            result = gateway.query_cached("industry", "002192")

        self.assertEqual(result.status, "degraded")
        self.assertEqual(result.as_of, "2026-07-16")
        self.assertEqual(result.records[0]["record_type"], "stock_membership")
        self.assertEqual(result.records[0]["boards"][0]["name"], "锂电池")
        self.assertIn("local_membership_fallback", result.quality_flags)

    def test_sector_flow_target_reuses_and_filters_usable_all_sector_cache(self) -> None:
        class Adapter:
            def fetch(self, target: str) -> DomainEvidence:
                raise AssertionError("cache-only query must not call the remote source")

        with TemporaryDirectory() as tmp:
            now = datetime(2026, 7, 18, 6, 0, tzinfo=timezone.utc)
            cache = AtomicResearchCache(Path(tmp), now_fn=lambda: now)
            cache.put(
                "sector_flow",
                "all",
                "v1",
                DomainEvidence(
                    "sector_flow",
                    "all",
                    "ok",
                    records=[
                        {
                            "sector": "半导体",
                            "main_net_yuan": -26_536_624_128.0,
                            "advancing_count": 20,
                            "declining_count": 161,
                        },
                        {
                            "sector": "半导体设备",
                            "main_net_yuan": -5_550_095_872.0,
                            "advancing_count": 1,
                            "declining_count": 23,
                        },
                        {
                            "sector": "电力",
                            "main_net_yuan": 1_000_000_000.0,
                            "advancing_count": 50,
                            "declining_count": 10,
                        },
                    ],
                    source="eastmoney-sector",
                    as_of="2026-07-16",
                    fetched_at=(now - timedelta(days=2)).isoformat(),
                ),
            )
            gateway = ResearchDataGateway(
                adapters={"sector_flow": Adapter()},
                cache=cache,
                ttl_seconds={"sector_flow": 180},
                stale_limit_seconds={"sector_flow": 864_000},
            )

            result = gateway.query_cached("sector_flow", "半导体板块")

        self.assertEqual(result.status, "degraded")
        self.assertEqual(result.target, "半导体板块")
        self.assertEqual(result.as_of, "2026-07-16")
        self.assertEqual([row["sector"] for row in result.records], ["半导体", "半导体设备"])
        self.assertTrue(result.cache_hit)
        self.assertTrue(result.stale)
        self.assertIn("shared_all_cache", result.quality_flags)
        self.assertIn("cache_only_stale", result.quality_flags)

    def test_sector_flow_prefers_fresh_all_sector_cache_over_stale_exact_cache(self) -> None:
        class Adapter:
            def fetch(self, target: str) -> DomainEvidence:
                raise AssertionError("cache-only query must not call the remote source")

        with TemporaryDirectory() as tmp:
            now = datetime(2026, 7, 18, 6, 0, tzinfo=timezone.utc)
            cache = AtomicResearchCache(Path(tmp), now_fn=lambda: now)
            cache.put(
                "sector_flow",
                "机器人",
                "v1",
                DomainEvidence(
                    "sector_flow",
                    "机器人",
                    "ok",
                    records=[{"sector": "机器人", "main_net_yuan": -1.0}],
                    source="old-target-cache",
                    as_of="2026-07-16",
                    fetched_at=(now - timedelta(days=2)).isoformat(),
                ),
            )
            cache.put(
                "sector_flow",
                "all",
                "v1",
                DomainEvidence(
                    "sector_flow",
                    "all",
                    "ok",
                    records=[
                        {"sector": "机器人", "main_net_yuan": 2.0},
                        {"sector": "人形机器人", "main_net_yuan": 3.0},
                    ],
                    source="fresh-all-cache",
                    as_of="2026-07-18",
                    fetched_at=now.isoformat(),
                ),
            )
            gateway = ResearchDataGateway(
                adapters={"sector_flow": Adapter()},
                cache=cache,
                ttl_seconds={"sector_flow": 180},
                stale_limit_seconds={"sector_flow": 864_000},
            )

            result = gateway.query_cached("sector_flow", "机器人")

        self.assertEqual(result.status, "ok")
        self.assertEqual(result.as_of, "2026-07-18")
        self.assertEqual(result.source, "fresh-all-cache")
        self.assertEqual(len(result.records), 2)
        self.assertFalse(result.stale)
        self.assertIn("shared_all_cache", result.quality_flags)

    def test_sector_flow_prefers_newer_shared_stale_cache_over_older_exact_cache(self) -> None:
        class Adapter:
            def fetch(self, target: str) -> DomainEvidence:
                raise AssertionError("cache-only query must not call the remote source")

        with TemporaryDirectory() as tmp:
            now = datetime(2026, 7, 18, 6, 0, tzinfo=timezone.utc)
            cache = AtomicResearchCache(Path(tmp), now_fn=lambda: now)
            cache.put(
                "sector_flow",
                "机器人",
                "v1",
                DomainEvidence(
                    "sector_flow",
                    "机器人",
                    "ok",
                    records=[{"sector": "机器人", "main_net_yuan": -1.0}],
                    source="older-target-cache",
                    as_of="2026-07-16",
                    fetched_at=(now - timedelta(days=2)).isoformat(),
                ),
            )
            cache.put(
                "sector_flow",
                "all",
                "v1",
                DomainEvidence(
                    "sector_flow",
                    "all",
                    "ok",
                    records=[{"sector": "机器人", "main_net_yuan": 2.0}],
                    source="newer-all-cache",
                    as_of="2026-07-18",
                    fetched_at=(now - timedelta(hours=1)).isoformat(),
                ),
            )
            gateway = ResearchDataGateway(
                adapters={"sector_flow": Adapter()},
                cache=cache,
                ttl_seconds={"sector_flow": 180},
                stale_limit_seconds={"sector_flow": 864_000},
            )

            result = gateway.query_cached("sector_flow", "机器人")

        self.assertEqual(result.status, "degraded")
        self.assertEqual(result.as_of, "2026-07-18")
        self.assertEqual(result.source, "newer-all-cache")
        self.assertEqual(result.records[0]["main_net_yuan"], 2.0)
        self.assertTrue(result.stale)
        self.assertIn("shared_all_cache", result.quality_flags)

    def test_gateway_truncates_only_persisted_copy_when_source_exceeds_cache_limit(self) -> None:
        class Adapter:
            def fetch(self, target: str) -> DomainEvidence:
                return DomainEvidence(
                    "northbound",
                    target,
                    "ok",
                    records=[{"sequence": index} for index in range(3)],
                    source="fixture",
                    as_of="2026-07-01",
                )

        with TemporaryDirectory() as tmp:
            cache = AtomicResearchCache(Path(tmp), max_records=2)
            gateway = ResearchDataGateway(adapters={"northbound": Adapter()}, cache=cache)

            result = gateway.query("northbound", "2026-07-01", force_refresh=True)
            cached = cache.get("northbound", "2026-07-01", "v1", ttl_seconds=3600)

        self.assertEqual(result.status, "ok")
        self.assertEqual(len(result.records), 3)
        self.assertIn("cache_truncated", result.quality_flags)
        self.assertEqual(cached.status, "fresh")
        self.assertEqual(len(cached.evidence.records), 2)

    def test_gateway_marks_unknown_domain_unavailable(self) -> None:
        with TemporaryDirectory() as tmp:
            gateway = ResearchDataGateway(adapters={}, cache=AtomicResearchCache(Path(tmp)))

            result = gateway.query("deferred_endpoint", "300390")

            self.assertEqual(result.status, "unavailable")
            self.assertIn("not enabled", result.error)

    def test_registry_exposes_five_read_only_research_tools(self) -> None:
        class Gateway:
            def query(self, domain, target):
                return DomainEvidence(
                    domain,
                    target,
                    "ok",
                    records=[{"date": "2026-06-26", "value": domain}],
                    source=f"fixture_{domain}",
                    as_of="2026-06-26",
                    cache_hit=True,
                )

        class Market:
            def quotes(self, _codes):
                return {"quotes": {}}

            def order_book(self, _code):
                return {"status": "empty"}

        registry = create_default_registry(research_gateway=Gateway(), market_service=Market())
        expected = {
            "stock_announcements",
            "stock_financials",
            "stock_capital_flow",
            "stock_industry",
            "stock_reports",
        }

        self.assertTrue(expected.issubset(registry.names()))
        result = registry.run("stock_announcements", "300390")
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.latest_trade_date, "2026-06-26")
        self.assertEqual(result.sources, ["fixture_announcements"])
        self.assertTrue(result.data["cache_hit"])

    def test_registry_exposes_market_briefing_tools(self) -> None:
        class Gateway:
            def query(self, domain, target):
                return DomainEvidence(
                    domain,
                    target or "all",
                    "ok",
                    records=[{"date": "2026-07-01", "value": domain}],
                    source=f"fixture_{domain}",
                    as_of="2026-07-01",
                )

        class Market:
            def quotes(self, _codes):
                return {"quotes": {}}

            def order_book(self, _code):
                return {"status": "empty"}

        with mock.patch(
            "qq_bot.tools.ds.query_limit_up_down",
            return_value={"limit_up": [], "limit_down": [], "latest_trade_date": "2026-07-01"},
        ):
            registry = create_default_registry(research_gateway=Gateway(), market_service=Market())

        expected = {
            "sector_flow",
            "northbound_flow",
            "dragon_tiger",
            "strong_stocks",
            "market_sentiment",
        }
        self.assertTrue(expected.issubset(registry.names()))
        self.assertEqual(registry.run("sector_flow", "半导体").status, "ok")

    def test_close_plan_requests_deterministic_market_evidence(self) -> None:
        from qq_bot.agent_planner import build_tool_plan

        plan = build_tool_plan(
            {
                "intent": "close_review",
                "required_tools": [
                    "market_status",
                    "market_sentiment",
                    "northbound_flow",
                    "dragon_tiger",
                    "strong_stocks",
                ],
            },
            max_external_calls=8,
        )

        self.assertIn("market_sentiment", plan["tools"])
        self.assertIn("strong_stocks", plan["tools"])

    def test_planner_facets_add_optional_domain_tools(self) -> None:
        planned = plan_tools(
            {
                "intent": "stock_deep_analysis",
                "required_tools": ["data_trust", "stock_profile"],
                "facets": ["announcements", "financials", "capital_flow", "industry", "reports"],
            }
        )

        self.assertEqual(planned[:2], ["data_trust", "stock_profile"])
        self.assertIn("stock_announcements", planned)
        self.assertIn("stock_financials", planned)
        self.assertIn("stock_capital_flow", planned)
        self.assertIn("stock_industry", planned)
        self.assertIn("stock_reports", planned)

    def test_numbered_evidence_preserves_optional_degradation_and_cache_flags(self) -> None:
        pack = build_evidence_pack(
            question="看看公告和财务",
            intent="stock_deep_analysis",
            target="300390",
            required_tools=["stock_profile"],
            tool_results=[
                ToolResult("stock_profile", "300390", "ok", {"name": "天华新能"}, ["local"], "2026-06-26"),
                ToolResult(
                    "stock_announcements",
                    "300390",
                    "ok",
                    {
                        "records": [{"title": "年度报告", "date": "2026-06-26"}],
                        "source": "cninfo",
                        "cache_hit": True,
                    },
                    ["cninfo"],
                    "2026-06-26",
                ),
                ToolResult("stock_reports", "300390", "failed", reason="source circuit open"),
            ],
        )

        self.assertEqual([item["evidence_id"] for item in pack["evidence_items"]], ["E1", "E2"])
        self.assertTrue(pack["evidence_items"][1]["cache_hit"])
        self.assertNotIn("stock_reports", pack["missing_evidence"])
        self.assertIn("source circuit open", pack["risks"])

    def test_live_check_summary_excludes_records_and_credentials(self) -> None:
        class Gateway:
            def query(self, domain, target, force_refresh=False):
                return DomainEvidence(
                    domain,
                    target,
                    "ok",
                    records=[{"title": "sensitive body should not be summarized"}],
                    source="fixture",
                    as_of="2026-06-26",
                    cache_hit=not force_refresh,
                )

            def health(self):
                return {"eastmoney": {"circuit_state": "closed", "request_count": 1}}

        summary = run_check(Gateway(), target="300390", domains=["announcements", "financials"])
        serialized = json.dumps(summary, ensure_ascii=False)

        self.assertEqual(summary["domains"]["announcements"]["record_count"], 1)
        self.assertNotIn("sensitive body", serialized)
        self.assertNotIn("token", serialized.lower())


if __name__ == "__main__":
    unittest.main()
