from __future__ import annotations

import json
from unittest import TestCase

from qq_bot.llm_provider import DeepSeekLlmProvider, serialize_evidence_for_llm
from qq_bot.research_reasoner import ResearchReasoner, empty_research_result


class _Response:
    status_code = 200

    def json(self) -> dict:
        return {
            "choices": [{"message": {"content": json.dumps({"summary": "结论", "confirmed_facts": []})}}],
            "usage": {},
        }


class _Client:
    request: dict = {}

    def post(self, _url: str, **kwargs) -> _Response:
        self.request = kwargs
        return _Response()


class _Provider:
    def summarize(self, _evidence: dict) -> dict:
        return {
            "ok": True,
            "text": json.dumps(
                {
                    "summary": "科技内部轮动，算力暂时带队。",
                    "confirmed_facts": [{"text": "浪潮信息人气排名第8。", "evidence_ids": ["E1"]}],
                    "interpretations": [{"text": "关注度与价格同步升温。", "evidence_ids": ["E1"]}],
                    "cross_section": [{"text": "算力强于液冷，浪潮信息带队。", "evidence_ids": ["E1", "E2"]}],
                    "capital_migration": [{"text": "资金从泛AI转向算力核心。", "evidence_ids": ["E2"]}],
                    "hypotheses": [{"text": "可能是题材轮动。", "verification_needed": "观察次日扩散度"}],
                    "scenarios": [
                        {
                            "path": "A",
                            "text": "算力继续扩散。",
                            "confidence": "中",
                            "trigger": "领涨股维持强势",
                            "failure_signal": "前排快速回落",
                            "evidence_ids": ["E1", "E2"],
                        }
                    ],
                    "trigger_conditions": [{"text": "板块扩散继续改善。", "evidence_ids": ["E2"]}],
                    "failure_signals": [{"text": "人气回落且前排掉队。", "evidence_ids": ["E1"]}],
                    "watch_points": ["观察领涨股和板块扩散"],
                    "data_gaps": ["缺少连续多日板块资金"],
                    "data_caveats": ["人气排名只代表关注度"],
                    "additional_tool_requests": [],
                },
                ensure_ascii=False,
            ),
        }


class DeepSeekResearchTemplateTest(TestCase):
    def test_system_prompt_requires_senior_research_schema_and_evidence_boundary(self) -> None:
        client = _Client()
        provider = DeepSeekLlmProvider(client=client, api_key="fake-key", model="deepseek-chat")

        provider.summarize(
            {
                "question": "分析浪潮信息",
                "evidence_items": [{"evidence_id": "E1", "record": {"rank": 8}}],
                "secret": "must-not-leak",
            }
        )

        messages = client.request["json"]["messages"]
        system = messages[0]["content"]
        user = messages[1]["content"]
        for phrase in (
            "资深盘中研究助理",
            "横向对比",
            "资金迁移",
            "路径A/B/C",
            "触发条件",
            "失败信号",
            "数据缺口",
            "每项对象必须使用 text",
            "不得新增证据中不存在的数字",
        ):
            self.assertIn(phrase, system)
        self.assertNotIn("must-not-leak", user)
        self.assertIn('"evidence_id": "E1"', user)

    def test_reasoner_parses_full_research_schema(self) -> None:
        result = ResearchReasoner(_Provider()).reason({"evidence_items": []})

        self.assertEqual(result["cross_section"][0]["text"], "算力强于液冷，浪潮信息带队。")
        self.assertEqual(result["capital_migration"][0]["text"], "资金从泛AI转向算力核心。")
        self.assertEqual(result["scenarios"][0]["path"], "A")
        self.assertEqual(result["trigger_conditions"][0]["text"], "板块扩散继续改善。")
        self.assertEqual(result["failure_signals"][0]["text"], "人气回落且前排掉队。")
        self.assertEqual(result["data_gaps"], ["缺少连续多日板块资金"])

    def test_empty_result_keeps_all_sections_for_deterministic_fallback(self) -> None:
        result = empty_research_result()

        for key in (
            "cross_section",
            "capital_migration",
            "scenarios",
            "trigger_conditions",
            "failure_signals",
            "data_gaps",
        ):
            self.assertIn(key, result)

    def test_evidence_truncation_keeps_representatives_from_each_tool(self) -> None:
        items = []
        for tool_name in ("stock_announcements", "stock_capital_flow", "concept_hit", "market_heat"):
            for index in range(12):
                items.append(
                    {
                        "evidence_id": f"{tool_name}-{index}",
                        "tool_name": tool_name,
                        "record": {
                            "title": f"{tool_name}-{index}-" + "证据" * 600,
                            "nested": {"body": "长内容" * 600},
                        },
                    }
                )

        serialized = serialize_evidence_for_llm(
            {"question": "分析", "evidence_items": items},
            max_chars=2400,
        )
        kept = json.loads(serialized).get("evidence_items") or []
        kept_tools = {item.get("tool_name") for item in kept}

        self.assertEqual(
            kept_tools,
            {"stock_announcements", "stock_capital_flow", "concept_hit", "market_heat"},
        )

    def test_composite_tool_keeps_each_attention_record_type(self) -> None:
        record_types = ("market_heat", "investor_interaction", "concept_hit", "limit_up_sentiment")
        items = [
            {
                "evidence_id": f"E{index}",
                "tool_name": "stock_industry",
                "record": {"record_type": record_type, "body": "证据" * 800},
            }
            for index, record_type in enumerate(record_types, start=1)
        ]

        serialized = serialize_evidence_for_llm(
            {"question": "分析", "evidence_items": items},
            max_chars=2400,
        )
        kept_types = {
            (item.get("record") or {}).get("record_type")
            for item in json.loads(serialized).get("evidence_items") or []
        }

        self.assertEqual(kept_types, set(record_types))
