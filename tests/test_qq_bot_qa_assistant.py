from __future__ import annotations

import unittest
from unittest.mock import patch


class QQBotQAAssistantTest(unittest.TestCase):
    def _trust(self, status: str = "fresh") -> dict:
        return {
            "status": status,
            "report_date": "2026-06-25",
            "latest_trade_date": "2026-06-25" if status != "stale" else "2026-01-23",
            "reason": "测试数据状态",
            "sources": ["data_freshness", "full_market_recent_price_cache", "professional_signals"],
            "official_push_allowed": status in {"fresh", "degraded"},
        }

    def test_parse_intent_supports_phase2_natural_language_questions(self) -> None:
        from qq_bot.message_handler import parse_intent

        cases = {
            "今天市场怎么样": ("market", ""),
            "观察池": ("daily_picks", ""),
            "今天锂电怎么看": ("sector_topic", "锂电"),
            "锂电池概念怎么看": ("sector_topic", "锂电池"),
            "随便聊聊": ("help", ""),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                intent = parse_intent(text)
                self.assertEqual((intent["type"], intent["target"]), expected)

    def test_sector_topic_answer_uses_local_artifacts_and_shows_sources(self) -> None:
        from qq_bot.message_handler import build_reply, parse_intent

        with patch("qq_bot.message_handler.query_data_trust_status", return_value=self._trust("fresh")):
            reply = build_reply(parse_intent("今天锂电怎么看"))

        self.assertIn("锂电", reply)
        self.assertIn("数据状态：", reply)
        self.assertIn("行情有效日：", reply)
        self.assertIn("主要来源：", reply)
        self.assertIn("eastmoney_concept_board_summary", reply)
        self.assertIn("professional_signals", reply)
        self.assertIn("风险提示", reply)
        self.assertNotIn("买入", reply)
        self.assertNotIn("卖出", reply)
        self.assertNotIn("推荐", reply)

    def test_qa_answers_do_not_depend_on_realtime_external_calls(self) -> None:
        from qq_bot.message_handler import build_reply, parse_intent

        with patch("qq_bot.message_handler.query_data_trust_status", return_value=self._trust("fresh")), patch(
            "qq_bot.realtime_service.query_stock_realtime",
            side_effect=AssertionError("stock realtime should not be called"),
        ), patch(
            "qq_bot.realtime_service.query_sector_realtime",
            side_effect=AssertionError("sector realtime should not be called"),
        ), patch(
            "qq_bot.realtime_service.query_rocket_candidates_realtime",
            side_effect=AssertionError("rocket realtime should not be called"),
        ):
            stock_reply = build_reply(parse_intent("300390"))
            sector_reply = build_reply(parse_intent("板块"))
            picks_reply = build_reply(parse_intent("观察池"))

        self.assertIn("天华新能", stock_reply)
        self.assertIn("板块", sector_reply)
        self.assertIn("本地观察池", picks_reply)

    def test_market_sensitive_answers_are_blocked_when_data_is_stale(self) -> None:
        from qq_bot.message_handler import build_reply, parse_intent

        with patch("qq_bot.message_handler.query_data_trust_status", return_value=self._trust("stale")):
            reply = build_reply(parse_intent("选股"))

        self.assertIn("数据过期警告：本报告基于旧行情数据，不适合用于今日复盘", reply)
        self.assertIn("人工复核", reply)
        self.assertNotIn("值得留意", reply)
        self.assertNotIn("天华新能", reply)

    def test_failed_data_blocks_stock_and_sector_analysis(self) -> None:
        from qq_bot.message_handler import build_reply, parse_intent

        with patch("qq_bot.message_handler.query_data_trust_status", return_value=self._trust("failed")):
            stock_reply = build_reply(parse_intent("分析300390"))
            sector_reply = build_reply(parse_intent("今天锂电怎么看"))

        for reply in [stock_reply, sector_reply]:
            with self.subTest(reply=reply[:20]):
                self.assertIn("数据状态：failed", reply)
                self.assertIn("暂停正常分析", reply)
                self.assertNotIn("综合评分", reply)
                self.assertNotIn("重点观察", reply)

    def test_help_mentions_phase2_supported_questions_and_research_boundary(self) -> None:
        from qq_bot.message_handler import build_reply, parse_intent

        reply = build_reply(parse_intent("帮助"))

        self.assertIn("今天锂电怎么看", reply)
        self.assertIn("观察池", reply)
        self.assertIn("研究参考", reply)
        self.assertIn("不构成投资建议", reply)


if __name__ == "__main__":
    unittest.main()
