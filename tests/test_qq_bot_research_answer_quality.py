from __future__ import annotations

from unittest import TestCase

from qq_bot.claim_verifier import verify_research_result
from qq_bot.qq_message_renderer import render_stock_analysis


class ResearchAnswerQualityTest(TestCase):
    def test_stock_answer_renders_comparison_paths_triggers_failures_and_gaps(self) -> None:
        result = {
            "summary": "算力方向仍由浪潮信息带队，但板块内部开始分化。",
            "confirmed_facts": [{"text": "浪潮信息人气排名第8。", "evidence_ids": ["E1"]}],
            "interpretations": [{"text": "关注度和价格同步升温。", "evidence_ids": ["E1"]}],
            "cross_section": [{"text": "浪潮信息带队，液冷方向偏跟随。", "evidence_ids": ["E1"]}],
            "capital_migration": [{"text": "资金从泛AI向算力核心集中。", "evidence_ids": ["E1"]}],
            "scenarios": [
                {
                    "path": "A",
                    "text": "算力继续扩散，前排维持强势。",
                    "confidence": "中",
                    "trigger": "板块上涨家数继续增加",
                    "failure_signal": "前排快速回落",
                    "evidence_ids": ["E1"],
                },
                {
                    "path": "B",
                    "text": "板块高位分化，资金转向低位补涨。",
                    "confidence": "中",
                    "trigger": "补涨股扩散",
                    "failure_signal": "补涨无量",
                    "evidence_ids": ["E1"],
                },
            ],
            "trigger_conditions": [{"text": "前排和扩散度同步维持。", "evidence_ids": ["E1"]}],
            "failure_signals": [{"text": "人气排名回落且前排掉队。", "evidence_ids": ["E1"]}],
            "watch_points": ["观察领涨股、扩散度与资金持续性"],
            "data_gaps": ["缺少完整的多日板块资金时间线"],
        }
        evidence = {
            "target": "000977",
            "resolved_target": {"name": "浪潮信息"},
            "daily_basis": {"status": "ok", "as_of": "2026-07-09", "close": 86, "trend": "偏强"},
            "intraday_overlay": {"status": "ok", "as_of": "2026-07-10 14:30:00", "price": 89.52, "change_pct": 4.11},
            "observations": [],
            "missing_evidence": [],
        }

        message = render_stock_analysis(result, evidence)

        for section in (
            "【确认事实】",
            "【横向对比】",
            "【资金迁移】",
            "【路径推演】",
            "【触发条件】",
            "【失败信号】",
            "【数据缺口】",
        ):
            self.assertIn(section, message)
        self.assertIn("路径A（置信度：中）", message)
        self.assertIn("触发：板块上涨家数继续增加", message)
        self.assertIn("失效：前排快速回落", message)
        for forbidden in ("cache", "fresh", "market_sync_status", "quality_flags", "**"):
            self.assertNotIn(forbidden, message)

    def test_verifier_blocks_unsupported_policy_and_overseas_catalysts(self) -> None:
        evidence = {
            "evidence_items": [
                {"evidence_id": "E1", "record": {"change_pct": 2.5, "reason": "资金轮动"}}
            ],
            "metrics": {"change_pct": 2.5},
        }
        result = verify_research_result(
            {
                "summary": "板块上涨2.5%",
                "confirmed_facts": [],
                "interpretations": [
                    {"text": "上涨来自政策催化。", "evidence_ids": ["E1"]},
                    {"text": "海外映射推动板块走强。", "evidence_ids": ["E1"]},
                ],
                "cross_section": [],
                "capital_migration": [],
                "hypotheses": [],
                "scenarios": [],
                "trigger_conditions": [],
                "failure_signals": [],
                "watch_points": [],
                "data_gaps": [],
                "data_caveats": [],
                "additional_tool_requests": [],
            },
            evidence,
        )

        self.assertEqual(result["interpretations"], [])
        self.assertIn("unsupported_policy_catalyst", result["verification_reasons"])
        self.assertIn("unsupported_overseas_catalyst", result["verification_reasons"])

    def test_verifier_drops_data_gaps_that_contradict_available_evidence(self) -> None:
        evidence = {
            "evidence_items": [
                {"evidence_id": "E1", "tool_name": "realtime_quote", "record": {"price": 10.0}},
                {"evidence_id": "E2", "tool_name": "stock_capital_flow", "record": {"main_net_yuan": 5.0}},
            ],
            "metrics": {"price": 10.0},
            "intraday_overlay": {"status": "ok", "price": 10.0},
        }
        result = verify_research_result(
            {
                "summary": "",
                "confirmed_facts": [],
                "interpretations": [],
                "cross_section": [],
                "capital_migration": [],
                "hypotheses": [],
                "scenarios": [],
                "trigger_conditions": [],
                "failure_signals": [],
                "watch_points": [],
                "data_gaps": ["缺少盘中实时数据", "缺少资金流向数据", "缺少同行比较"],
                "data_caveats": [],
                "additional_tool_requests": [],
            },
            evidence,
        )

        self.assertEqual(result["data_gaps"], ["缺少同行比较"])
        self.assertIn("contradictory_data_gap", result["verification_reasons"])

    def test_verifier_keeps_scenario_but_removes_unsupported_threshold(self) -> None:
        evidence = {
            "evidence_items": [{"evidence_id": "E1", "record": {"change_pct": 2.5}}],
            "metrics": {"change_pct": 2.5},
        }
        result = verify_research_result(
            {
                "summary": "",
                "confirmed_facts": [],
                "interpretations": [],
                "cross_section": [],
                "capital_migration": [],
                "hypotheses": [],
                "scenarios": [
                    {
                        "path": "A",
                        "text": "板块继续扩散。",
                        "trigger": "涨幅达到5%",
                        "failure_signal": "前排回落",
                        "evidence_ids": ["E1"],
                    }
                ],
                "trigger_conditions": [],
                "failure_signals": [],
                "watch_points": [],
                "data_gaps": [],
                "data_caveats": [],
                "additional_tool_requests": [],
            },
            evidence,
        )

        self.assertEqual(len(result["scenarios"]), 1)
        self.assertEqual(result["scenarios"][0]["trigger"], "")
        self.assertEqual(result["scenarios"][0]["failure_signal"], "前排回落")

    def test_renderer_builds_qualitative_paths_when_model_paths_are_filtered(self) -> None:
        message = render_stock_analysis(
            {
                "summary": "算力方向仍强，但内部开始分化。",
                "confirmed_facts": [],
                "interpretations": [{"text": "短线分歧增加。"}],
                "cross_section": [{"text": "核心股带队，跟随股分化。"}],
                "capital_migration": [],
                "scenarios": [],
                "trigger_conditions": [],
                "failure_signals": [{"text": "核心股回落且扩散度收缩。"}],
                "watch_points": ["观察核心与跟随方向"],
                "data_gaps": ["缺少连续资金流向"],
            },
            {
                "target": "000977",
                "resolved_target": {"name": "浪潮信息"},
                "daily_basis": {"status": "ok", "as_of": "2026-07-10", "close": 89.52, "trend": "偏强"},
                "intraday_overlay": {},
                "observations": [],
                "missing_evidence": [],
            },
        )

        self.assertIn("路径A（延续）", message)
        self.assertIn("路径B（分化）", message)
        self.assertIn("路径C（失效）", message)
        self.assertIn("本次未取到可横向比较的板块资金记录", message)
        self.assertNotIn("证据不足", message)
