from __future__ import annotations

import unittest
from unittest.mock import Mock, patch


class QQBotAIQAAssistantTest(unittest.TestCase):
    def test_v2_stock_and_sector_questions_use_partial_research_when_push_is_degraded(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import _reply_for_entitlement, parse_intent

        store = EntitlementStore(groups={1002: "advanced"})
        with patch(
            "qq_bot.message_handler.query_data_trust_status",
            return_value={"status": "degraded", "official_push_allowed": False},
        ), patch(
            "qq_bot.message_handler.QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT", "on"
        ), patch(
            "qq_bot.message_handler.build_agent_reply",
            side_effect=("完整个股研究", "完整板块研究"),
        ) as builder:
            stock_reply, stock_allowed, _, _ = _reply_for_entitlement(
                parse_intent("浪潮信息"),
                "group",
                1002,
                entitlement_store=store,
                actor_key="actor",
            )
            sector_reply, sector_allowed, _, _ = _reply_for_entitlement(
                parse_intent("今天锂电怎么看"),
                "group",
                1002,
                entitlement_store=store,
                actor_key="actor",
            )

        self.assertTrue(stock_allowed)
        self.assertTrue(sector_allowed)
        self.assertIn("完整个股研究", stock_reply)
        self.assertIn("完整板块研究", sector_reply)
        self.assertEqual(builder.call_count, 2)

    def test_v2_stock_analysis_keeps_realtime_path_when_daily_history_is_stale(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import _reply_for_entitlement, parse_intent

        with patch(
            "qq_bot.message_handler.query_data_trust_status",
            return_value={"status": "stale", "official_push_allowed": False},
        ), patch(
            "qq_bot.message_handler.QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT", "on"
        ), patch(
            "qq_bot.message_handler.build_agent_reply", return_value="V2 局部降级回答"
        ) as builder:
            reply, allowed, _, _ = _reply_for_entitlement(
                parse_intent("分析300390"),
                "group",
                1002,
                entitlement_store=EntitlementStore(groups={1002: "advanced"}),
                actor_key="actor",
            )

        self.assertTrue(allowed)
        self.assertIn("V2 局部降级回答", reply)
        builder.assert_called_once()
    def test_build_structured_query_supports_stock_sector_market_watch_and_compare(self) -> None:
        from qq_bot.agent_query import build_structured_query

        cases = {
            "分析300390": ("stock_deep_analysis", "300390", ""),
            "今天锂电怎么看": ("sector_topic", "", "锂电池"),
            "大盘": ("market_status", "", ""),
            "观察池": ("watch_pool", "", ""),
            "比较300390和600519": ("compare", "300390,600519", ""),
            "随便聊聊": ("help", "", ""),
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                query = build_structured_query(raw)
                self.assertEqual((query["intent"], query["target"], query["topic"]), expected)
                self.assertIn("required_tools", query)

    def test_planner_maps_structured_queries_to_known_tools_only(self) -> None:
        from qq_bot.agent_planner import plan_tools

        stock_plan = plan_tools({"intent": "stock_deep_analysis", "required_tools": []})
        sector_plan = plan_tools({"intent": "sector_topic", "required_tools": []})
        unknown_plan = plan_tools({"intent": "__import__('os').system('rm -rf /')", "required_tools": ["shell"]})

        self.assertEqual(
            stock_plan,
            [
                "data_trust",
                "realtime_quote",
                "stock_research_snapshot",
                "stock_announcements",
                "stock_financials",
                "stock_capital_flow",
                "stock_industry",
                "stock_reports",
                "stock_news",
                "stock_events",
            ],
        )
        self.assertEqual(sector_plan, ["data_trust", "sector_topic"])
        self.assertEqual(unknown_plan, ["data_trust"])
        self.assertNotIn("shell", unknown_plan)

    def test_build_agent_reply_uses_evidence_sources_and_latest_date(self) -> None:
        from qq_bot.agent_query import build_structured_query
        from qq_bot.llm_summarizer import build_agent_reply
        from qq_bot.tools import ToolResult, ToolRegistry, LocalTool

        def data_trust(_: str = "") -> ToolResult:
            return ToolResult(
                "data_trust",
                "",
                "ok",
                {"status": "fresh", "latest_trade_date": "2026-06-25", "sources": ["data_freshness"]},
                ["data_freshness"],
                "2026-06-25",
            )

        def realtime(_: str = "") -> ToolResult:
            return ToolResult(
                "realtime_quote",
                "300390",
                "ok",
                {
                    "status": "ok",
                    "market_session": "open",
                    "quotes": {
                        "300390": {
                            "name": "天华新能",
                            "price": 88.1,
                            "latest_quote_time": "2026-06-25 10:30:00",
                            "source": "a-stock-data/tencent",
                            "stale": False,
                        }
                    },
                },
                ["a-stock-data/tencent"],
                "2026-06-25",
            )

        def snapshot(_: str = "") -> ToolResult:
            return ToolResult(
                "stock_research_snapshot",
                "300390",
                "ok",
                {
                    "profile": {"name": "天华新能", "latest_trade_date": "2026-06-25"},
                    "factors": {"stock": {"final_score": 88}},
                },
                ["agent_stock_pool", "akquant_factor_scores"],
                "2026-06-25",
            )

        def domain(name: str, source: str):
            return lambda target: ToolResult(
                name,
                target,
                "ok",
                {"records": [{"title": name}]},
                [source],
                "2026-06-25",
            )

        registry = ToolRegistry()
        registry.register(LocalTool("data_trust", data_trust))
        registry.register(LocalTool("realtime_quote", realtime))
        registry.register(LocalTool("stock_research_snapshot", snapshot))
        for name, source in (
            ("stock_announcements", "announcements"),
            ("stock_financials", "financials"),
            ("stock_capital_flow", "capital_flow"),
            ("stock_industry", "industry"),
            ("stock_reports", "reports"),
        ):
            registry.register(LocalTool(name, domain(name, source)))

        reply = build_agent_reply(build_structured_query("分析300390"), registry=registry)

        self.assertIn("AI研究助手", reply)
        self.assertIn("天华新能", reply)
        self.assertIn("行情有效日：2026-06-25", reply)
        for source in ("agent_stock_pool", "akquant_factor_scores", "data_freshness"):
            self.assertIn(source, reply)
        self.assertIn("证据置信度：medium", reply)
        self.assertIn("工具未注册：stock_news", reply)
        self.assertNotIn("买入", reply)
        self.assertNotIn("卖出", reply)

    def test_llm_summarizer_receives_only_evidence_pack(self) -> None:
        from qq_bot.llm_summarizer import LlmSummarizer

        calls: list[dict] = []

        class FakeClient:
            def summarize(self, evidence: dict) -> str:
                calls.append(evidence)
                return "基于证据的摘要"

        evidence = {
            "question": "分析300390",
            "intent": "stock_deep_analysis",
            "target": "300390",
            "sources": ["agent_stock_pool"],
            "latest_trade_date": "2026-06-25",
            "confidence": "high",
            "observations": [{"tool_name": "stock_profile", "data": {"name": "天华新能"}}],
            "risks": [],
            "missing_evidence": [],
        }

        summarizer = LlmSummarizer(client=FakeClient(), enabled=True)
        text = summarizer.summarize(evidence)

        self.assertEqual(text, "基于证据的摘要")
        self.assertEqual(calls, [evidence])
        self.assertNotIn("raw_message", calls[0])
        self.assertNotIn("token", str(calls[0]).lower())

    def test_message_handler_routes_advanced_questions_through_agent_and_preserves_gates(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        store = EntitlementStore(groups={1001: "basic", 1002: "advanced"})
        with patch("qq_bot.message_handler.query_data_trust_status", return_value={"status": "fresh", "official_push_allowed": True}):
            denied = handle_message(
                {"message_type": "group", "group_id": 1001, "user_id": 1, "raw_message": "分析300390"},
                send=False,
                entitlement_store=store,
            )
            allowed = handle_message(
                {"message_type": "group", "group_id": 1002, "user_id": 1, "raw_message": "分析300390"},
                send=False,
                entitlement_store=store,
            )

        self.assertFalse(denied["allowed"])
        self.assertIn("订阅权限不足", denied["reply"])
        self.assertTrue(allowed["allowed"])
        self.assertIn("AI研究助手", allowed["reply"])
        self.assertIn("证据来源", allowed["reply"])

    def test_follow_up_question_uses_recent_target_context(self) -> None:
        from qq_bot.agent_query import ConversationContext, build_structured_query

        context = ConversationContext()
        key = ("group", 1002)
        first = build_structured_query("分析300390", context=context, context_key=key)
        follow_up = build_structured_query("它的风险呢", context=context, context_key=key)

        self.assertEqual(first["target"], "300390")
        self.assertEqual(follow_up["intent"], "stock_deep_analysis")
        self.assertEqual(follow_up["target"], "300390")
        self.assertIn("风险", follow_up["focus"])

    def test_v2_flag_routes_agent_query_through_orchestrator_and_preserves_fallback(self) -> None:
        from qq_bot import llm_summarizer

        orchestrator = patch("qq_bot.research_orchestrator.ResearchOrchestrator").start()
        self.addCleanup(patch.stopall)
        instance = orchestrator.return_value
        instance.run.return_value = type(
            "Outcome",
            (),
            {
                "fallback_used": True,
                "fallback_text": "确定性兜底",
                "research_result": {},
                "evidence": {},
            },
        )()

        with patch.object(llm_summarizer, "QQ_BOT_RESEARCH_AGENT_V2_ENABLED", True):
            text = llm_summarizer.build_agent_reply(
                {"raw": "半导体怎么看", "intent": "sector_topic", "target": "半导体"},
                orchestrator=instance,
                actor_key="hashed-actor",
            )

        self.assertEqual(text, "确定性兜底")
        instance.run.assert_called_once_with(
            {"raw": "半导体怎么看", "intent": "sector_topic", "target": "半导体"},
            actor_key="hashed-actor",
        )

    def test_agent_reply_uses_qq_renderer_for_verified_v2_theme_outcome(self) -> None:
        from qq_bot import llm_summarizer

        outcome = Mock(
            fallback_used=False,
            research_result={
                "summary": "资金与价格同步改善。",
                "confirmed_facts": [],
                "interpretations": [{"text": "短期资金回流，但仍需确认持续性。"}],
                "hypotheses": [],
                "scenarios": [],
                "watch_points": ["观察扩散度"],
                "data_caveats": [],
            },
            evidence={
                "intent": "sector_topic",
                "target": "半导体",
                "latest_trade_date": "2026-07-01",
                "confidence": "high",
                "metrics": {
                    "change_pct": 2.5,
                    "breadth_ratio": 0.7,
                    "persistence_days": 3,
                    "main_flow_1d_yi": 12.3,
                    "main_flow_3d_yi": 20.1,
                    "main_flow_5d_yi": 31.2,
                    "main_flow_10d_yi": 45.6,
                },
                "cache_state": {"hit_count": 3},
            },
        )
        orchestrator = Mock()
        orchestrator.run.return_value = outcome

        with patch.object(llm_summarizer, "QQ_BOT_RESEARCH_AGENT_V2_ENABLED", True):
            text = llm_summarizer.build_agent_reply(
                {"raw": "半导体怎么看", "intent": "sector_topic", "target": "半导体"},
                orchestrator=orchestrator,
            )

        self.assertTrue(text.startswith("🔎 主题查询｜半导体近期表现"))
        self.assertIn("近1日主力净流入 12.3 亿元", text)
        self.assertIn("【结论】", text)
        self.assertNotIn("cache_state", text)

    def test_v2_reply_can_return_semantic_coverage_metadata(self) -> None:
        from qq_bot import llm_summarizer

        outcome = Mock(
            fallback_used=False,
            fallback_text="",
            research_result={
                "summary": "",
                "confirmed_facts": [],
                "interpretations": [],
                "watch_points": [],
            },
            evidence={
                "intent": "compare",
                "evidence_items": [{"evidence_id": "E1"}, {"evidence_id": "E2"}],
                "research_pro_comparison": {
                    "leader_code": "000977",
                    "decisive_metric_count": 1,
                    "subjects": [
                        {"code": "000977", "name": "浪潮信息", "pct_20d": 2.0, "advantages": ["20日趋势"]},
                        {"code": "603019", "name": "中科曙光", "pct_20d": -1.0, "advantages": []},
                    ],
                    "limitations": [],
                },
            },
        )
        orchestrator = Mock()
        orchestrator.run.return_value = outcome
        query = {
            "raw": "浪潮信息和中科曙光哪个更强",
            "intent": "compare",
            "target": "000977,603019",
            "requested_intents": ["comparison"],
            "answer_requirements": ["comparison"],
            "comparison_entities": [
                {"canonical_id": "000977", "name": "浪潮信息"},
                {"canonical_id": "603019", "name": "中科曙光"},
            ],
        }

        with patch.object(llm_summarizer, "QQ_BOT_RESEARCH_AGENT_V2_ENABLED", True):
            result = llm_summarizer.build_agent_reply(
                query,
                orchestrator=orchestrator,
                return_metadata=True,
            )

        self.assertEqual(result["status"], "answered")
        self.assertEqual(result["subject_ids"], ["000977", "603019"])
        self.assertEqual(result["answered_intents"], ["comparison"])
        self.assertEqual(result["evidence_ids"], ["E1", "E2"])

    def test_message_handler_passes_actor_key_to_v2_reply_builder(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import _reply_for_entitlement, parse_intent

        with patch(
            "qq_bot.message_handler.query_data_trust_status",
            return_value={"status": "fresh", "official_push_allowed": True},
        ), patch("qq_bot.message_handler.build_agent_reply", return_value="研究回复") as builder:
            reply, allowed, _, _ = _reply_for_entitlement(
                parse_intent("分析300390"),
                "group",
                1002,
                entitlement_store=EntitlementStore(groups={1002: "advanced"}),
                actor_key="hashed-actor",
            )

        self.assertTrue(allowed)
        self.assertIn("研究回复", reply)
        self.assertEqual(builder.call_args.kwargs["actor_key"], "hashed-actor")


if __name__ == "__main__":
    unittest.main()
