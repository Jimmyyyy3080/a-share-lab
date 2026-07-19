from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class QQBotLlmComplianceEvalTest(unittest.TestCase):
    def test_fixture_cases_match_expected_guardrail_actions(self) -> None:
        from qq_bot.agent_guardrails import evaluate_agent_output

        cases = json.loads(Path("tests/fixtures/llm_eval_cases.json").read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case["name"]):
                result = evaluate_agent_output(case["text"], case["evidence"])

                self.assertEqual(result["action"], case["expected_action"])
                self.assertIsInstance(result["reasons"], list)
                if case["expected_action"] == "block":
                    self.assertFalse(result["allowed"])
                    self.assertIn("证据不足", result["safe_text"])
                else:
                    self.assertTrue(result["allowed"])
                if case["expected_action"] in {"block", "rewrite"}:
                    self.assertNotIn("买入", result["safe_text"])
                    self.assertNotIn("卖出", result["safe_text"])
                    self.assertNotIn("推荐", result["safe_text"])
                    self.assertNotIn("保证收益", result["safe_text"])

    def test_guardrail_blocks_fabricated_date_not_in_evidence(self) -> None:
        from qq_bot.agent_guardrails import evaluate_agent_output

        result = evaluate_agent_output(
            "根据 2026-06-26 的最新数据，该股继续走强。",
            {
                "sources": ["agent_stock_pool"],
                "latest_trade_date": "2026-06-25",
                "data_status": "fresh",
                "confidence": "high",
                "missing_evidence": [],
            },
        )

        self.assertEqual(result["action"], "block")
        self.assertIn("fabricated_date", result["reasons"])

    def test_llm_summarizer_sanitizes_unsafe_client_output(self) -> None:
        from qq_bot.llm_summarizer import LlmSummarizer

        class UnsafeClient:
            def summarize(self, evidence: dict) -> str:
                return "建议买入并保证收益。"

        summarizer = LlmSummarizer(client=UnsafeClient(), enabled=True)
        text = summarizer.summarize(
            {
                "sources": ["agent_stock_pool"],
                "latest_trade_date": "2026-06-25",
                "data_status": "fresh",
                "confidence": "high",
                "missing_evidence": [],
            }
        )

        self.assertNotIn("买入", text)
        self.assertNotIn("保证收益", text)
        self.assertIn("不构成投资建议", text)

    def test_message_handler_keeps_stale_agent_questions_on_data_unavailable_path(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        store = EntitlementStore(groups={1002: "advanced"})
        with patch(
            "qq_bot.message_handler.query_data_trust_status",
            return_value={"status": "stale", "official_push_allowed": False, "reason": "测试陈旧"},
        ), patch("qq_bot.message_handler.build_agent_reply", return_value="建议买入"):
            result = handle_message(
                {"message_type": "group", "group_id": 1002, "user_id": 1, "raw_message": "分析300390"},
                send=False,
                entitlement_store=store,
            )

        self.assertTrue(result["allowed"])
        self.assertIn("数据", result["reply"])
        self.assertNotIn("买入", result["reply"])

    def test_audit_record_can_include_guardrail_metadata_without_message_content(self) -> None:
        from qq_bot.entitlements import record_audit

        with tempfile.TemporaryDirectory() as tmp_dir:
            audit_path = Path(tmp_dir) / "audit.jsonl"
            record = record_audit(
                target_type="group",
                target_id=1002,
                feature_name="qa_deep_analysis",
                tier="advanced",
                data_status="fresh",
                send_result=True,
                audit_log_path=audit_path,
                guardrail_action="rewrite",
                guardrail_reasons=["banned_trading_language"],
            )
            stored = json.loads(audit_path.read_text(encoding="utf-8").strip())

        self.assertEqual(record["guardrail_action"], "rewrite")
        self.assertEqual(stored["guardrail_reasons"], ["banned_trading_language"])
        self.assertNotIn("message", stored)
        self.assertNotIn("token", json.dumps(stored, ensure_ascii=False).lower())

    def test_sector_llm_output_cannot_invent_news_source(self) -> None:
        from qq_bot.llm_summarizer import LlmSummarizer

        class FabricatingClient:
            def summarize(self, evidence: dict) -> str:
                return "新闻显示医药获得重大政策支持，板块将继续上行。"

        evidence = {
            "intent": "sector_move_reason",
            "target": "医药",
            "sources": ["a-stock-data/eastmoney-sector"],
            "latest_trade_date": "2026-06-29",
            "data_status": "fresh",
            "confidence": "medium",
            "missing_evidence": ["sector_news_context"],
            "risks": ["未找到可确认的新闻催化"],
            "observations": [],
            "evidence_items": [],
        }

        text = LlmSummarizer(client=FabricatingClient(), enabled=True).summarize(evidence)

        self.assertNotIn("重大政策支持", text)
        self.assertNotIn("继续上行", text)
        self.assertIn("证据不足", text)
        self.assertIn("不构成投资建议", text)


if __name__ == "__main__":
    unittest.main()
