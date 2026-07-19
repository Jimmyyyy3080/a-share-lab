from __future__ import annotations

import json
import unittest
from unittest.mock import patch


class RealtimeStructuredQueryTest(unittest.TestCase):
    @staticmethod
    def _resolver():
        from qq_bot.entity_resolver import EntityCandidate, EntityResolver

        return EntityResolver(
            [
                (
                    EntityCandidate("stock", "000977", "浪潮信息", 1.0, "canonical"),
                    ["000977", "浪潮信息", "浪潮"],
                )
            ]
        )

    def test_realtime_and_order_book_phrases_have_explicit_intents(self) -> None:
        from qq_bot.agent_query import build_structured_query
        from qq_bot.agent_planner import plan_tools

        cases = {
            "实时300390": ("realtime_quote", "300390", ["realtime_quote"]),
            "300390现在多少钱": ("realtime_quote", "300390", ["realtime_quote"]),
            "300390实时行情": ("realtime_quote", "300390", ["realtime_quote"]),
            "盘口300390": ("order_book", "300390", ["order_book"]),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                query = build_structured_query(text)
                self.assertEqual(query["intent"], expected[0])
                self.assertEqual(query["target"], expected[1])
                self.assertEqual(plan_tools(query), expected[2])

    def test_specific_data_boundary_does_not_downgrade_an_otherwise_answered_query(self) -> None:
        from qq_bot.llm_summarizer import _reply_with_coverage

        result = _reply_with_coverage(
            {
                "query_unit_id": "q1",
                "intent": "sector_topic",
                "topic": "半导体",
                "entity": {
                    "kind": "sector",
                    "canonical_id": "半导体",
                    "name": "半导体",
                },
            },
            (
                "【结论】板块价格、扩散和前排结构已经完成分析。\n"
                "【数据边界】融资余额数据不可用，其他维度仍按已列证据完成分析。"
            ),
            {
                "data_status": "degraded",
                "evidence_items": [
                    {
                        "evidence_id": "E1",
                        "tool_name": "sector_topic",
                        "record": {"change_pct": -1.2},
                    }
                ],
                "missing_evidence": ["融资余额"],
            },
        )

        self.assertEqual(result["status"], "answered")
        self.assertEqual(result["evidence_ids"], ["E1"])

    def test_stock_name_realtime_phrase_resolves_to_canonical_code(self) -> None:
        from qq_bot.agent_query import build_structured_query

        query = build_structured_query("浪潮信息现在多少钱", resolver=self._resolver())

        self.assertEqual(query["intent"], "realtime_quote")
        self.assertEqual(query["target"], "000977")
        self.assertEqual(query["entity"]["name"], "浪潮信息")
        self.assertEqual(query["required_tools"], ["realtime_quote"])

    def test_message_router_keeps_stock_name_realtime_question_out_of_help(self) -> None:
        from qq_bot import agent_query
        from qq_bot.message_handler import parse_intent

        with patch.object(agent_query, "_DEFAULT_RESOLVER", self._resolver()):
            intent = parse_intent("浪潮信息现在多少钱")

        self.assertEqual(intent["type"], "realtime_quote")
        self.assertEqual(intent["target"], "000977")

    def test_ambiguous_stock_name_realtime_phrase_requires_clarification(self) -> None:
        from qq_bot.agent_query import build_structured_query
        from qq_bot.entity_resolver import EntityCandidate, EntityResolver

        resolver = EntityResolver(
            [
                (EntityCandidate("stock", "000001", "同名甲", 1.0, "canonical"), ["同名"]),
                (EntityCandidate("stock", "000002", "同名乙", 1.0, "canonical"), ["同名"]),
            ]
        )

        query = build_structured_query("同名现在多少钱", resolver=resolver)

        self.assertEqual(query["intent"], "clarification")
        self.assertEqual(query["clarification_reason"], "ambiguous_entity")
        self.assertEqual({item["canonical_id"] for item in query["clarification_candidates"]}, {"000001", "000002"})


class RealtimeToolEvidenceTest(unittest.TestCase):
    def test_realtime_tool_builds_session_aware_evidence(self) -> None:
        from qq_bot.agent_query import build_structured_query
        from qq_bot.agent_planner import plan_tools
        from qq_bot.evidence import build_evidence_pack
        from qq_bot.tools import create_default_registry

        class MarketService:
            def quotes(self, codes: list[str]) -> dict:
                return {
                    "status": "ok",
                    "source": "a-stock-data/hybrid",
                    "market_session": "market_closed",
                    "quotes": {
                        "300390": {
                            "code": "300390",
                            "name": "天华新能",
                            "price": 87.7,
                            "change_pct": -7.66,
                            "latest_quote_time": "2026-06-26 15:00:00",
                            "fetched_at": "2026-06-27 11:00:00",
                            "source": "a-stock-data/tencent",
                            "stale": False,
                            "fallback_used": False,
                        }
                    },
                    "missing_codes": [],
                    "reason": "",
                }

            def order_book(self, code: str) -> dict:
                return {"status": "empty", "code": code, "source": "a-stock-data/mootdx", "reason": "休市无盘口"}

        query = build_structured_query("实时300390")
        tools = plan_tools(query)
        registry = create_default_registry(market_service=MarketService())
        evidence = build_evidence_pack(
            question=query["raw"],
            intent=query["intent"],
            target=query["target"],
            tool_results=[registry.run("realtime_quote", "300390")],
            required_tools=tools,
        )

        self.assertEqual(evidence["data_status"], "ok")
        self.assertEqual(evidence["market_session"], "market_closed")
        self.assertEqual(evidence["quote_time"], "2026-06-26 15:00:00")
        self.assertEqual(evidence["latest_trade_date"], "2026-06-26")
        self.assertEqual(evidence["metrics"]["price"], 87.7)
        self.assertIn("a-stock-data/tencent", evidence["sources"])

    def test_order_book_failure_is_missing_evidence(self) -> None:
        from qq_bot.evidence import build_evidence_pack
        from qq_bot.tools import create_default_registry

        class MarketService:
            def quotes(self, codes: list[str]) -> dict:
                return {"status": "empty", "quotes": {}}

            def order_book(self, code: str) -> dict:
                return {"status": "failed", "code": code, "source": "a-stock-data/mootdx", "reason": "source offline"}

        result = create_default_registry(market_service=MarketService()).run("order_book", "300390")
        evidence = build_evidence_pack(
            question="盘口300390",
            intent="order_book",
            target="300390",
            tool_results=[result],
            required_tools=["order_book"],
        )

        self.assertIn("order_book", evidence["missing_evidence"])
        self.assertIn("source offline", " ".join(evidence["risks"]))

    def test_realtime_evidence_serializer_keeps_market_metadata_without_secrets(self) -> None:
        from qq_bot.llm_provider import serialize_evidence_for_llm

        raw = serialize_evidence_for_llm(
            {
                "question": "实时300390",
                "intent": "realtime_quote",
                "target": "300390",
                "data_status": "ok",
                "market_session": "open",
                "quote_time": "2026-06-26 10:01:02",
                "fetch_time": "2026-06-26 10:01:03",
                "fallback_used": False,
                "sources": ["a-stock-data/tencent"],
                "observations": [{"data": {"price": 10.5, "api_key": "hidden"}}],
                "metrics": {"price": 10.5},
            }
        )
        payload = json.loads(raw)

        self.assertEqual(payload["market_session"], "open")
        self.assertEqual(payload["quote_time"], "2026-06-26 10:01:02")
        self.assertNotIn("hidden", raw)


class RealtimeReplyTest(unittest.TestCase):
    def test_v2_realtime_reply_uses_verified_quote_when_reasoner_returns_no_text(self) -> None:
        from qq_bot.llm_summarizer import _render_verified_outcome

        reply = _render_verified_outcome(
            {"intent": "realtime_quote", "target": "000977"},
            {"summary": "", "confirmed_facts": [], "interpretations": [], "watch_points": []},
            {
                "intent": "realtime_quote",
                "target": "000977",
                "data_status": "ok",
                "market_session": "market_closed",
                "quote_time": "2026-07-02 16:14:12",
                "stale": False,
                "sources": ["a-stock-data/tencent"],
                "metrics": {
                    "price": 63.79,
                    "change_pct": -5.16,
                    "open": 65.0,
                    "high": 66.98,
                    "low": 63.5,
                    "amount": 4_706_240_000.0,
                    "turnover_pct": 4.94,
                },
                "observations": [
                    {
                        "tool_name": "realtime_quote",
                        "data": {"quotes": {"000977": {"name": "浪潮信息"}}},
                    }
                ],
                "missing_evidence": [],
                "risks": [],
            },
        )

        self.assertIn("浪潮信息（000977）", reply)
        self.assertIn("现价 63.79 元", reply)
        self.assertIn("涨跌幅 -5.16%", reply)
        self.assertIn("成交额 47.06 亿元", reply)
        self.assertIn("行情时间：2026-07-02 16:14:12", reply)
        self.assertIn("数据来源：a-stock-data/tencent", reply)
        self.assertNotIn("当前证据不足", reply)

    def test_llm_reply_cannot_omit_realtime_source_timestamp_or_stale_state(self) -> None:
        from qq_bot.llm_summarizer import LlmSummarizer

        class Provider:
            def summarize(self, evidence: dict) -> dict:
                return {"ok": True, "text": "天华新能当前价格为86.19元。"}

        reply = LlmSummarizer(provider=Provider(), enabled=True).summarize(
            {
                "intent": "realtime_quote",
                "target": "300390",
                "data_status": "ok",
                "market_session": "market_closed",
                "quote_time": "2026-06-26 16:14:39",
                "latest_trade_date": "2026-06-26",
                "confidence": "high",
                "sources": ["a-stock-data/tencent"],
                "metrics": {"price": 86.19},
                "risks": [],
                "missing_evidence": [],
                "observations": [],
            }
        )

        self.assertIn("数据来源：a-stock-data/tencent", reply)
        self.assertIn("行情时间：2026-06-26 16:14:39", reply)
        self.assertIn("过期判断：否", reply)
        self.assertIn("市场状态：已休市", reply)

    def test_deterministic_reply_contains_exact_realtime_evidence(self) -> None:
        from qq_bot.llm_summarizer import format_evidence_reply

        reply = format_evidence_reply(
            {
                "intent": "realtime_quote",
                "target": "300390",
                "data_status": "ok",
                "market_session": "open",
                "quote_time": "2026-06-26 10:01:02",
                "latest_trade_date": "2026-06-26",
                "confidence": "high",
                "sources": ["a-stock-data/tencent"],
                "metrics": {"price": 10.5, "change_pct": 2.1},
                "risks": [],
                "missing_evidence": [],
                "observations": [],
            }
        )

        self.assertIn("实时行情", reply)
        self.assertIn("行情时间：2026-06-26 10:01:02", reply)
        self.assertIn("过期判断：否", reply)
        self.assertIn("price=10.5", reply)
        self.assertIn("a-stock-data/tencent", reply)
        self.assertNotIn("买入", reply)
        self.assertNotIn("卖出", reply)

    def test_advanced_group_routes_realtime_question_through_agent(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        store = EntitlementStore(groups={1001: "basic", 1002: "advanced"})
        with patch("qq_bot.message_handler.build_agent_reply", return_value="实时证据回答") as agent:
            denied = handle_message(
                {"message_type": "group", "group_id": 1001, "user_id": 1, "raw_message": "实时300390"},
                send=False,
                entitlement_store=store,
            )
            allowed = handle_message(
                {"message_type": "group", "group_id": 1002, "user_id": 1, "raw_message": "实时300390"},
                send=False,
                entitlement_store=store,
            )

        self.assertFalse(denied["allowed"])
        self.assertTrue(allowed["allowed"])
        self.assertIn("实时证据回答", allowed["reply"])
        agent.assert_called_once()


if __name__ == "__main__":
    unittest.main()
