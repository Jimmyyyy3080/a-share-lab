from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class QQBotProductExperienceTest(unittest.TestCase):
    def test_permission_status_command_reports_tier_for_all_levels(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        store = EntitlementStore(groups={1001: "free_trial", 1002: "basic", 1003: "advanced", 1004: "internal"})
        for group_id, tier in [(1001, "free_trial"), (1002, "basic"), (1003, "advanced"), (1004, "internal")]:
            with self.subTest(tier=tier):
                result = handle_message(
                    {"message_type": "group", "group_id": group_id, "user_id": 1, "raw_message": "我的权限"},
                    send=False,
                    entitlement_store=store,
                )
                self.assertTrue(result["allowed"])
                self.assertEqual(result["feature_name"], "permission_status")
                self.assertIn(tier, result["reply"])
                self.assertIn("可用功能", result["reply"])

    def test_data_status_command_is_open_and_uses_trust_status(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        store = EntitlementStore(groups={1001: "free_trial"})
        with patch(
            "qq_bot.message_handler.query_data_trust_status",
            return_value={
                "status": "fresh",
                "latest_trade_date": "2026-06-25",
                "reason": "测试数据新鲜",
                "sources": ["data_freshness"],
                "official_push_allowed": True,
            },
        ):
            result = handle_message(
                {"message_type": "group", "group_id": 1001, "user_id": 1, "raw_message": "数据状态"},
                send=False,
                entitlement_store=store,
            )

        self.assertTrue(result["allowed"])
        self.assertEqual(result["feature_name"], "data_status")
        self.assertIn("fresh", result["reply"])
        self.assertIn("2026-06-25", result["reply"])

    def test_daily_report_status_command_has_limited_trial_and_full_basic_output(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        store = EntitlementStore(groups={1001: "free_trial", 1002: "basic"})
        payload = {
            "available": True,
            "filename": "a_share_daily_report_2026-06-25.md",
            "modified_time": "2026-06-25 20:00:00",
            "trust_status": {"status": "fresh", "latest_trade_date": "2026-06-25"},
            "push_types": ["早盘", "午间", "收盘", "完整日报"],
        }
        with patch("qq_bot.message_handler.query_daily_report_status", return_value=payload):
            trial = handle_message(
                {"message_type": "group", "group_id": 1001, "user_id": 1, "raw_message": "今日报告状态"},
                send=False,
                entitlement_store=store,
            )
            basic = handle_message(
                {"message_type": "group", "group_id": 1002, "user_id": 1, "raw_message": "今日报告状态"},
                send=False,
                entitlement_store=store,
            )

        self.assertTrue(trial["allowed"])
        self.assertIn("有限状态", trial["reply"])
        self.assertIn("完整日报", basic["reply"])
        self.assertIn("a_share_daily_report_2026-06-25.md", basic["reply"])

    def test_report_preference_command_updates_local_non_sensitive_preference(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message
        from qq_bot.preferences import get_report_mode

        store = EntitlementStore(groups={1002: "basic"})
        with tempfile.TemporaryDirectory() as tmp_dir:
            pref_path = Path(tmp_dir) / "preferences.json"
            with patch("qq_bot.preferences.QQ_BOT_PREFERENCES_PATH", pref_path):
                summary = handle_message(
                    {"message_type": "group", "group_id": 1002, "user_id": 1, "raw_message": "报告摘要版"},
                    send=False,
                    entitlement_store=store,
                )
                self.assertTrue(summary["allowed"])
                self.assertEqual(get_report_mode("group", 1002), "summary")
                full = handle_message(
                    {"message_type": "group", "group_id": 1002, "user_id": 1, "raw_message": "报告完整版"},
                    send=False,
                    entitlement_store=store,
                )
                self.assertEqual(get_report_mode("group", 1002), "full")

        self.assertIn("摘要版", summary["reply"])
        self.assertIn("完整版", full["reply"])

    def test_watch_pool_explanation_is_advanced_only_and_compliance_safe(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        store = EntitlementStore(groups={1002: "basic", 1003: "advanced"})
        payload = {
            "code": "300390",
            "name": "天华新能",
            "score": 88,
            "level": "A",
            "entry_reason": "趋势和量化评分较强",
            "factor_contributions": [
                {"name": "professional", "value": "strong"},
                {"name": "akquant", "value": "A"},
            ],
            "sources": ["agent_stock_pool", "professional_signals"],
            "missing_evidence": [],
            "risks": ["仅基于本地观察池"],
        }
        with patch("qq_bot.message_handler.query_watch_pool_explanation", return_value=payload):
            denied = handle_message(
                {"message_type": "group", "group_id": 1002, "user_id": 1, "raw_message": "解释300390"},
                send=False,
                entitlement_store=store,
            )
            allowed = handle_message(
                {"message_type": "group", "group_id": 1003, "user_id": 1, "raw_message": "解释300390"},
                send=False,
                entitlement_store=store,
            )

        self.assertFalse(denied["allowed"])
        self.assertIn("订阅权限不足", denied["reply"])
        self.assertTrue(allowed["allowed"])
        self.assertEqual(allowed["feature_name"], "watch_pool_explain")
        self.assertIn("为什么进观察池", allowed["reply"])
        self.assertIn("professional_signals", allowed["reply"])
        self.assertNotIn("买入", allowed["reply"])
        self.assertNotIn("卖出", allowed["reply"])


if __name__ == "__main__":
    unittest.main()
