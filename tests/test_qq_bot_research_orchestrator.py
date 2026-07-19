from __future__ import annotations

import unittest
from unittest import mock

from qq_bot.research_orchestrator import ResearchOrchestrator
from qq_bot.research_orchestrator import _build_comparison_rows
from qq_bot.tools import LocalTool, ToolRegistry, ToolResult


def _research_result(*, summary: str = "", requests=None):
    return {
        "summary": summary,
        "confirmed_facts": [],
        "interpretations": [],
        "hypotheses": [],
        "scenarios": [],
        "watch_points": [],
        "data_caveats": [],
        "additional_tool_requests": list(requests or []),
        "fallback_used": False,
    }


class _TwoRoundReasoner:
    def __init__(self):
        self.calls = 0

    def reason(self, evidence):
        self.calls += 1
        if self.calls == 1:
            return _research_result(
                requests=[
                    {"tool": "sector_flow", "target": "半导体", "reason": "补充资金"}
                ]
            )
        return _research_result(summary="证据补齐")


class ResearchOrchestratorTest(unittest.TestCase):
    def test_external_budget_does_not_drop_local_evidence_tools(self) -> None:
        planned = [
            "data_trust",
            "realtime_quote",
            "stock_research_snapshot",
            "stock_capital_flow",
            "stock_industry",
            "stock_news",
            "stock_events",
            "stock_announcements",
            "stock_financials",
            "stock_reports",
        ]
        called: list[str] = []
        registry = ToolRegistry()
        for name in planned:
            registry.register(
                LocalTool(
                    name,
                    lambda target, tool_name=name: (
                        called.append(tool_name)
                        or ToolResult(
                            tool_name,
                            target,
                            "ok",
                            {"fixture": tool_name},
                            ["fixture"],
                            "2026-07-13",
                        )
                    ),
                )
            )
        reasoner = mock.Mock()
        reasoner.reason.return_value = _research_result(summary="完成")

        outcome = ResearchOrchestrator(
            registry=registry,
            reasoner=reasoner,
            max_tool_calls=8,
        ).run(
            {
                "raw": "完整证据测试",
                "intent": "help",
                "required_tools": planned,
            }
        )

        self.assertEqual(called, planned)
        self.assertEqual(outcome.tool_calls, len(planned))
        self.assertEqual(
            [item["tool_name"] for item in outcome.audit["tool_executions"]],
            planned,
        )
        self.assertTrue(
            all(
                item["status"] == "succeeded"
                for item in outcome.audit["tool_executions"]
            )
        )
        self.assertEqual(outcome.audit["tool_plan"]["dropped_total_budget"], [])

    def test_query_contract_metadata_reaches_evidence_and_writer(self) -> None:
        registry = ToolRegistry()
        for name in ("data_trust", "realtime_quote", "stock_research_snapshot"):
            registry.register(
                LocalTool(
                    name,
                    lambda target, tool_name=name: ToolResult(tool_name, target, "ok", {}),
                )
            )
        reasoner = mock.Mock()
        reasoner.reason.return_value = _research_result(summary="完成")

        outcome = ResearchOrchestrator(registry=registry, reasoner=reasoner).run(
            {
                "raw": "示例股份最近资金有没有撤退",
                "intent": "stock_deep_analysis",
                "target": "300001",
                "requested_intents": ["capital_flow", "risk"],
                "query_unit_id": "q3",
                "facets": ["capital_flow"],
                "required_tools": ["data_trust", "realtime_quote", "stock_research_snapshot"],
            }
        )

        self.assertEqual(outcome.evidence["requested_intents"], ["capital_flow", "risk"])
        self.assertEqual(outcome.evidence["query_unit_id"], "q3")

    def test_compare_executes_each_subject_and_builds_comparable_evidence(self) -> None:
        called: list[tuple[str, str]] = []
        registry = ToolRegistry()
        registry.register(
            LocalTool(
                "data_trust",
                lambda target: ToolResult(
                    "data_trust", target, "ok", {"status": "fresh"}, latest_trade_date="2026-07-13"
                ),
            )
        )

        profiles = {
            "000977": {"code": "000977", "name": "浪潮信息", "pct_20d": 8.0, "pct_60d": 20.0, "price": 80.0},
            "603019": {"code": "603019", "name": "中科曙光", "pct_20d": 3.0, "pct_60d": 12.0, "price": 70.0},
        }
        factors = {
            "000977": {"code": "000977", "name": "浪潮信息", "akquant": {"drawdown_20d": -5.0, "volatility_20d": 8.0, "rps20": 80.0}},
            "603019": {"code": "603019", "name": "中科曙光", "akquant": {"drawdown_20d": -9.0, "volatility_20d": 12.0, "rps20": 65.0}},
        }
        registry.register(
            LocalTool(
                "stock_profile",
                lambda target: (
                    called.append(("stock_profile", target))
                    or ToolResult("stock_profile", target, "ok", profiles[target], latest_trade_date="2026-07-12")
                ),
            )
        )
        registry.register(
            LocalTool(
                "stock_deep_factors",
                lambda target: (
                    called.append(("stock_deep_factors", target))
                    or ToolResult("stock_deep_factors", target, "ok", factors[target], latest_trade_date="2026-07-12")
                ),
            )
        )
        reasoner = mock.Mock()
        reasoner.reason.return_value = _research_result(summary="完成")

        outcome = ResearchOrchestrator(
            registry=registry,
            reasoner=reasoner,
            max_tool_calls=8,
        ).run(
            {
                "raw": "浪潮信息和中科曙光哪个更强",
                "intent": "compare",
                "target": "000977,603019",
                "condition_text": "",
                "requested_intents": ["comparison"],
                "facets": ["comparison"],
                "required_tools": ["data_trust", "stock_profile", "stock_deep_factors"],
                "comparison_entities": [
                    {"canonical_id": "000977", "code": "000977", "name": "浪潮信息"},
                    {"canonical_id": "603019", "code": "603019", "name": "中科曙光"},
                ],
            }
        )

        self.assertEqual(
            called,
            [
                ("stock_profile", "000977"),
                ("stock_profile", "603019"),
                ("stock_deep_factors", "000977"),
                ("stock_deep_factors", "603019"),
            ],
        )
        self.assertEqual(outcome.tool_calls, 5)
        comparison = outcome.evidence["research_pro_comparison"]
        self.assertEqual([row["code"] for row in comparison["subjects"]], ["000977", "603019"])
        self.assertEqual(comparison["leader_code"], "000977")
        self.assertEqual(outcome.evidence["facets"], ["comparison"])

    def test_comparison_rows_use_target_memberships_not_unrelated_global_rankings(self) -> None:
        rows = _build_comparison_rows(
            {
                "target": {"name": "浪潮信息"},
                "sector_membership": {
                    "memberships": [
                        {"name": "计算机", "change_pct": -1.2, "lead_stock": "浪潮软件"},
                        {"name": "数据中心", "change_pct": 2.1, "lead_stock": "甲"},
                    ],
                    "rankings": [
                        {"name": "公用事业", "change_pct": 4.0, "breadth": {"up_count": 100}},
                    ],
                },
            },
            "000977",
        )

        self.assertEqual([row["name"] for row in rows], ["计算机", "数据中心"])
        self.assertNotIn("公用事业", [row["name"] for row in rows])

    def _registry(self) -> ToolRegistry:
        registry = ToolRegistry()
        registry.register(
            LocalTool(
                "data_trust",
                lambda target: ToolResult(
                    "data_trust",
                    status="ok",
                    data={"status": "fresh", "latest_trade_date": "2026-07-01"},
                ),
            )
        )
        registry.register(
            LocalTool(
                "sector_topic",
                lambda target: ToolResult(
                    "sector_topic",
                    target,
                    "ok",
                    {"change_pct": 2.5},
                    ["fake"],
                    "2026-07-01",
                ),
            )
        )
        registry.register(
            LocalTool(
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
        )
        return registry

    def test_orchestrator_performs_at_most_two_rounds(self) -> None:
        outcome = ResearchOrchestrator(
            registry=self._registry(),
            reasoner=_TwoRoundReasoner(),
            max_rounds=2,
            max_tool_calls=8,
        ).run(
            {
                "raw": "半导体怎么看",
                "intent": "sector_topic",
                "target": "半导体",
                "required_tools": ["data_trust", "sector_topic"],
            }
        )

        self.assertEqual(outcome.rounds, 2)
        self.assertEqual(outcome.tool_calls, 3)
        self.assertEqual(outcome.research_result["summary"], "证据补齐")
        self.assertFalse(outcome.fallback_used)

    def test_orchestrator_caps_external_calls_without_charging_local_tools(self) -> None:
        class BudgetReasoner:
            def __init__(self):
                self.calls = 0

            def reason(self, evidence):
                self.calls += 1
                if self.calls == 1:
                    return _research_result(
                        requests=[
                            {"tool": "sector_flow", "target": f"主题{i}", "reason": "补充"}
                            for i in range(12)
                        ]
                    )
                return _research_result(summary="完成")

        outcome = ResearchOrchestrator(
            registry=self._registry(),
            reasoner=BudgetReasoner(),
            max_rounds=2,
            max_tool_calls=8,
        ).run(
            {
                "raw": "市场扫描",
                "intent": "help",
                "required_tools": ["data_trust"],
            }
        )

        self.assertEqual(outcome.tool_calls, 9)
        self.assertGreater(len(outcome.audit["rejected_tool_requests"]), 0)

    def test_orchestrator_passes_only_safe_memory_and_registered_tools(self) -> None:
        memory = mock.Mock()
        memory.build_prompt_context.return_value = {
            "themes": ["半导体"],
            "detail_mode": "summary",
        }
        reasoner = mock.Mock()
        reasoner.reason.return_value = _research_result(summary="完成")

        ResearchOrchestrator(
            registry=self._registry(),
            reasoner=reasoner,
            memory_store=memory,
        ).run(
            {"raw": "大盘", "intent": "help", "required_tools": ["data_trust"]},
            actor_key="hashed-actor",
        )

        evidence = reasoner.reason.call_args.args[0]
        self.assertEqual(evidence["research_preferences"]["themes"], ["半导体"])
        self.assertEqual(
            evidence["available_tools"],
            ["data_trust", "sector_flow", "sector_topic"],
        )

    def test_orchestrator_falls_back_when_reasoner_fails(self) -> None:
        class FailedReasoner:
            def reason(self, evidence):
                raise RuntimeError("fake timeout")

        outcome = ResearchOrchestrator(
            registry=self._registry(),
            reasoner=FailedReasoner(),
            max_rounds=2,
            max_tool_calls=8,
        ).run({"raw": "大盘", "intent": "help", "required_tools": ["data_trust"]})

        self.assertTrue(outcome.fallback_used)
        self.assertIsInstance(outcome.fallback_text, str)
        self.assertTrue(outcome.fallback_text)

    def test_stock_analysis_timeout_falls_back_to_partial_research_brief(self) -> None:
        class FailedReasoner:
            def reason(self, evidence):
                raise RuntimeError("fake timeout")

        registry = ToolRegistry()
        registry.register(
            LocalTool(
                "data_trust",
                lambda target: ToolResult(
                    "data_trust",
                    status="degraded",
                    data={"status": "stale", "latest_trade_date": "2026-06-26"},
                ),
            )
        )
        registry.register(
            LocalTool(
                "realtime_quote",
                lambda target: ToolResult(
                    "realtime_quote",
                    target,
                    "ok",
                    {
                        "status": "ok",
                        "market_session": "open",
                        "quotes": {
                            "000977": {
                                "name": "浪潮信息",
                                "price": 63.79,
                                "change_pct": -5.16,
                                "latest_quote_time": "2026-07-02 10:30:00",
                                "source": "a-stock-data/tencent",
                                "stale": False,
                            }
                        },
                    },
                    ["a-stock-data/tencent"],
                    "2026-07-02",
                ),
            )
        )
        registry.register(
            LocalTool(
                "stock_research_snapshot",
                lambda target: ToolResult(
                    "stock_research_snapshot",
                    target,
                    "ok",
                    {"profile": {"name": "浪潮信息"}, "factors": {}},
                    ["local"],
                    "2026-06-26",
                ),
            )
        )

        outcome = ResearchOrchestrator(
            registry=registry,
            reasoner=FailedReasoner(),
            max_tool_calls=8,
        ).run(
            {
                "raw": "分析浪潮信息",
                "intent": "stock_deep_analysis",
                "target": "000977",
                "entity": {"name": "浪潮信息"},
                "required_tools": ["data_trust", "realtime_quote", "stock_research_snapshot"],
            }
        )

        self.assertTrue(outcome.fallback_used)
        self.assertIn("个股研究｜浪潮信息（000977）", outcome.fallback_text)
        self.assertIn("实时价格 63.79 元", outcome.fallback_text)
        self.assertNotIn("数据状态：stale", outcome.fallback_text)


if __name__ == "__main__":
    unittest.main()
