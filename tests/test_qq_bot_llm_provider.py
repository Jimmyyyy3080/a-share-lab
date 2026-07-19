from __future__ import annotations

import importlib
import json
import os
import unittest
from unittest.mock import patch


class QQBotLlmProviderTest(unittest.TestCase):
    def test_llm_config_defaults_are_off_and_keyless_import_is_safe(self) -> None:
        from qq_bot import config

        self.assertFalse(config.QQ_BOT_LLM_ENABLED)
        self.assertEqual(config.QQ_BOT_LLM_PROVIDER, "disabled")
        self.assertEqual(config.QQ_BOT_LLM_MODEL, "")
        self.assertEqual(config.QQ_BOT_LLM_TIMEOUT_SECONDS, 8.0)
        self.assertEqual(config.QQ_BOT_LLM_MAX_EVIDENCE_CHARS, 12000)

    def test_disabled_provider_returns_empty_text_without_raising(self) -> None:
        from qq_bot.llm_provider import DisabledLlmProvider

        result = DisabledLlmProvider().summarize({"question": "分析300390"})

        self.assertFalse(result["ok"])
        self.assertEqual(result["text"], "")
        self.assertIn("disabled", result["reason"])

    def test_serializer_keeps_only_evidence_keys_and_removes_sensitive_fields(self) -> None:
        from qq_bot.llm_provider import serialize_evidence_for_llm

        evidence = {
            "question": "分析300390",
            "intent": "stock_deep_analysis",
            "target": "300390",
            "data_status": "fresh",
            "latest_trade_date": "2026-06-25",
            "sources": ["agent_stock_pool"],
            "observations": [{"data": {"name": "天华新能", "token": "SHOULD_NOT_LEAK"}}],
            "metrics": {"score": 88},
            "risks": [],
            "missing_evidence": [],
            "confidence": "high",
            "raw_message": "secret",
            "app_secret": "SHOULD_NOT_LEAK",
        }

        text = serialize_evidence_for_llm(evidence, max_chars=1000)
        payload = json.loads(text)

        self.assertEqual(set(payload), {
            "question",
            "intent",
            "target",
            "data_status",
            "latest_trade_date",
            "sources",
            "observations",
            "metrics",
            "risks",
            "missing_evidence",
            "confidence",
        })
        self.assertNotIn("SHOULD_NOT_LEAK", text)
        self.assertNotIn("token", text.lower())
        self.assertNotIn("app_secret", text.lower())

    def test_serializer_keeps_safe_tool_catalog_and_research_preferences(self) -> None:
        from qq_bot.llm_provider import serialize_evidence_for_llm

        text = serialize_evidence_for_llm(
            {
                "question": "半导体怎么看",
                "available_tools": ["sector_flow", "sector_news_context"],
                "research_preferences": {
                    "themes": ["半导体"],
                    "detail_mode": "summary",
                    "positions": ["300390"],
                },
            }
        )
        payload = json.loads(text)

        self.assertEqual(payload["available_tools"], ["sector_flow", "sector_news_context"])
        self.assertEqual(payload["research_preferences"]["themes"], ["半导体"])
        self.assertNotIn("positions", text.lower())

    def test_serializer_keeps_normalized_research_pack_for_deep_reasoning(self) -> None:
        from qq_bot.llm_provider import serialize_evidence_for_llm

        text = serialize_evidence_for_llm(
            {
                "question": "融捷股份怎么样",
                "research_pro_pack": {
                    "target": {"code": "002192", "name": "融捷股份"},
                    "quote": {"price": 62.3, "change_pct": -7.0},
                    "capital_flow": {"periods": {"1d": -69_000_000}},
                    "fundamentals": {"latest_period": "2026Q1"},
                    "token": "SHOULD_NOT_LEAK",
                },
                "research_pro_score_v2": {
                    "coverage_pct": 71.4,
                    "dimensions": {
                        "capital": {
                            "valid": True,
                            "negative": ["近 1 日主力资金净流出"],
                        }
                    },
                },
                "research_pro_scenarios": [
                    {
                        "path": "A",
                        "trigger_conditions": ["资金由净流出转为净流入"],
                    }
                ],
            },
            max_chars=12_000,
        )
        payload = json.loads(text)

        self.assertEqual(
            payload["research_pro_pack"]["target"]["code"],
            "002192",
        )
        self.assertIn("capital_flow", payload["research_pro_pack"])
        self.assertIn("research_pro_score_v2", payload)
        self.assertIn("research_pro_scenarios", payload)
        self.assertNotIn("SHOULD_NOT_LEAK", text)

    def test_truncated_serializer_always_returns_valid_json(self) -> None:
        from qq_bot.llm_provider import serialize_evidence_for_llm

        text = serialize_evidence_for_llm(
            {
                "question": "分析半导体",
                "observations": [{"data": "x" * 1000}],
                "risks": ["r" * 1000],
                "missing_evidence": ["m" * 1000],
            },
            max_chars=180,
        )

        self.assertIsInstance(json.loads(text), dict)
        self.assertLessEqual(len(text), 180)

    def test_truncated_serializer_retains_compact_research_pack_before_raw_records(self) -> None:
        from qq_bot.llm_provider import serialize_evidence_for_llm

        text = serialize_evidence_for_llm(
            {
                "question": "全面分析融捷股份",
                "research_pro_pack": {
                    "target": {"code": "002192", "name": "融捷股份"},
                    "quote": {"price": 62.3, "change_pct": -7.0},
                    "capital_flow": {"periods": {"1d": -69_000_000}},
                    "announcements": [
                        {"title": f"公告{index}" + "长内容" * 300}
                        for index in range(20)
                    ],
                },
                "evidence_items": [
                    {
                        "evidence_id": f"E{index}",
                        "tool_name": "stock_announcements",
                        "record": {"body": "原始长记录" * 500},
                    }
                    for index in range(20)
                ],
            },
            max_chars=2400,
        )
        payload = json.loads(text)

        self.assertEqual(payload["research_pro_pack"]["target"]["code"], "002192")
        self.assertEqual(payload["research_pro_pack"]["quote"]["price"], 62.3)
        self.assertIn("capital_flow", payload["research_pro_pack"])
        self.assertLessEqual(len(text), 2400)

    def test_openai_compatible_provider_uses_client_and_never_requires_real_api(self) -> None:
        from qq_bot.llm_provider import OpenAICompatibleLlmProvider

        calls: list[dict] = []

        class FakeClient:
            def summarize(self, *, model: str, evidence_json: str, timeout: float) -> str:
                calls.append({"model": model, "evidence_json": evidence_json, "timeout": timeout})
                return "基于证据的摘要"

        provider = OpenAICompatibleLlmProvider(client=FakeClient(), api_key="fake", model="test-model", timeout_seconds=1)
        result = provider.summarize({"question": "分析300390", "token": "SHOULD_NOT_LEAK"})

        self.assertTrue(result["ok"])
        self.assertEqual(result["text"], "基于证据的摘要")
        self.assertEqual(calls[0]["model"], "test-model")
        self.assertNotIn("token", calls[0]["evidence_json"].lower())

    def test_openai_compatible_provider_without_key_fails_closed(self) -> None:
        from qq_bot.llm_provider import OpenAICompatibleLlmProvider

        provider = OpenAICompatibleLlmProvider(client=None, api_key="", model="test-model")
        result = provider.summarize({"question": "分析300390"})

        self.assertFalse(result["ok"])
        self.assertIn("API key", result["reason"])

    def test_summarizer_uses_provider_and_guardrails_provider_output(self) -> None:
        from qq_bot.llm_summarizer import LlmSummarizer

        class UnsafeProvider:
            def summarize(self, evidence: dict) -> dict:
                return {"ok": True, "text": "建议买入并保证收益。", "reason": ""}

        text = LlmSummarizer(provider=UnsafeProvider(), enabled=True).summarize(
            {
                "question": "分析300390",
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

    def test_provider_factory_can_be_enabled_from_environment_without_code_change(self) -> None:
        import qq_bot.config as config
        import qq_bot.llm_provider as provider_module

        with patch.dict(os.environ, {"QQ_BOT_LLM_PROVIDER": "openai-compatible", "QQ_BOT_LLM_MODEL": "fake-model"}):
            importlib.reload(config)
            importlib.reload(provider_module)
            provider = provider_module.create_llm_provider(api_key="fake", client=object())
            self.assertEqual(provider.model, "fake-model")


if __name__ == "__main__":
    unittest.main()
