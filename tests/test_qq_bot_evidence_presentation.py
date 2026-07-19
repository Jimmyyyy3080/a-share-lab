from __future__ import annotations

import unittest

from qq_bot.agent_guardrails import evaluate_agent_output
from qq_bot.evidence import build_evidence_pack
from qq_bot.llm_summarizer import LlmSummarizer, format_evidence_reply
from qq_bot.tools import ToolResult


class QQBotEvidencePresentationTest(unittest.TestCase):
    def _pack(self):
        return build_evidence_pack(
            question="分析天华新能",
            intent="stock_deep_analysis",
            target="300390",
            entity={"kind": "stock", "canonical_id": "300390", "name": "天华新能", "confidence": 0.98},
            entity_confidence=0.98,
            required_tools=["data_trust", "stock_profile", "stock_deep_factors"],
            tool_results=[
                ToolResult(
                    "data_trust",
                    status="ok",
                    data={"status": "fresh", "latest_trade_date": "2026-06-26"},
                    sources=["data_freshness"],
                    latest_trade_date="2026-06-26",
                ),
                ToolResult(
                    "stock_profile",
                    "300390",
                    "ok",
                    {"name": "天华新能", "final_score": 82, "pct_20d": 6.2, "change_pct": 1.0},
                    ["agent_stock_pool"],
                    "2026-06-26",
                ),
                ToolResult(
                    "stock_deep_factors",
                    "300390",
                    "ok",
                    {"professional_score": 78, "change_pct": -1.0, "risk_flags": "波动较大"},
                    ["professional_signals"],
                    "2026-06-26",
                ),
                ToolResult(
                    "stock_reports",
                    "300390",
                    "ok",
                    {
                        "records": [{"title": "盈利能力跟踪", "publish_date": "2026-06-06"}],
                        "source": "eastmoney_report_metadata",
                        "as_of": "2026-06-06",
                        "cache_hit": True,
                        "status": "ok",
                    },
                    ["eastmoney_report_metadata"],
                    "2026-06-06",
                ),
                ToolResult("stock_announcements", "300390", "failed", reason="source unavailable"),
            ],
        )

    def test_pack_exposes_entity_numbered_evidence_factors_conflicts_and_cache(self) -> None:
        pack = self._pack()

        self.assertEqual(pack["resolved_target"]["canonical_id"], "300390")
        self.assertEqual(pack["entity_confidence"], 0.98)
        self.assertEqual(pack["evidence_items"][0]["evidence_id"], "E1")
        self.assertTrue(all("source" in item and "as_of" in item and "status" in item for item in pack["evidence_items"]))
        self.assertTrue(pack["factor_contributions"]["positive"])
        self.assertTrue(pack["factor_contributions"]["negative"])
        self.assertIn("stock_announcements", pack["factor_contributions"]["missing"])
        self.assertEqual(pack["conflicts"][0]["metric"], "change_pct")
        self.assertEqual(pack["cache_state"]["hit_count"], 1)

    def test_fallback_and_llm_replies_include_deterministic_evidence_footer(self) -> None:
        pack = self._pack()
        fallback = format_evidence_reply(pack)

        class Client:
            def summarize(self, _evidence):
                return "基于现有证据，盈利因子偏正，但波动风险需要复核。"

        llm = LlmSummarizer(client=Client(), enabled=True).summarize(pack)

        for reply in (fallback, llm):
            self.assertIn("解析对象：天华新能(300390)", reply)
            self.assertIn("证据 E1", reply)
            self.assertIn("正向因子", reply)
            self.assertIn("负向因子", reply)
            self.assertIn("证据冲突", reply)
            self.assertIn("研究边界：仅做数据整理和研究观察", reply)

    def test_guardrail_allows_named_domain_only_with_matching_source(self) -> None:
        pack = self._pack()
        allowed = evaluate_agent_output("研报来源：eastmoney_report_metadata", pack)
        blocked = evaluate_agent_output("券商研报显示盈利改善", {**pack, "sources": ["agent_stock_pool"]})

        self.assertTrue(allowed["allowed"])
        self.assertFalse(blocked["allowed"])
        self.assertIn("fabricated_source", blocked["reasons"])

    def test_sector_move_fallback_separates_observation_and_candidate_catalyst(self) -> None:
        evidence = {
            "intent": "sector_move_reason",
            "target": "医药",
            "data_status": "fresh",
            "latest_trade_date": "2026-06-29",
            "sources": ["a-stock-data/eastmoney-sector"],
            "observations": [
                {
                    "tool_name": "sector_realtime_snapshot",
                    "target": "医药",
                    "data": {
                        "change_pct": 2.1,
                        "up_count": 18,
                        "down_count": 7,
                        "breadth_ratio": 0.72,
                        "leaders": ["第一医药", "同仁堂"],
                    },
                }
            ],
            "evidence_items": [],
            "metrics": {"change_pct": 2.1},
            "risks": ["未找到可确认的新闻催化"],
            "missing_evidence": [],
            "confidence": "medium",
        }

        reply = format_evidence_reply(evidence)

        self.assertIn("板块上涨原因观察", reply)
        self.assertIn("观察事实", reply)
        self.assertIn("涨幅 2.1%", reply)
        self.assertIn("可能催化", reply)
        self.assertIn("未找到可确认的新闻催化", reply)
        self.assertIn("不构成投资建议", reply)

    def test_guardrail_requires_news_and_sector_sources_for_named_claims(self) -> None:
        sector_pack = {
            "sources": ["a-stock-data/eastmoney-sector", "eastmoney_fast_news"],
            "data_status": "fresh",
            "latest_trade_date": "2026-06-29",
            "missing_evidence": [],
        }

        allowed = evaluate_agent_output("板块来源：a-stock-data/eastmoney-sector；新闻来源：eastmoney_fast_news", sector_pack)
        blocked = evaluate_agent_output(
            "新闻显示医药获政策支持；板块同步上涨",
            {**sector_pack, "sources": ["agent_stock_pool"]},
        )

        self.assertTrue(allowed["allowed"])
        self.assertFalse(blocked["allowed"])
        self.assertIn("fabricated_source", blocked["reasons"])

    def test_clarification_labels_candidate_kind_and_requests_a_new_mention(self) -> None:
        from qq_bot.response_templates import format_agent_clarification

        reply = format_agent_clarification(
            {
                "clarification_reason": "ambiguous_entity",
                "clarification_candidates": [
                    {"kind": "sector", "name": "半导体", "canonical_id": "半导体"},
                    {"kind": "stock", "name": "斯达半导", "canonical_id": "603290"},
                ],
            }
        )

        self.assertIn("板块：半导体", reply)
        self.assertIn("股票：斯达半导(603290)", reply)
        self.assertIn("再次 @机器人", reply)


if __name__ == "__main__":
    unittest.main()
