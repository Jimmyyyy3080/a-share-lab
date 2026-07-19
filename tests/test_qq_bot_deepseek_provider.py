from __future__ import annotations

import importlib
import json
import os
import time
import unittest
from unittest.mock import patch


class QQBotDeepSeekProviderTest(unittest.TestCase):
    def test_factory_creates_deepseek_provider_from_environment(self) -> None:
        import qq_bot.config as config
        import qq_bot.llm_provider as provider_module

        with patch.dict(
            os.environ,
            {
                "QQ_BOT_LLM_PROVIDER": "deepseek",
                "QQ_BOT_LLM_MODEL": "deepseek-chat",
                "DEEPSEEK_API_KEY": "fake-key",
            },
        ):
            importlib.reload(config)
            importlib.reload(provider_module)
            provider = provider_module.create_llm_provider()

        self.assertEqual(provider.__class__.__name__, "DeepSeekLlmProvider")
        self.assertEqual(provider.model, "deepseek-chat")
        importlib.reload(config)
        importlib.reload(provider_module)

    def test_deepseek_provider_sends_only_serialized_evidence_to_chat_completion(self) -> None:
        from qq_bot.llm_provider import DeepSeekLlmProvider

        calls: list[dict] = []

        class FakeResponse:
            status_code = 200
            text = '{"ok":true}'

            def json(self) -> dict:
                return {"choices": [{"message": {"content": "基于证据的研究摘要"}}]}

        class FakeHttpClient:
            def post(self, url: str, *, headers: dict, json: dict, timeout: float) -> FakeResponse:
                calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
                return FakeResponse()

        provider = DeepSeekLlmProvider(
            client=FakeHttpClient(),
            api_key="fake-key",
            model="deepseek-chat",
            base_url="https://api.deepseek.com",
            timeout_seconds=3,
        )
        result = provider.summarize(
            {
                "question": "分析300390",
                "intent": "stock_deep_analysis",
                "target": "300390",
                "sources": ["agent_stock_pool"],
                "observations": [{"data": {"name": "天华新能", "secret": "SHOULD_NOT_LEAK"}}],
                "raw_message": "不要发送",
            }
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["text"], "基于证据的研究摘要")
        self.assertEqual(calls[0]["url"], "https://api.deepseek.com/chat/completions")
        self.assertEqual(calls[0]["headers"]["Authorization"], "Bearer fake-key")
        payload_text = json.dumps(calls[0]["json"], ensure_ascii=False)
        system_prompt = calls[0]["json"]["messages"][0]["content"]
        self.assertIn("分析300390", payload_text)
        self.assertNotIn("SHOULD_NOT_LEAK", payload_text)
        self.assertNotIn("raw_message", payload_text)
        self.assertNotIn("secret", payload_text.lower())
        self.assertIn("逐项回答 requested_intents", system_prompt)
        self.assertIn("证据→机制→影响→验证方法", system_prompt)
        self.assertIn("不得用笼统的“证据不足”", system_prompt)

    def test_deepseek_provider_without_key_fails_closed(self) -> None:
        from qq_bot.llm_provider import DeepSeekLlmProvider

        result = DeepSeekLlmProvider(api_key="", client=object()).summarize({"question": "分析300390"})

        self.assertFalse(result["ok"])
        self.assertIn("API key", result["reason"])

    def test_live_deepseek_request_has_a_total_wall_clock_deadline(self) -> None:
        from qq_bot.llm_provider import DeepSeekLlmProvider

        class SlowClient:
            def __init__(self, **_kwargs) -> None:
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def post(self, *_args, **_kwargs):
                time.sleep(0.2)
                raise AssertionError("the total deadline should stop waiting for this request")

        with (
            patch("httpx.Client", SlowClient),
            patch("httpx.AsyncClient", side_effect=AssertionError("live calls must not depend on async cleanup")),
        ):
            started = time.monotonic()
            result = DeepSeekLlmProvider(
                api_key="fake-key",
                client=None,
                timeout_seconds=0.01,
            ).summarize({"question": "分析300390"})
        elapsed = time.monotonic() - started

        self.assertFalse(result["ok"])
        self.assertIn("DeepSeek total deadline exceeded", result["reason"])
        self.assertLess(elapsed, 0.1)


if __name__ == "__main__":
    unittest.main()
