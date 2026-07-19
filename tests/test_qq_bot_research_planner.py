from __future__ import annotations

import unittest

from qq_bot.agent_planner import validate_additional_tool_requests


class ResearchPlannerTest(unittest.TestCase):
    def test_additional_requests_are_allowlisted_deduplicated_and_budgeted(self) -> None:
        accepted, rejected = validate_additional_tool_requests(
            [
                {"tool": "sector_flow", "target": "半导体", "reason": "补充资金"},
                {"tool": "sector_flow", "target": "半导体", "reason": "重复"},
                {
                    "tool": "arbitrary_http",
                    "target": "https://example.invalid",
                    "reason": "越权",
                },
            ],
            used_calls=7,
            max_calls=8,
        )

        self.assertEqual(
            accepted,
            [{"tool": "sector_flow", "target": "半导体", "reason": "补充资金"}],
        )
        self.assertEqual({item["reason"] for item in rejected}, {"duplicate", "unknown_tool"})

    def test_budget_cannot_exceed_two_rounds_or_eight_calls(self) -> None:
        from qq_bot.config import QQ_BOT_RESEARCH_MAX_ROUNDS, QQ_BOT_RESEARCH_MAX_TOOL_CALLS

        self.assertEqual(QQ_BOT_RESEARCH_MAX_ROUNDS, 2)
        self.assertEqual(QQ_BOT_RESEARCH_MAX_TOOL_CALLS, 8)


if __name__ == "__main__":
    unittest.main()
