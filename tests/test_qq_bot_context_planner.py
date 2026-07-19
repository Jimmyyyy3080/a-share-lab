from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from qq_bot.agent_planner import build_tool_plan, plan_tools
from qq_bot.agent_query import ConversationContext, build_structured_query, derive_actor_key
from qq_bot.entity_resolver import EntityCandidate, EntityResolver
from qq_bot.security_master import SecurityMaster, SecurityRecord


def _record(code: str, name: str) -> SecurityRecord:
    exchange = "XSHG" if code.startswith("6") else "XSHE"
    return SecurityRecord(
        security_id=f"{exchange}:{code}",
        code=code,
        name=name,
        exchange=exchange,
        listing_status="listed",
        trading_status="active",
        list_date="2000-01-01",
        delist_date="",
        aliases=(),
        former_codes=(),
        source="fixture",
        source_updated_at="2026-06-26T18:00:00+08:00",
        quality_flags=(),
    )


class QQBotContextPlannerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        master = root / "master.csv"
        SecurityMaster(
            [
                _record("300390", "天华新能"),
                _record("300750", "宁德时代"),
                _record("002407", "多氟多"),
                _record("000977", "浪潮信息"),
            ]
        ).save(master, root / "status.json")
        self.resolver = EntityResolver.from_paths(master)
        self.addCleanup(self.tmp.cleanup)

    def test_two_users_in_one_group_never_share_follow_up_context(self) -> None:
        context = ConversationContext()
        user_a = ("group", 1001, derive_actor_key("openid-user-a", salt="fixture"))
        user_b = ("group", 1001, derive_actor_key("openid-user-b", salt="fixture"))

        build_structured_query("分析天华新能", context=context, context_key=user_a, resolver=self.resolver)
        no_context = build_structured_query("财报呢", context=context, context_key=user_b, resolver=self.resolver)
        own_context = build_structured_query("财报呢", context=context, context_key=user_a, resolver=self.resolver)

        self.assertEqual(no_context["intent"], "clarification")
        self.assertEqual(own_context["target"], "300390")
        self.assertEqual(own_context["facets"], ["financials"])
        self.assertNotEqual(user_a[2], user_b[2])
        self.assertNotIn("openid-user-a", user_a[2])

    def test_follow_ups_reuse_entity_for_announcements_funds_and_compare(self) -> None:
        context = ConversationContext()
        key = ("group", 1001, "actor")
        first = build_structured_query("分析天华新能", context=context, context_key=key, resolver=self.resolver)
        announcement = build_structured_query("它最近有什么公告", context=context, context_key=key, resolver=self.resolver)
        capital = build_structured_query("资金怎么看", context=context, context_key=key, resolver=self.resolver)
        compare = build_structured_query("跟宁德比呢", context=context, context_key=key, resolver=self.resolver)

        self.assertEqual(first["entity"]["name"], "天华新能")
        self.assertEqual(announcement["target"], "300390")
        self.assertEqual(announcement["facets"], ["announcements"])
        self.assertEqual(capital["facets"], ["capital_flow"])
        self.assertEqual(compare["intent"], "compare")
        self.assertEqual(compare["target"], "300390,300750")

    def test_context_keeps_focus_entity_evidence_references_and_ttl(self) -> None:
        context = ConversationContext(ttl_seconds=1800)
        key = ("group", 1001, "actor")
        query = build_structured_query("分析天华新能", context=context, context_key=key, resolver=self.resolver)
        context.remember(key, query, evidence_refs=["E1", "E2"])

        recent = context.recent(key)

        self.assertEqual(recent["resolved_entity"]["canonical_id"], "300390")
        self.assertEqual(recent["prior_focus"], "")
        self.assertEqual(recent["evidence_refs"], ["E1", "E2"])
        self.assertIn("created_at", recent)

    def test_narrow_and_broad_plans_obey_external_call_budget(self) -> None:
        realtime = build_tool_plan({"intent": "realtime_quote", "required_tools": ["realtime_quote"]})
        announcement = build_tool_plan(
            {
                "intent": "stock_deep_analysis",
                "required_tools": ["data_trust", "stock_profile", "stock_announcements"],
                "facets": ["announcements"],
            }
        )
        broad = build_tool_plan(
            {
                "intent": "stock_deep_analysis",
                "required_tools": ["data_trust", "stock_profile", "stock_deep_factors"],
                "facets": ["announcements", "financials", "capital_flow", "industry", "reports"],
            },
            max_external_calls=3,
        )

        self.assertEqual(realtime["tools"], ["realtime_quote"])
        self.assertEqual(announcement["required_tools"][-1], "stock_announcements")
        self.assertEqual(broad["external_call_count"], 3)
        self.assertEqual(
            broad["optional_tools"],
            ["stock_announcements", "stock_financials", "stock_capital_flow"],
        )
        self.assertEqual(broad["dropped_optional"], ["stock_industry", "stock_reports"])
        self.assertLessEqual(broad["timeout_seconds"], 20)
        self.assertEqual(plan_tools({"intent": "realtime_quote", "required_tools": ["realtime_quote"]}), ["realtime_quote"])

    def test_broad_analysis_query_requests_all_facets_before_budgeting(self) -> None:
        query = build_structured_query("全面分析天华新能", resolver=self.resolver)
        plan = build_tool_plan(query, max_external_calls=3)

        self.assertEqual(
            query["facets"],
            ["capital_flow", "industry", "news", "events", "announcements", "financials", "reports", "dragon_tiger_detail"],
        )
        self.assertEqual(plan["external_call_count"], 3)
        self.assertEqual(
            plan["dropped_optional"],
            ["stock_events", "stock_announcements", "stock_financials", "stock_reports", "stock_dragon_tiger_detail"],
        )

    def test_plain_stock_analysis_uses_complete_bounded_research_plan(self) -> None:
        query = build_structured_query("分析浪潮信息", resolver=self.resolver)
        plan = build_tool_plan(query, max_external_calls=8)

        self.assertEqual(
            plan["tools"],
            [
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
            ],
        )

    def test_message_router_sends_domain_and_broad_questions_to_agent(self) -> None:
        from qq_bot.message_handler import parse_intent

        self.assertEqual(parse_intent("天华新能财报")["type"], "deep_analysis")
        self.assertEqual(parse_intent("全面分析天华新能")["type"], "deep_analysis")
        self.assertEqual(parse_intent("多氟多为什么涨停")["type"], "deep_analysis")

    def test_stock_move_reason_questions_resolve_entity_and_request_causal_evidence(self) -> None:
        for message in ("多氟多为什么涨停", "为什么多氟多涨停", "多氟多涨停原因"):
            with self.subTest(message=message):
                query = build_structured_query(message, resolver=self.resolver)
                plan = build_tool_plan(query, max_external_calls=3)

                self.assertEqual(query["intent"], "stock_deep_analysis")
                self.assertEqual(query["target"], "002407")
                self.assertEqual(query["focus"], "涨停原因")
                self.assertTrue(query["realtime_required"])
                self.assertIn("realtime_quote", plan["tools"])
                self.assertIn("stock_deep_factors", plan["tools"])
                self.assertEqual(
                    plan["optional_tools"],
                    ["stock_capital_flow", "stock_industry", "stock_news"],
                )

    def test_sector_move_reason_plan_uses_realtime_topic_and_news(self) -> None:
        resolver = EntityResolver(
            [
                (
                    EntityCandidate("sector", "医药", "医药", 1.0, "canonical"),
                    ["医药", "医药板块", "医药生物"],
                )
            ]
        )

        query = build_structured_query("今天医药为什么上涨", resolver=resolver)
        plan = build_tool_plan(query, max_external_calls=3)

        self.assertEqual((query["intent"], query["topic"]), ("sector_move_reason", "医药"))
        self.assertEqual(
            plan["required_tools"],
            ["data_trust", "sector_realtime_snapshot", "sector_topic", "sector_flow"],
        )
        self.assertEqual(plan["optional_tools"], ["sector_news_context"])
        self.assertEqual(plan["external_call_count"], 3)

    def test_cross_class_move_collision_requires_clarification_before_tools(self) -> None:
        resolver = EntityResolver(
            [
                (
                    EntityCandidate("stock", "300093", "金刚光伏", 1.0, "canonical"),
                    ["光伏", "金刚光伏"],
                ),
                (
                    EntityCandidate("sector", "光伏设备", "光伏设备", 1.0, "canonical"),
                    ["光伏", "光伏板块"],
                ),
            ]
        )

        query = build_structured_query("光伏为什么上涨", resolver=resolver)

        self.assertEqual(query["intent"], "clarification")
        self.assertEqual(query["clarification_reason"], "ambiguous_entity")
        self.assertEqual({item["kind"] for item in query["clarification_candidates"]}, {"stock", "sector"})
        self.assertEqual(query["required_tools"], ["data_trust"])

    def test_explicit_sector_marker_resolves_sector_despite_stock_alias_collision(self) -> None:
        resolver = EntityResolver(
            [
                (
                    EntityCandidate("stock", "300093", "金刚光伏", 1.0, "canonical"),
                    ["光伏", "金刚光伏"],
                ),
                (
                    EntityCandidate("sector", "光伏设备", "光伏设备", 1.0, "canonical"),
                    ["光伏", "光伏板块"],
                ),
            ]
        )

        query = build_structured_query("光伏板块为什么拉升", resolver=resolver)

        self.assertEqual(query["intent"], "sector_move_reason")
        self.assertEqual(query["topic"], "光伏设备")
        self.assertEqual(query["entity"]["kind"], "sector")

    def test_movement_clarification_follow_up_resumes_original_question(self) -> None:
        resolver = EntityResolver(
            [
                (
                    EntityCandidate("sector", "半导体", "半导体", 1.0, "canonical"),
                    ["半导体", "芯片"],
                ),
                (
                    EntityCandidate("stock", "603290", "斯达半导", 1.0, "canonical"),
                    ["斯达半导", "半导体"],
                ),
                (
                    EntityCandidate("stock", "688261", "东微半导", 1.0, "canonical"),
                    ["东微半导", "半导体"],
                ),
            ]
        )
        context = ConversationContext()
        key = ("group", 1001, "actor-a")

        first = build_structured_query(
            "半导体为什么上涨", context=context, context_key=key, resolver=resolver
        )
        follow_up = build_structured_query(
            "半导体", context=context, context_key=key, resolver=resolver
        )

        self.assertEqual(first["intent"], "clarification")
        self.assertEqual(first["pending_movement"], "上涨")
        self.assertEqual(follow_up["intent"], "sector_move_reason")
        self.assertEqual(follow_up["topic"], "半导体")
        self.assertEqual(follow_up["focus"], "上涨原因")
        self.assertEqual(
            build_tool_plan(follow_up)["tools"],
            ["data_trust", "sector_realtime_snapshot", "sector_topic", "sector_flow", "sector_news_context"],
        )

    def test_standalone_exact_sector_name_routes_to_sector_topic(self) -> None:
        resolver = EntityResolver(
            [
                (
                    EntityCandidate("sector", "半导体", "半导体", 1.0, "canonical"),
                    ["半导体", "芯片"],
                )
            ]
        )

        query = build_structured_query("半导体", resolver=resolver)

        self.assertEqual(query["intent"], "sector_topic")
        self.assertEqual(query["topic"], "半导体")

    def test_movement_clarification_resume_is_generic_across_entities(self) -> None:
        cases = (
            ("半导体", "半导体", "半导体", "斯达半导", "603290"),
            ("光伏", "板块光伏", "光伏设备", "金刚光伏", "300093"),
            ("动力", "600001", "", "动力科技", "600001"),
        )
        for subject, follow_up, expected_sector, stock_name, stock_code in cases:
            with self.subTest(subject=subject, follow_up=follow_up):
                sector_name = expected_sector or subject
                resolver = EntityResolver(
                    [
                        (
                            EntityCandidate("sector", sector_name, sector_name, 1.0, "canonical"),
                            [sector_name, subject],
                        ),
                        (
                            EntityCandidate("stock", stock_code, stock_name, 1.0, "canonical"),
                            [stock_name, subject],
                        ),
                    ]
                )
                context = ConversationContext()
                key = ("group", 1001, subject)

                first = build_structured_query(
                    f"{subject}为什么上涨", context=context, context_key=key, resolver=resolver
                )
                resumed = build_structured_query(
                    follow_up, context=context, context_key=key, resolver=resolver
                )

                self.assertEqual(first["intent"], "clarification")
                if expected_sector:
                    self.assertEqual(resumed["intent"], "sector_move_reason")
                    self.assertEqual(resumed["topic"], expected_sector)
                else:
                    self.assertEqual(resumed["intent"], "stock_deep_analysis")
                    self.assertEqual(resumed["target"], stock_code)

    def test_message_handler_isolates_two_users_in_same_group(self) -> None:
        from qq_bot import message_handler
        from qq_bot.entitlements import EntitlementStore

        message_handler._CONVERSATION_CONTEXT = ConversationContext()
        store = EntitlementStore(groups={1001: "advanced"})
        trust = {"status": "fresh", "official_push_allowed": True, "latest_trade_date": "2026-06-26"}
        with patch("qq_bot.message_handler.query_data_trust_status", return_value=trust), patch(
            "qq_bot.message_handler.build_agent_reply",
            side_effect=lambda query, **_: "mootdx_finance"
            if query.get("facets") == ["financials"]
            else "analysis",
        ):
            first = message_handler.handle_message(
                {"message_type": "group", "group_id": 1001, "user_id": 11, "raw_message": "分析天华新能"},
                send=False,
                entitlement_store=store,
            )
            second_user = message_handler.handle_message(
                {"message_type": "group", "group_id": 1001, "user_id": 22, "raw_message": "财报呢"},
                send=False,
                entitlement_store=store,
            )
            first_user = message_handler.handle_message(
                {"message_type": "group", "group_id": 1001, "user_id": 11, "raw_message": "财报呢"},
                send=False,
                entitlement_store=store,
            )

        self.assertTrue(first["allowed"])
        self.assertIn("需要你补充", second_user["reply"])
        self.assertNotIn("需要你补充", first_user["reply"])
        self.assertIn("mootdx_finance", first_user["reply"])

    def test_official_actor_key_is_non_reversible_and_author_specific(self) -> None:
        from qq_bot.official_bot import _official_actor_key

        class Author:
            def __init__(self, value):
                self.member_openid = value

        class Message:
            def __init__(self, value):
                self.author = Author(value)
                self.id = "message-id"

        first = _official_actor_key(Message("official-openid-a"))
        second = _official_actor_key(Message("official-openid-b"))

        self.assertNotEqual(first, second)
        self.assertNotIn("official-openid", first)
        self.assertEqual(len(first), 32)


if __name__ == "__main__":
    unittest.main()
