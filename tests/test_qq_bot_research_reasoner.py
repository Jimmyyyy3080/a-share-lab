from __future__ import annotations

import unittest

from qq_bot.research_reasoner import ResearchReasoner


class _Provider:
    def __init__(self, text: str):
        self.text = text

    def summarize(self, evidence):
        return {"ok": True, "text": self.text, "reason": ""}


class ResearchReasonerTest(unittest.TestCase):
    def test_reasoner_accepts_structured_evidence_bound_result(self) -> None:
        text = (
            '{"summary":"资金与价格同步走强",'
            '"confirmed_facts":[{"text":"板块上涨2.5%","evidence_ids":["E1"]}],'
            '"interpretations":[],"hypotheses":[],"scenarios":[],'
            '"watch_points":["观察扩散度"],"data_caveats":[],'
            '"additional_tool_requests":[]}'
        )

        result = ResearchReasoner(_Provider(text)).reason(
            {"evidence_items": [{"evidence_id": "E1"}]}
        )

        self.assertEqual(result["summary"], "资金与价格同步走强")
        self.assertFalse(result["fallback_used"])
        self.assertEqual(result["confirmed_facts"][0]["evidence_ids"], ["E1"])

    def test_invalid_json_returns_deterministic_empty_result(self) -> None:
        result = ResearchReasoner(_Provider("not-json")).reason({"evidence_items": []})

        self.assertTrue(result["fallback_used"])
        self.assertEqual(result["additional_tool_requests"], [])
        self.assertIn("结构校验", result["data_caveats"][0])

    def test_reasoner_accepts_json_inside_code_fence(self) -> None:
        text = "```json\n{\"summary\":\"完成\",\"confirmed_facts\":[],\"interpretations\":[],\"hypotheses\":[],\"scenarios\":[],\"watch_points\":[],\"data_caveats\":[],\"additional_tool_requests\":[]}\n```"

        result = ResearchReasoner(_Provider(text)).reason({"evidence_items": []})

        self.assertEqual(result["summary"], "完成")
        self.assertFalse(result["fallback_used"])

    def test_reasoner_extracts_text_from_structured_summary_without_leaking_object(self) -> None:
        text = (
            '{"summary":{"text":"资金与价格同步","evidence_ids":["E1"]},'
            '"confirmed_facts":[],"interpretations":[],"hypotheses":[],"scenarios":[],'
            '"watch_points":[],"data_caveats":[],"additional_tool_requests":[]}'
        )

        result = ResearchReasoner(_Provider(text)).reason(
            {"evidence_items": [{"evidence_id": "E1"}]}
        )

        self.assertEqual(result["summary"], "资金与价格同步")
        self.assertNotIn("evidence_ids", result["summary"])

    def test_reasoner_normalizes_common_deepseek_claim_aliases(self) -> None:
        text = (
            '{"summary":"完成",'
            '"confirmed_facts":[{"fact":"现价63.79元","evidence_id":"E2"}],'
            '"interpretations":[{"interpretation":"短时承压","evidence_id":"E2"}],'
            '"hypotheses":[{"hypothesis":"可能存在行业扰动","to_be_verified":true,'
            '"verification_method":"核对行业新闻"}],'
            '"scenarios":[],"watch_points":[],"data_caveats":[],'
            '"additional_tool_requests":[]}'
        )

        result = ResearchReasoner(_Provider(text)).reason(
            {"evidence_items": [{"evidence_id": "E2"}]}
        )

        self.assertEqual(result["confirmed_facts"][0]["text"], "现价63.79元")
        self.assertEqual(result["confirmed_facts"][0]["evidence_ids"], ["E2"])
        self.assertEqual(result["interpretations"][0]["text"], "短时承压")
        self.assertEqual(result["hypotheses"][0]["text"], "可能存在行业扰动")
        self.assertEqual(result["hypotheses"][0]["verification_needed"], "核对行业新闻")


if __name__ == "__main__":
    unittest.main()
