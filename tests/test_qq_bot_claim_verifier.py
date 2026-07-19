from __future__ import annotations

import unittest

from qq_bot.claim_verifier import verify_research_result


class ClaimVerifierTest(unittest.TestCase):
    def setUp(self) -> None:
        self.evidence = {
            "evidence_items": [
                {
                    "evidence_id": "E1",
                    "source": "fake",
                    "as_of": "2026-07-01",
                    "record": {"change_pct": 2.5},
                }
            ],
            "metrics": {"change_pct": 2.5},
            "sources": ["fake"],
        }

    def _result(self, **changes):
        value = {
            "summary": "板块上涨2.5%",
            "confirmed_facts": [],
            "interpretations": [],
            "hypotheses": [],
            "scenarios": [],
            "watch_points": [],
            "data_caveats": [],
            "additional_tool_requests": [],
        }
        value.update(changes)
        return value

    def test_verifier_keeps_supported_fact_and_drops_unknown_evidence(self) -> None:
        result = verify_research_result(
            self._result(
                confirmed_facts=[
                    {"text": "板块上涨2.5%", "evidence_ids": ["E1"]},
                    {"text": "主力净流入99亿元", "evidence_ids": ["E9"]},
                ]
            ),
            self.evidence,
        )

        self.assertEqual(len(result["confirmed_facts"]), 1)
        self.assertIn("unknown_evidence_id", result["verification_reasons"])

    def test_unmodelled_exact_probability_is_removed(self) -> None:
        result = verify_research_result(
            self._result(
                summary="继续上涨概率80%",
                interpretations=[{"text": "继续上涨概率80%", "evidence_ids": ["E1"]}],
            ),
            self.evidence,
        )

        self.assertEqual(result["summary"], "")
        self.assertEqual(result["interpretations"], [])
        self.assertIn("unsupported_probability", result["verification_reasons"])

    def test_supported_id_does_not_authorize_fabricated_number(self) -> None:
        result = verify_research_result(
            self._result(
                confirmed_facts=[{"text": "板块上涨99%", "evidence_ids": ["E1"]}]
            ),
            self.evidence,
        )

        self.assertEqual(result["confirmed_facts"], [])
        self.assertIn("unsupported_number", result["verification_reasons"])

    def test_supported_number_allows_normal_display_rounding(self) -> None:
        evidence = {
            "evidence_items": [
                {"evidence_id": "E1", "record": {"return_5d_pct": 40.3355}}
            ],
            "metrics": {},
        }
        result = verify_research_result(
            self._result(
                summary="近5日上涨40.34%",
                confirmed_facts=[{"text": "近5日上涨40.34%", "evidence_ids": ["E1"]}],
            ),
            evidence,
        )

        self.assertEqual(result["summary"], "近5日上涨40.34%")
        self.assertEqual(len(result["confirmed_facts"]), 1)

    def test_hypothesis_requires_explicit_verification_need(self) -> None:
        result = verify_research_result(
            self._result(
                hypotheses=[
                    {"text": "可能存在政策催化"},
                    {"text": "可能存在资金轮动", "verification_needed": "补充板块资金"},
                ]
            ),
            self.evidence,
        )

        self.assertEqual(len(result["hypotheses"]), 1)
        self.assertIn("missing_hypothesis_verification", result["verification_reasons"])

    def test_temporally_incompatible_flow_claim_is_removed(self) -> None:
        evidence = {
            "evidence_items": [
                {"evidence_id": "E1", "tool_name": "realtime_quote", "record": {"price": 10.5}},
                {"evidence_id": "E2", "tool_name": "stock_capital_flow", "record": {"main_net_inflow_yi": 1.2}},
            ],
            "metrics": {},
            "blocked_claim_types": ["simultaneous_flow"],
            "incompatible_evidence": ["E1", "E2"],
        }
        result = verify_research_result(
            self._result(
                interpretations=[
                    {"text": "资金与价格同步走强", "evidence_ids": ["E1", "E2"]}
                ]
            ),
            evidence,
        )

        self.assertEqual(result["interpretations"], [])
        self.assertIn("temporally_incompatible_claim", result["verification_reasons"])


if __name__ == "__main__":
    unittest.main()
