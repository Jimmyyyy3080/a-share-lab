from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class QQBotEntitlementsTest(unittest.TestCase):
    def _write_config(self, path: Path) -> None:
        path.write_text(
            json.dumps(
                {
                    "groups": {
                        "1001": "basic",
                        "1002": "advanced",
                        "9001": "internal",
                    },
                    "users": {
                        "2001": "free_trial",
                        "2002": "advanced",
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def test_local_entitlement_model_defaults_to_trial_and_gates_features(self) -> None:
        from qq_bot.entitlements import EntitlementStore

        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "qq_bot_entitlements.json"
            self._write_config(path)
            store = EntitlementStore.from_file(path)

        self.assertEqual(store.tier_for("group", 9999), "free_trial")
        self.assertTrue(store.is_allowed("group", 9999, "help"))
        self.assertFalse(store.is_allowed("group", 9999, "daily_midday"))
        self.assertFalse(store.is_allowed("group", 1001, "qa_deep_analysis"))
        self.assertTrue(store.is_allowed("group", 1001, "daily_midday"))
        self.assertTrue(store.is_allowed("group", 1002, "qa_deep_analysis"))
        self.assertTrue(store.is_allowed("group", 9001, "intraday_alert"))
        self.assertTrue(store.is_allowed("private", 2002, "qa_stock"))

    def test_example_config_uses_fake_ids_and_no_secrets(self) -> None:
        path = Path("config/qq_bot_entitlements.example.json")

        self.assertTrue(path.exists())
        text = path.read_text(encoding="utf-8")
        self.assertIn("100000001", text)
        self.assertNotIn("token", text.lower())
        self.assertNotIn("secret", text.lower())
        self.assertNotIn("sk-", text)

    def test_message_handler_gates_private_and_group_paths_but_keeps_help_open(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        store = EntitlementStore(
            groups={1001: "basic", 1002: "advanced"},
            users={2001: "free_trial", 2002: "advanced"},
        )

        fresh = {"status": "fresh", "latest_trade_date": "2026-06-25", "official_push_allowed": True}
        with patch("qq_bot.message_handler.query_data_trust_status", return_value=fresh):
            denied_private = handle_message(
                {"message_type": "private", "user_id": 2001, "raw_message": "分析300390"},
                send=False,
                entitlement_store=store,
            )
            denied_group = handle_message(
                {"message_type": "group", "group_id": 1001, "user_id": 999, "raw_message": "分析300390"},
                send=False,
                entitlement_store=store,
            )
            allowed_group_help = handle_message(
                {"message_type": "group", "group_id": 1001, "user_id": 999, "raw_message": "帮助"},
                send=False,
                entitlement_store=store,
            )
            allowed_advanced = handle_message(
                {"message_type": "group", "group_id": 1002, "user_id": 999, "raw_message": "分析300390"},
                send=False,
                entitlement_store=store,
            )

        self.assertIn("订阅权限不足", denied_private["reply"])
        self.assertIn("订阅权限不足", denied_group["reply"])
        self.assertIn("帮助", allowed_group_help["reply"])
        self.assertIn("深度观察", allowed_advanced["reply"])
        self.assertEqual(denied_group["tier"], "basic")
        self.assertEqual(allowed_advanced["tier"], "advanced")

    def test_daily_pushes_only_send_to_entitled_groups_and_include_paid_disclaimer(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.push_scheduler import PushScheduler

        store = EntitlementStore(groups={1001: "basic", 1002: "free_trial", 1003: "advanced"})
        sent: list[tuple[str, int, str, dict]] = []

        def fake_send(target_type: str, target_id: int, message: str, **kwargs) -> bool:
            sent.append((target_type, target_id, message, kwargs))
            return True

        scheduler = PushScheduler([1001, 1002, 1003], debug=True, entitlement_store=store)
        with patch("qq_bot.push_scheduler.send_message", side_effect=fake_send), patch(
            "qq_bot.push_scheduler.query_data_trust_status",
            return_value={
                "status": "fresh",
                "latest_trade_date": "2026-06-25",
                "reason": "测试数据状态",
                "sources": ["data_freshness"],
                "official_push_allowed": True,
            },
        ):
            message = scheduler._push_midday()

        self.assertIn("订阅服务仅提供研究内容与数据整理", message)
        self.assertEqual([item[1] for item in sent], [1001, 1003])
        self.assertEqual(sent[0][3]["feature_name"], "daily_midday")
        self.assertEqual(sent[0][3]["tier"], "basic")
        self.assertEqual(sent[1][3]["tier"], "advanced")

    def test_send_message_writes_audit_record_without_message_or_secrets(self) -> None:
        from qq_bot.message_handler import send_message

        with tempfile.TemporaryDirectory() as tmp_dir:
            audit_path = Path(tmp_dir) / "audit.jsonl"
            ok = send_message(
                "group",
                1001,
                "测试消息 token should not be logged",
                debug=True,
                feature_name="daily_midday",
                tier="basic",
                data_status="fresh",
                audit_log_path=audit_path,
            )
            record = json.loads(audit_path.read_text(encoding="utf-8").strip())

        self.assertTrue(ok)
        self.assertEqual(record["target_type"], "group")
        self.assertEqual(record["target_id"], 1001)
        self.assertEqual(record["feature_name"], "daily_midday")
        self.assertEqual(record["tier"], "basic")
        self.assertEqual(record["data_status"], "fresh")
        self.assertTrue(record["send_result"])
        self.assertNotIn("message", record)
        self.assertNotIn("token", json.dumps(record, ensure_ascii=False).lower())

    def test_paid_tier_replies_include_commercial_disclaimer_without_high_risk_words(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        store = EntitlementStore(users={2002: "advanced"})
        with patch(
            "qq_bot.message_handler.query_data_trust_status",
            return_value={"status": "fresh", "latest_trade_date": "2026-06-25", "official_push_allowed": True},
        ):
            result = handle_message(
                {"message_type": "private", "user_id": 2002, "raw_message": "今天锂电怎么看"},
                send=False,
                entitlement_store=store,
            )

        self.assertIn("订阅服务仅提供研究内容与数据整理", result["reply"])
        self.assertIn("不提供个性化投资顾问服务", result["reply"])
        self.assertNotIn("买入", result["reply"])
        self.assertNotIn("卖出", result["reply"])
        self.assertNotIn("推荐", result["reply"])
        self.assertNotIn("保证收益", result["reply"])


if __name__ == "__main__":
    unittest.main()
