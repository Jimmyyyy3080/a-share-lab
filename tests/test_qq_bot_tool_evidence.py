from __future__ import annotations

import unittest
from unittest.mock import patch


FRESH_TRUST = {
    "status": "fresh",
    "latest_trade_date": "2026-06-25",
    "sources": ["data_freshness", "professional_signals"],
    "official_push_allowed": True,
    "reason": "fresh test data",
}


class QQBotToolEvidenceTest(unittest.TestCase):
    def test_stock_research_snapshot_combines_profile_and_deep_factors(self) -> None:
        from qq_bot.tools import create_default_registry

        with patch(
            "qq_bot.tools.ds.query_stock",
            return_value={"code": "000977", "name": "浪潮信息", "latest_trade_date": "2026-07-01"},
        ), patch(
            "qq_bot.tools.ds.query_deep_analysis",
            return_value={"code": "000977", "stock": {"final_score": 78}, "latest_trade_date": "2026-07-01"},
        ), patch(
            "qq_bot.tools.ds.query_stock_daily_basis",
            return_value={"status": "ok", "as_of": "2026-07-01"},
        ):
            result = create_default_registry(research_gateway=object()).run(
                "stock_research_snapshot", "000977"
            )

        self.assertEqual(result.status, "ok")
        self.assertEqual(result.data["profile"]["name"], "浪潮信息")
        self.assertEqual(result.data["factors"]["stock"]["final_score"], 78)
        self.assertEqual(result.latest_trade_date, "2026-07-01")
    def test_tool_registry_returns_safe_failed_result_for_unknown_tool(self) -> None:
        from qq_bot.tools import ToolRegistry, ToolResult

        registry = ToolRegistry()
        result = registry.run("missing_tool", target="300390")

        self.assertIsInstance(result, ToolResult)
        self.assertEqual(result.tool_name, "missing_tool")
        self.assertEqual(result.status, "failed")
        self.assertIn("未注册", result.reason)

    def test_default_local_tools_wrap_existing_data_service_calls(self) -> None:
        from qq_bot.tools import create_default_registry

        with patch("qq_bot.tools.ds.query_data_trust_status", return_value=FRESH_TRUST), patch(
            "qq_bot.tools.ds.query_stock",
            return_value={"code": "300390", "name": "天华新能", "sources": ["agent_stock_pool"], "latest_trade_date": "2026-06-25"},
        ), patch(
            "qq_bot.tools.ds.query_deep_analysis",
            return_value={
                "code": "300390",
                "name": "天华新能",
                "sources": ["agent_stock_pool", "akquant_factor_scores"],
                "stock": {"final_score": 88},
            },
        ), patch(
            "qq_bot.tools.ds.query_market_index",
            return_value={"regime": "risk_on", "latest_trade_date": "2026-06-25", "sources": ["visual_dashboard_data"]},
        ), patch(
            "qq_bot.tools.ds.query_sector_topic",
            return_value={"topic": "锂电", "sources": ["eastmoney_concept_board_summary"], "latest_trade_date": "2026-06-25"},
        ), patch(
            "qq_bot.tools.ds.query_rocket_candidates",
            return_value=[{"code": "300390", "name": "天华新能", "source": "professional_signals"}],
        ):
            registry = create_default_registry()
            stock = registry.run("stock_profile", target="300390")
            deep = registry.run("stock_deep_factors", target="300390")
            market = registry.run("market_status")
            sector = registry.run("sector_topic", target="锂电")
            watch_pool = registry.run("watch_pool")

        self.assertEqual(stock.status, "ok")
        self.assertEqual(stock.data["name"], "天华新能")
        self.assertIn("agent_stock_pool", stock.sources)
        self.assertEqual(deep.status, "ok")
        self.assertIn("akquant_factor_scores", deep.sources)
        self.assertEqual(market.data["regime"], "risk_on")
        self.assertEqual(sector.target, "锂电")
        self.assertEqual(watch_pool.status, "ok")
        self.assertEqual(watch_pool.data["count"], 1)

    def test_sector_topic_optional_sentiment_uses_cache_only_gateway_path(self) -> None:
        from qq_bot.research_data.base import DomainEvidence
        from qq_bot.tools import create_default_registry

        class Gateway:
            def __init__(self) -> None:
                self.cached_calls: list[tuple[str, str]] = []

            def query(self, domain: str, target: str):
                raise AssertionError(f"sector topic must not refresh optional {domain} data")

            def query_cached(self, domain: str, target: str = "") -> DomainEvidence:
                self.cached_calls.append((domain, target))
                return DomainEvidence(
                    domain,
                    target or "all",
                    "degraded",
                    records=[],
                    source="cached_fixture",
                    as_of="2026-07-16",
                    stale=True,
                    cache_hit=True,
                    metadata={"metrics": {"limit_up_count": 42}},
                    quality_flags=["cache_only_stale"],
                )

        gateway = Gateway()
        with patch(
            "qq_bot.tools.ds.query_sector_topic",
            return_value={
                "topic": "锂电池",
                "sources": ["professional_signals"],
                "latest_trade_date": "2026-07-16",
            },
        ):
            result = create_default_registry(research_gateway=gateway).run(
                "sector_topic",
                target="锂电池",
            )

        self.assertEqual(gateway.cached_calls, [("limit_up_sentiment", "")])
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.data["limit_up_sentiment"]["limit_up_count"], 42)

    def test_interactive_registry_reads_research_domains_from_cache_without_refresh(self) -> None:
        from qq_bot.research_data.base import DomainEvidence
        from qq_bot.tools import create_default_registry

        class Gateway:
            def __init__(self) -> None:
                self.cached_calls: list[tuple[str, str]] = []

            def query(self, domain: str, target: str):
                raise AssertionError(f"interactive research must not refresh {domain}")

            def query_cached(self, domain: str, target: str = "") -> DomainEvidence:
                self.cached_calls.append((domain, target))
                return DomainEvidence(
                    domain,
                    target or "all",
                    "degraded",
                    records=[{"sector": "锂电池", "main_net_yuan": 1_000_000_000}],
                    source="cached_fixture",
                    as_of="2026-07-16",
                    stale=True,
                    cache_hit=True,
                    quality_flags=["cache_only_stale"],
                )

        gateway = Gateway()
        registry = create_default_registry(
            research_gateway=gateway,
            cache_only_research=True,
        )

        result = registry.run("sector_flow", "锂电池")

        self.assertEqual(gateway.cached_calls, [("sector_flow", "锂电池")])
        self.assertEqual(result.status, "degraded")
        self.assertEqual(result.data["records"][0]["sector"], "锂电池")

    def test_evidence_pack_derives_confidence_sources_and_missing_evidence(self) -> None:
        from qq_bot.evidence import build_evidence_pack
        from qq_bot.tools import ToolResult

        results = [
            ToolResult("data_trust", "", "ok", FRESH_TRUST, FRESH_TRUST["sources"], "2026-06-25"),
            ToolResult(
                "stock_profile",
                "300390",
                "ok",
                {"name": "天华新能", "final_score": 88},
                ["agent_stock_pool"],
                "2026-06-25",
            ),
            ToolResult("stock_deep_factors", "300390", "empty", {}, ["akquant_factor_scores"], "", "深度因子缺失"),
        ]

        evidence = build_evidence_pack(
            question="分析300390",
            intent="stock_deep_analysis",
            target="300390",
            tool_results=results,
            required_tools=["data_trust", "stock_profile", "stock_deep_factors"],
        )

        self.assertEqual(evidence["data_status"], "fresh")
        self.assertEqual(evidence["latest_trade_date"], "2026-06-25")
        self.assertEqual(evidence["confidence"], "low")
        self.assertIn("agent_stock_pool", evidence["sources"])
        self.assertIn("akquant_factor_scores", evidence["sources"])
        self.assertIn("stock_deep_factors", evidence["missing_evidence"])
        self.assertIn("深度因子缺失", " ".join(evidence["risks"]))

    def test_evidence_pack_degraded_data_is_medium_confidence(self) -> None:
        from qq_bot.evidence import build_evidence_pack
        from qq_bot.tools import ToolResult

        degraded = dict(FRESH_TRUST)
        degraded["status"] = "degraded"
        results = [
            ToolResult("data_trust", "", "ok", degraded, degraded["sources"], "2026-06-25"),
            ToolResult("market_status", "", "ok", {"regime": "risk_on"}, ["visual_dashboard_data"], "2026-06-25"),
        ]

        evidence = build_evidence_pack(
            question="大盘",
            intent="market_status",
            target="",
            tool_results=results,
            required_tools=["data_trust", "market_status"],
        )

        self.assertEqual(evidence["confidence"], "medium")
        self.assertIn("数据状态为 degraded", " ".join(evidence["risks"]))

    def test_sector_tools_preserve_realtime_and_news_evidence_status(self) -> None:
        from qq_bot.sector_evidence import SectorDefinition
        from qq_bot.tools import create_default_registry

        definition = SectorDefinition("医药", ("医药生物",), ("中药",))
        realtime = {
            "status": "degraded",
            "canonical_name": "医药",
            "change_pct": 2.1,
            "up_count": 18,
            "down_count": 7,
            "leaders": ["第一医药"],
            "source": "a-stock-data/eastmoney-sector",
            "sources": ["a-stock-data/eastmoney-sector"],
        }
        news = {
            "status": "ok",
            "target_date": "2026-06-29",
            "items": [
                {
                    "source_id": "eastmoney_fast_news",
                    "title": "医药行业消息",
                    "causality_status": "candidate_catalyst",
                }
            ],
            "source": "local_news_cache",
        }

        with (
            patch("qq_bot.tools.load_sector_definition", return_value=definition),
            patch("qq_bot.tools.build_sector_realtime_snapshot", return_value=realtime),
            patch("qq_bot.tools.load_sector_news_context", return_value=news),
        ):
            registry = create_default_registry(sector_adapter=object())
            realtime_result = registry.run("sector_realtime_snapshot", "医药")
            news_result = registry.run("sector_news_context", "医药")

        self.assertEqual(realtime_result.status, "degraded")
        self.assertIn("a-stock-data/eastmoney-sector", realtime_result.sources)
        self.assertEqual(news_result.status, "ok")
        self.assertEqual(news_result.data["items"][0]["causality_status"], "candidate_catalyst")

    def test_sector_news_tool_returns_empty_reason_without_fabricating_catalyst(self) -> None:
        from qq_bot.sector_evidence import SectorDefinition
        from qq_bot.tools import create_default_registry

        with (
            patch("qq_bot.tools.load_sector_definition", return_value=SectorDefinition("医药")),
            patch(
                "qq_bot.tools.load_sector_news_context",
                return_value={
                    "status": "empty",
                    "items": [],
                    "source": "local_news_cache",
                    "reason": "未找到可确认的新闻催化",
                },
            ),
        ):
            result = create_default_registry(sector_adapter=object()).run("sector_news_context", "医药")

        self.assertEqual(result.status, "empty")
        self.assertEqual(result.reason, "未找到可确认的新闻催化")

    def test_tool_result_and_evidence_pack_expose_canonical_trust_metadata(self) -> None:
        from qq_bot.evidence import build_evidence_pack
        from qq_bot.tools import ToolResult

        result = ToolResult(
            "sector_flow",
            "半导体",
            "ok",
            {"main_flow_1d_yi": 12.3},
            ["fake-source"],
            "2026-07-01",
            fetched_at="2026-07-01T10:30:00+08:00",
            market_session="open",
            completeness=1.0,
        )

        pack = build_evidence_pack(
            question="半导体资金如何",
            intent="sector_topic",
            target="半导体",
            tool_results=[result],
            required_tools=["sector_flow"],
        )

        item = pack["evidence_items"][0]
        self.assertEqual(item["trust_state"], "verified")
        self.assertEqual(item["fetched_at"], "2026-07-01T10:30:00+08:00")
        self.assertEqual(item["market_session"], "open")
        self.assertEqual(item["completeness"], 1.0)

    def test_snapshotting_tool_uses_last_verified_record_after_source_failure(self) -> None:
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from qq_bot.snapshot_store import SnapshotStore
        from qq_bot.tools import LocalTool, SnapshottingTool, ToolResult

        with TemporaryDirectory() as tmp:
            store = SnapshotStore(Path(tmp))
            live = LocalTool(
                "sector_flow",
                lambda target: ToolResult(
                    "sector_flow",
                    target,
                    "ok",
                    {"main_flow_1d_yi": 12.3},
                    ["fake"],
                    "2026-07-01",
                ),
            )
            wrapped = SnapshottingTool(live, store)

            self.assertEqual(wrapped.run("半导体").status, "ok")

            failed = LocalTool(
                "sector_flow",
                lambda target: ToolResult("sector_flow", target, "failed", reason="timeout"),
            )
            fallback = SnapshottingTool(failed, store).run("半导体")

            self.assertEqual(fallback.status, "degraded")
            self.assertTrue(fallback.fallback_used)
            self.assertEqual(fallback.latest_trade_date, "2026-07-01")
            self.assertEqual(fallback.data["main_flow_1d_yi"], 12.3)


if __name__ == "__main__":
    unittest.main()
