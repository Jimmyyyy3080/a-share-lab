from __future__ import annotations

import os
import unittest
from unittest.mock import patch


class QQBotProductExperienceV2Test(unittest.TestCase):
    def test_runtime_status_is_sanitized_and_open_to_all_tiers(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message
        from qq_bot.runtime_info import runtime_status

        with patch.dict(
            os.environ,
            {
                "QQ_BOT_BUILD_VERSION": "2da90748",
                "QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT": "on",
                "QQ_BOT_LLM_ENABLED": "true",
                "QQ_BOT_LLM_PROVIDER": "deepseek",
                "QQ_BOT_REALTIME_SOURCE": "a-stock-data",
                "QQ_BOT_INTRADAY_V2_ENABLED": "true",
                "DEEPSEEK_API_KEY": "fake-secret-must-not-leak",
            },
            clear=False,
        ):
            info = runtime_status()
            result = handle_message(
                {"message_type": "group", "group_id": 1001, "user_id": 1, "raw_message": "版本状态"},
                send=False,
                entitlement_store=EntitlementStore(groups={1001: "free_trial"}),
            )

        self.assertEqual(info["build_version"], "2da90748")
        self.assertEqual(info["llm_provider"], "deepseek")
        self.assertTrue(result["allowed"])
        self.assertEqual(result["feature_name"], "runtime_status")
        self.assertIn("2da90748", result["reply"])
        self.assertIn("a-stock-data", result["reply"])
        self.assertNotIn("fake-secret-must-not-leak", str(info) + result["reply"])
        self.assertFalse(any("key" in key.lower() or "secret" in key.lower() for key in info))

    def test_runtime_log_line_contains_build_and_flags_without_credentials(self) -> None:
        from qq_bot.runtime_info import runtime_log_line

        with patch.dict(
            os.environ,
            {"QQ_BOT_BUILD_VERSION": "build-test", "QQ_BOT_APP_SECRET": "fake-app-secret"},
            clear=False,
        ):
            line = runtime_log_line()

        self.assertIn("build=build-test", line)
        self.assertNotIn("fake-app-secret", line)
    def test_new_operational_commands_are_entitled_and_formatted(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        store = EntitlementStore(groups={1001: "basic", 1002: "advanced", 1003: "internal"})

        patches = [
            patch(
                "qq_bot.message_handler.query_today_alert_summary",
                return_value={
                    "count": 2,
                    "highest_severity": "high",
                    "latest_event": {
                        "timestamp": "2026-06-26T10:00:00",
                        "event_type": "watch_pool_stock_move",
                        "target": "天华新能(300390)",
                        "source": "a-stock-data",
                        "reason": "观察池异动",
                    },
                    "source": "a-stock-data",
                    "data_status": "fresh",
                },
            ),
            patch(
                "qq_bot.message_handler.query_last_push_status",
                return_value={
                    "available": True,
                    "timestamp": "2026-06-26T08:45:00",
                    "feature_name": "daily_premarket",
                    "target_type": "group",
                    "target_id": 1001,
                    "tier": "basic",
                    "data_status": "fresh",
                    "send_result": True,
                },
            ),
            patch(
                "qq_bot.message_handler.query_watch_pool_trend",
                return_value={
                    "status": "ok",
                    "current_count": 10,
                    "previous_count": 8,
                    "added": [{"code": "300390", "name": "天华新能", "reason": "新进入观察池"}],
                    "removed": [],
                    "changed": [],
                    "sources": ["professional_signals"],
                },
            ),
            patch(
                "qq_bot.message_handler.query_realtime_source_health",
                return_value={
                    "status": "healthy",
                    "source": "a-stock-data",
                    "quote_status": "ok",
                    "sector_status": "ok",
                    "quote_stale": False,
                    "sector_stale": False,
                    "trading_time": True,
                    "latest_quote_time": "2026-06-26 10:00:00",
                    "reason": "",
                },
            ),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

        last_push = handle_message(
            {"message_type": "group", "group_id": 1001, "user_id": 1, "raw_message": "最近一次推送状态"},
            send=False,
            entitlement_store=store,
        )
        alert_summary = handle_message(
            {"message_type": "group", "group_id": 1002, "user_id": 1, "raw_message": "今日预警摘要"},
            send=False,
            entitlement_store=store,
        )
        trend = handle_message(
            {"message_type": "group", "group_id": 1002, "user_id": 1, "raw_message": "观察池变化趋势"},
            send=False,
            entitlement_store=store,
        )
        source_health = handle_message(
            {"message_type": "group", "group_id": 1003, "user_id": 1, "raw_message": "数据源健康状态"},
            send=False,
            entitlement_store=store,
        )

        self.assertTrue(last_push["allowed"])
        self.assertEqual(last_push["feature_name"], "last_push_status")
        self.assertIn("daily_premarket", last_push["reply"])
        self.assertTrue(alert_summary["allowed"])
        self.assertEqual(alert_summary["feature_name"], "today_alert_summary")
        self.assertIn("天华新能", alert_summary["reply"])
        self.assertIn("2", alert_summary["reply"])
        self.assertTrue(trend["allowed"])
        self.assertEqual(trend["feature_name"], "watch_pool_trend")
        self.assertIn("新进入观察池", trend["reply"])
        self.assertTrue(source_health["allowed"])
        self.assertEqual(source_health["feature_name"], "realtime_source_health")
        self.assertIn("a-stock-data", source_health["reply"])

    def test_advanced_commands_are_denied_for_basic_tier(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        store = EntitlementStore(groups={1001: "basic"})
        for raw in ["今日预警摘要", "观察池变化趋势", "数据源健康状态"]:
            with self.subTest(raw=raw):
                result = handle_message(
                    {"message_type": "group", "group_id": 1001, "user_id": 1, "raw_message": raw},
                    send=False,
                    entitlement_store=store,
                )
                self.assertFalse(result["allowed"])
                self.assertIn("订阅权限不足", result["reply"])


if __name__ == "__main__":
    unittest.main()
