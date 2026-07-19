from __future__ import annotations

from unittest import TestCase

from qq_bot.qq_message_renderer import render_stock_analysis
from qq_bot.research_data.base import DomainEvidence
from qq_bot.tools import _enrich_industry_with_sector_flow, create_default_registry
from qq_bot.tools import ToolResult


class ThemeAttributionIntegrationTest(TestCase):
    def test_stock_membership_is_enriched_from_cached_primary_sector_flow(self) -> None:
        class Gateway:
            def query_cached(self, domain: str, target: str) -> DomainEvidence:
                self.domain = domain
                self.target = target
                return DomainEvidence(
                    domain,
                    target,
                    "degraded",
                    records=[
                        {
                            "record_type": "sector_flow",
                            "sector": "锂电池",
                            "change_pct": -4.82,
                            "main_net_yuan": 199_153_152,
                            "advancing_count": 12,
                            "declining_count": 88,
                            "leader": "002074",
                        }
                    ],
                    source="sector-flow-cache",
                    as_of="2026-07-18",
                )

        result = ToolResult(
            "stock_industry",
            "002192",
            "ok",
            data={
                "records": [
                    {
                        "record_type": "stock_membership",
                        "primary_theme": "锂电池",
                        "boards": [
                            {"name": "锂电池"},
                            {"name": "能源金属"},
                        ],
                    }
                ]
            },
        )

        _enrich_industry_with_sector_flow(result, Gateway())

        primary = result.data["records"][0]["boards"][0]
        self.assertEqual(primary["name"], "锂电池")
        self.assertEqual(primary["change_pct"], -4.82)
        self.assertEqual(primary["main_net_yuan"], 199_153_152)
        self.assertEqual(primary["up_count"], 12)
        self.assertEqual(primary["down_count"], 88)
        self.assertIn("sector-flow-cache", result.sources)
        self.assertEqual(result.latest_trade_date, "2026-07-18")

    def test_registry_exposes_attention_interaction_and_concept_tools(self) -> None:
        class Gateway:
            def query(self, domain: str, target: str) -> DomainEvidence:
                return DomainEvidence(
                    domain,
                    target,
                    "ok",
                    records=[{"record_type": domain, "code": target}],
                    source=f"fixture_{domain}",
                    as_of="2026-07-10",
                    metadata={"confidence": "high"},
                )

        class Market:
            def quotes(self, _codes):
                return {"quotes": {}}

            def order_book(self, _code):
                return {"status": "empty"}

        registry = create_default_registry(research_gateway=Gateway(), market_service=Market())

        self.assertTrue({"market_heat", "investor_interaction", "concept_hit"}.issubset(registry.names()))
        self.assertEqual(registry.run("market_heat", "000977").status, "ok")
        industry = registry.run("stock_industry", "000977")
        record_types = {item.get("record_type") for item in industry.data.get("records") or []}
        self.assertTrue({"market_heat", "investor_interaction", "concept_hit"}.issubset(record_types))

    def test_stock_copy_separates_attention_from_confirmed_event_catalyst(self) -> None:
        message = render_stock_analysis(
            {
                "summary": "浪潮信息盘中活跃，关注度与算力题材同步升温。",
                "interpretations": [{"text": "热度上升说明市场关注增加，但不能单独证明上涨原因。"}],
                "watch_points": ["观察人气排名能否维持", "等待公司公告或业绩证据确认"],
            },
            {
                "target": "000977",
                "resolved_target": {"name": "浪潮信息"},
                "daily_basis": {"status": "ok", "as_of": "2026-07-09", "close": 86.0, "trend": "偏强"},
                "intraday_overlay": {"status": "ok", "as_of": "2026-07-10 14:30:00", "price": 89.52, "change_pct": 4.11, "amount_yi": 260.8},
                "observations": [
                    {
                        "tool_name": "market_heat",
                        "data": {
                            "records": [
                                {"rank": 8, "rank_change": 12, "popularity_score": 99.87, "concept_labels": ["算力概念"]}
                            ]
                        },
                    },
                    {
                        "tool_name": "concept_hit",
                        "data": {"records": [{"name": "算力概念", "heat": 2943}, {"name": "计算机设备", "heat": 0}]},
                    },
                    {
                        "tool_name": "investor_interaction",
                        "data": {"records": [{"answer": "公司表示订单正常。", "answer_date": "2026-07-10"}]},
                    },
                ],
                "missing_evidence": [],
            },
        )

        self.assertIn("【市场热度】", message)
        self.assertIn("人气排名第 8", message)
        self.assertIn("较前次上升 12 位", message)
        self.assertIn("算力概念", message)
        self.assertIn("【公司互动】", message)
        self.assertIn("订单正常", message)
        self.assertIn("关注度证据，不等同于上涨原因", message)
        self.assertNotIn("资金数据暂未通过校验", message)
