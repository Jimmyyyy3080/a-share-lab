from __future__ import annotations

import unittest
from unittest.mock import patch

from qq_bot.config import DISCLAIMER


class QQBotResponseTemplatesTest(unittest.TestCase):
    def test_templates_finalize_output_and_use_neutral_language(self) -> None:
        from qq_bot.data_service import query_market_index, query_sector_ranking, query_stock
        from qq_bot.response_templates import (
            format_help_reply,
            format_market_index,
            format_sector_ranking,
            format_stock_quote,
        )

        stock_reply = format_stock_quote(query_stock("300390") or {})
        market_reply = format_market_index(query_market_index())
        sector_reply = format_sector_ranking(query_sector_ranking(3))
        help_reply = format_help_reply()

        for reply in [stock_reply, market_reply, sector_reply, help_reply]:
            with self.subTest(reply=reply[:20]):
                self.assertIn(DISCLAIMER, reply)
                self.assertNotIn("买入", reply)
                self.assertNotIn("卖出", reply)
                self.assertNotIn("推荐", reply)

        self.assertIn("天华新能", stock_reply)
        self.assertIn("市场状态", market_reply)
        self.assertIn("板块", sector_reply)
        self.assertIn("帮助", help_reply)

    def test_empty_template_inputs_return_helpful_messages(self) -> None:
        from qq_bot.response_templates import (
            format_daily_review,
            format_rocket_alert,
            format_sector_ranking,
            format_stock_quote,
        )

        self.assertIn("未找到", format_stock_quote({}))
        self.assertIn("暂无", format_sector_ranking([]))
        self.assertIn("火箭", format_rocket_alert({}))
        self.assertIn("复盘", format_daily_review({}))


class QQBotMessageHandlerTest(unittest.TestCase):
    def test_parse_intent_rules(self) -> None:
        from qq_bot.message_handler import parse_intent

        cases = {
            "600519": ("stock", "600519"),
            "天华新能": ("stock", "天华新能"),
            "大盘": ("market", ""),
            "板块": ("sector", ""),
            "涨停": ("limit", ""),
            "分析300390": ("deep_analysis", "300390"),
            "观察": ("daily_picks", ""),
            "help": ("help", ""),
            "随便聊聊": ("help", ""),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                intent = parse_intent(text)
                self.assertEqual((intent["type"], intent["target"]), expected)

        self.assertEqual(parse_intent("半导体")["type"], "sector_topic")

    def test_handle_message_returns_and_optionally_sends_debug_reply(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        event = {
            "post_type": "message",
            "message_type": "group",
            "group_id": 123456,
            "user_id": 999,
            "raw_message": "300390",
        }
        with patch(
            "qq_bot.message_handler.query_data_trust_status",
            return_value={"status": "fresh", "latest_trade_date": "2026-06-25", "official_push_allowed": True},
        ):
            result = handle_message(event, send=False, entitlement_store=EntitlementStore(groups={123456: "advanced"}))

        self.assertEqual(result["intent"]["type"], "stock")
        self.assertFalse(result["sent"])
        self.assertIn("天华新能", result["reply"])
        self.assertIn(DISCLAIMER, result["reply"])

    def test_permission_phase1_is_open_and_send_message_debug_safe(self) -> None:
        from qq_bot.message_handler import check_permission, send_message

        self.assertEqual(check_permission(1, "deep_analysis"), (True, ""))
        self.assertTrue(send_message("group", 123456, "测试", debug=True))
        self.assertFalse(send_message("invalid", 123456, "测试", debug=True))


if __name__ == "__main__":
    unittest.main()
