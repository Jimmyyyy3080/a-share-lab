from __future__ import annotations

import unittest

from qq_bot.tools import ToolResult


class EvidenceTimeTest(unittest.TestCase):
    def test_historical_daily_and_realtime_are_valid_two_layer_evidence(self) -> None:
        from qq_bot.evidence_time import assess_temporal_compatibility

        assessment = assess_temporal_compatibility(
            [
                {"evidence_id": "E1", "domain": "daily_basis", "as_of": "2026-07-09", "evidence_kind": "historical"},
                {"evidence_id": "E2", "domain": "realtime_quote", "as_of": "2026-07-10 10:39:20", "evidence_kind": "realtime"},
            ]
        )

        self.assertEqual(assessment.mode, "historical_plus_intraday")
        self.assertEqual(assessment.blocked_claim_types, ())
        self.assertEqual(assessment.incompatible_evidence_ids, ())

    def test_realtime_domains_outside_tolerance_block_same_time_claims(self) -> None:
        from qq_bot.evidence_time import assess_temporal_compatibility

        assessment = assess_temporal_compatibility(
            [
                {"evidence_id": "E1", "domain": "realtime_quote", "as_of": "2026-07-10 14:30:00", "evidence_kind": "realtime"},
                {"evidence_id": "E2", "domain": "stock_capital_flow", "as_of": "2026-07-10 10:00:00", "evidence_kind": "realtime"},
            ],
            realtime_tolerance_seconds=900,
        )

        self.assertIn("simultaneous_flow", assessment.blocked_claim_types)
        self.assertEqual(set(assessment.incompatible_evidence_ids), {"E1", "E2"})

    def test_evidence_pack_preserves_precise_effective_times(self) -> None:
        from qq_bot.evidence import build_evidence_pack

        pack = build_evidence_pack(
            question="分析测试股票",
            intent="stock_deep_analysis",
            target="000001",
            required_tools=[],
            tool_results=[
                ToolResult(
                    "realtime_quote",
                    "000001",
                    "ok",
                    data={
                        "status": "ok",
                        "quotes": {
                            "000001": {
                                "price": 10.5,
                                "latest_quote_time": "2026-07-10 14:30:00",
                                "source": "fixture/realtime",
                            }
                        },
                    },
                    sources=["fixture/realtime"],
                    latest_trade_date="2026-07-10",
                ),
                ToolResult(
                    "stock_capital_flow",
                    "000001",
                    "ok",
                    data={
                        "as_of": "2026-07-10 10:00:00",
                        "records": [{"main_net_inflow_yi": 1.2}],
                    },
                    sources=["fixture/flow"],
                    latest_trade_date="2026-07-10 10:00:00",
                ),
            ],
        )

        items = {item["tool_name"]: item for item in pack["evidence_items"]}
        self.assertEqual(items["realtime_quote"]["as_of"], "2026-07-10 14:30:00")
        self.assertIn("simultaneous_flow", pack["blocked_claim_types"])


if __name__ == "__main__":
    unittest.main()
