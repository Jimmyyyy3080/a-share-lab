from __future__ import annotations

import asyncio
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


class QQBotOfficialDeliveryTest(unittest.TestCase):
    def test_systemd_service_runs_official_bot_with_external_env(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        body = (project_root / "deploy" / "systemd" / "a-share-lab-qq-bot.service.example").read_text(encoding="utf-8")

        self.assertIn("EnvironmentFile=/etc/qq-official-bot.env", body)
        self.assertIn("-m qq_bot.official_bot", body)
        self.assertIn("User=ubuntu", body)
        self.assertIn("WorkingDirectory=/home/ubuntu/a-share-lab", body)
        self.assertIn("ExecStart=/home/ubuntu/venv/qq_bot/bin/python", body)
        self.assertNotIn("/ABSOLUTE/PATH/TO", body)
        self.assertNotIn("scripts/start_qq_bot.py", body)

    def test_market_watcher_uses_injected_official_sender(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.market_watcher import MarketWatcher

        sent: list[tuple[str, int, str]] = []

        def sender(target_type: str, target_id: int, message: str, **kwargs) -> bool:
            sent.append((target_type, target_id, message))
            return True

        watcher = MarketWatcher(
            debug=False,
            message_sender=sender,
            entitlement_store=EntitlementStore(groups={1017570665: "advanced"}),
        )
        watcher.push_to_groups([1017570665], "预警测试")

        self.assertEqual(sent, [("group", 1017570665, "预警测试")])

    def test_market_watcher_applies_entitlement_gate_and_forwards_tier(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.market_watcher import MarketWatcher

        sent: list[dict] = []

        def sender(target_type: str, target_id: int, message: str, **kwargs) -> bool:
            sent.append({"target_id": target_id, "tier": kwargs.get("tier"), "feature": kwargs.get("feature_name")})
            return True

        watcher = MarketWatcher(
            debug=False,
            message_sender=sender,
            entitlement_store=EntitlementStore(groups={1001: "basic", 1002: "advanced"}),
        )
        watcher.push_to_groups([1001, 1002], "预警测试")

        self.assertEqual(sent, [{"target_id": 1002, "tier": "advanced", "feature": "intraday_alert"}])

    def test_openid_store_maps_single_configured_group_without_logging_secret(self) -> None:
        from qq_bot.official_targets import OfficialGroupOpenidStore

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "official_group_openids.json"
            store = OfficialGroupOpenidStore(path=path, target_groups=[1017570665])

            local_group_id = store.observe_group_openid("group-openid-abc")

            self.assertEqual(local_group_id, 1017570665)
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["groups"]["1017570665"], "group-openid-abc")
            self.assertEqual(payload["observed"][0]["group_openid"], "group-openid-abc")
            self.assertNotIn("secret", json.dumps(payload, ensure_ascii=False).lower())

    def test_push_scheduler_uses_injected_sender_for_daily_pushes(self) -> None:
        from qq_bot.push_scheduler import PushScheduler

        sent: list[dict] = []

        def fake_sender(target_type: str, target_id: int, message: str, **kwargs) -> bool:
            sent.append(
                {
                    "target_type": target_type,
                    "target_id": target_id,
                    "message": message,
                    "feature_name": kwargs.get("feature_name"),
                    "tier": kwargs.get("tier"),
                    "data_status": kwargs.get("data_status"),
                }
            )
            return True

        scheduler = PushScheduler(target_groups=[1017570665], debug=False, message_sender=fake_sender)

        with patch("qq_bot.push_scheduler.query_data_trust_status") as trust:
            trust.return_value = {
                "status": "fresh",
                "report_date": "2026-06-26",
                "latest_trade_date": "2026-06-26",
                "reason": "test",
                "sources": ["test"],
                "official_push_allowed": True,
            }
            message = scheduler._push_midday()

        self.assertIn("午间复盘", message)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["target_type"], "group")
        self.assertEqual(sent[0]["target_id"], 1017570665)
        self.assertEqual(sent[0]["feature_name"], "daily_midday")
        self.assertEqual(sent[0]["tier"], "internal")
        self.assertEqual(sent[0]["data_status"], "fresh")

    def test_official_sender_resolves_group_openid_and_records_audit(self) -> None:
        from qq_bot.official_targets import OfficialGroupOpenidStore
        from qq_bot.official_bot import OfficialMessageSender

        class FakeApi:
            def __init__(self) -> None:
                self.calls: list[dict] = []

            async def post_group_message(self, **kwargs):
                self.calls.append(kwargs)
                return object()

        with tempfile.TemporaryDirectory() as tmp:
            mapping_path = Path(tmp) / "official_group_openids.json"
            audit_path = Path(tmp) / "audit.jsonl"
            store = OfficialGroupOpenidStore(path=mapping_path, target_groups=[1017570665])
            store.observe_group_openid("group-openid-xyz")
            api = FakeApi()
            sender = OfficialMessageSender(api=api, openid_store=store, audit_log_path=audit_path)

            sent = sender.send_sync(
                "group",
                1017570665,
                "测试推送",
                feature_name="daily_report",
                tier="internal",
                data_status="fresh",
            )

            self.assertTrue(sent)
            self.assertEqual(api.calls[0]["group_openid"], "group-openid-xyz")
            self.assertTrue(api.calls[0]["content"].startswith("测试推送"))
            self.assertIn("仅供研究观察", api.calls[0]["content"])
            record = json.loads(audit_path.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["target_id"], 1017570665)
            self.assertTrue(record["send_result"])

    def test_official_sender_uses_unique_msg_seq_for_repeated_group_sends(self) -> None:
        from qq_bot.official_targets import OfficialGroupOpenidStore
        from qq_bot.official_bot import OfficialMessageSender

        class FakeApi:
            def __init__(self) -> None:
                self.calls: list[dict] = []

            async def post_group_message(self, **kwargs):
                self.calls.append(kwargs)
                return object()

        with tempfile.TemporaryDirectory() as tmp:
            store = OfficialGroupOpenidStore(path=Path(tmp) / "official_group_openids.json", target_groups=[1017570665])
            store.observe_group_openid("group-openid-xyz")
            api = FakeApi()
            sender = OfficialMessageSender(api=api, openid_store=store, audit_log_path=Path(tmp) / "audit.jsonl")

            sender.send_sync("group", 1017570665, "第一条", feature_name="daily_report", tier="internal")
            sender.send_sync("group", 1017570665, "第二条", feature_name="daily_report", tier="internal")

            self.assertEqual(len(api.calls), 2)
            self.assertIsInstance(api.calls[0]["msg_seq"], int)
            self.assertIsInstance(api.calls[1]["msg_seq"], int)
            self.assertNotEqual(api.calls[0]["msg_seq"], api.calls[1]["msg_seq"])

    def test_official_group_reply_splits_long_message_with_unique_msg_seq(self) -> None:
        from qq_bot.config import DISCLAIMER
        from qq_bot.official_bot import post_group_message_chunks

        class FakeApi:
            def __init__(self) -> None:
                self.calls: list[dict] = []

            async def post_group_message(self, **kwargs):
                self.calls.append(kwargs)
                return object()

        api = FakeApi()
        asyncio.run(
            post_group_message_chunks(
                api,
                group_openid="group-openid-xyz",
                content=("第一段。" * 10) + "\n\n" + ("第二段。" * 10),
                msg_id="message-id",
                max_chars=40,
            )
        )

        self.assertGreaterEqual(len(api.calls), 2)
        self.assertEqual(len({item["msg_seq"] for item in api.calls}), len(api.calls))
        self.assertTrue(all(item["msg_id"] == "message-id" for item in api.calls))
        self.assertTrue(api.calls[-1]["content"].endswith(DISCLAIMER))
        self.assertTrue(all("**" not in item["content"] for item in api.calls))

    def test_official_group_reply_retries_only_the_failed_chunk(self) -> None:
        from qq_bot.official_bot import post_group_message_chunks

        class FlakyApi:
            def __init__(self) -> None:
                self.calls: list[dict] = []
                self.failed_once = False

            async def post_group_message(self, **kwargs):
                self.calls.append(kwargs)
                if "第二段" in kwargs["content"] and not self.failed_once:
                    self.failed_once = True
                    raise RuntimeError("temporary")
                return object()

        api = FlakyApi()
        asyncio.run(
            post_group_message_chunks(
                api,
                group_openid="group-openid-xyz",
                content=("第一段。" * 8) + "\n\n" + ("第二段。" * 8),
                msg_id="message-id",
                max_chars=36,
                max_retries=1,
                retry_delay=0,
            )
        )

        first_calls = [item for item in api.calls if "第一段" in item["content"]]
        failed_chunk_calls = [item for item in api.calls if "第二段" in item["content"]]
        self.assertEqual(len(first_calls), 1)
        self.assertEqual(len(failed_chunk_calls), 2)
        self.assertEqual(failed_chunk_calls[0]["msg_seq"], failed_chunk_calls[1]["msg_seq"])

    def test_persisted_chunk_state_resumes_without_resending_successful_chunks(self) -> None:
        from qq_bot.official_bot import OfficialDeliveryStore, post_group_message_chunks

        class FlakyApi:
            def __init__(self) -> None:
                self.calls: list[dict] = []
                self.fail_second = True

            async def post_group_message(self, **kwargs):
                self.calls.append(kwargs)
                if "第二段" in kwargs["content"] and self.fail_second:
                    self.fail_second = False
                    raise RuntimeError("temporary")
                return object()

        with tempfile.TemporaryDirectory() as tmp:
            api = FlakyApi()
            state_path = Path(tmp) / "official_delivery_state.json"
            event_key = "event-key"
            content = ("第一段。" * 8) + "\n\n" + ("第二段。" * 8) + "\n\n" + ("第三段。" * 8)

            with self.assertRaises(RuntimeError):
                asyncio.run(
                    post_group_message_chunks(
                        api,
                        group_openid="group-openid-xyz",
                        content=content,
                        msg_id="message-id",
                        max_chars=36,
                        max_retries=0,
                        event_key=event_key,
                        delivery_store=OfficialDeliveryStore(state_path),
                    )
                )

            asyncio.run(
                post_group_message_chunks(
                    api,
                    group_openid="group-openid-xyz",
                    content=content,
                    msg_id="message-id",
                    max_chars=36,
                    max_retries=0,
                    event_key=event_key,
                    delivery_store=OfficialDeliveryStore(state_path),
                )
            )

            self.assertEqual(len([item for item in api.calls if "第一段" in item["content"]]), 1)
            self.assertEqual(len([item for item in api.calls if "第二段" in item["content"]]), 2)
            self.assertEqual(len([item for item in api.calls if "第三段" in item["content"]]), 1)

    def test_duplicate_inbound_event_produces_one_logical_reply(self) -> None:
        from qq_bot.official_bot import OfficialDeliveryStore, QQOfficialBot

        class FakeApi:
            def __init__(self) -> None:
                self.calls: list[dict] = []

            async def post_group_message(self, **kwargs):
                self.calls.append(kwargs)
                return object()

        class FakeOpenidStore:
            @staticmethod
            def observe_group_openid(_: str) -> int:
                return 1001

        with tempfile.TemporaryDirectory() as tmp:
            bot = object.__new__(QQOfficialBot)
            bot.api = FakeApi()
            bot.openid_store = FakeOpenidStore()
            bot.delivery_store = OfficialDeliveryStore(Path(tmp) / "official_delivery_state.json")
            message = SimpleNamespace(
                id="message-id-1",
                content="<@bot> 浪潮信息怎么样",
                mentions=[SimpleNamespace(id="bot")],
                group_openid="group-openid-xyz",
                author=SimpleNamespace(member_openid="member-openid-1"),
            )

            async def scenario() -> None:
                await bot._handle_message(message, "group")
                await bot._handle_message(message, "group")

            with (
                patch(
                    "qq_bot.official_bot.resolve_entitled_reply",
                    return_value=("只应发送一次", False, "qa_deep_analysis", "advanced"),
                ) as resolver,
                patch("qq_bot.official_bot.record_audit"),
            ):
                asyncio.run(scenario())

            self.assertEqual(resolver.await_count, 1)
            self.assertEqual(len(bot.api.calls), 1)

    def test_entitlement_reply_runs_off_event_loop(self) -> None:
        from qq_bot.official_bot import resolve_entitled_reply

        def slow_reply(*args, **kwargs):
            time.sleep(0.05)
            return "完成", False, "qa_deep_analysis", "advanced"

        async def scenario():
            with patch("qq_bot.official_bot._reply_for_entitlement", side_effect=slow_reply):
                task = asyncio.create_task(
                    resolve_entitled_reply(
                        {"type": "research"},
                        "group",
                        1,
                        actor_key="actor",
                        timeout=1,
                    )
                )
                await asyncio.sleep(0.005)
                ticker_ran = not task.done()
                result = await task
            return ticker_ran, result

        ticker_ran, result = asyncio.run(scenario())

        self.assertTrue(ticker_ran)
        self.assertEqual(result[0], "完成")

    def test_default_entitlement_timeout_covers_tools_and_llm_for_each_query_unit(self) -> None:
        from qq_bot.official_bot import _entitled_reply_timeout_seconds

        intent = {
            "type": "research",
            "raw": "锂电板块怎么样，融捷股份怎么样",
            "query_contract": {
                "query_units": [
                    {"id": "q1", "status": "pending"},
                    {"id": "q2", "status": "pending"},
                ]
            },
        }

        with (
            patch("qq_bot.official_bot.QQ_BOT_QA_TIMEOUT_SECONDS", 20.0),
            patch("qq_bot.official_bot.QQ_BOT_LLM_TIMEOUT_SECONDS", 20.0),
            patch("qq_bot.official_bot.QQ_BOT_RESEARCH_MAX_ROUNDS", 2),
        ):
            budget = _entitled_reply_timeout_seconds(intent)

        self.assertEqual(budget, 130.0)

    def test_explicit_entitlement_timeout_remains_an_exact_test_and_callsite_override(self) -> None:
        from qq_bot.official_bot import _entitled_reply_timeout_seconds

        intent = {
            "type": "research",
            "raw": "锂电板块怎么样，融捷股份怎么样",
            "query_contract": {
                "query_units": [
                    {"id": "q1", "status": "pending"},
                    {"id": "q2", "status": "pending"},
                ]
            },
        }

        self.assertEqual(_entitled_reply_timeout_seconds(intent, override=1.25), 1.25)

    def test_official_clean_content_removes_visible_mention_prefix(self) -> None:
        from qq_bot.official_bot import QQOfficialBot
        from qq_bot.message_handler import parse_intent

        cleaned = QQOfficialBot._clean_content("@Jimmy投资 数据源健康状态")

        self.assertEqual(cleaned, "数据源健康状态")
        self.assertEqual(parse_intent(cleaned)["type"], "realtime_source_health")
        self.assertEqual(parse_intent("数据源新鲜度")["type"], "realtime_source_health")

    def test_sector_move_question_uses_advanced_agent_without_sending_or_leaking_openid(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import handle_message

        evidence_reply = (
            "🤖 【AI研究助手】医药板块上涨原因观察\n"
            "观察事实：板块涨幅 2.1%\n"
            "可能催化：未找到可确认的新闻催化\n"
            "研究边界：仅做数据整理和研究观察，不构成投资建议。"
        )
        event = {
            "message_type": "group",
            "group_id": 1001,
            "user_id": 7,
            "actor_openid": "openid-user-a",
            "raw_message": "今天医药为什么上涨",
        }
        store = EntitlementStore(groups={1001: "advanced"})
        trust = {
            "status": "fresh",
            "official_push_allowed": True,
            "latest_trade_date": "2026-06-29",
        }

        with (
            patch("qq_bot.message_handler.QQ_BOT_AI_QA_ENABLED", True),
            patch("qq_bot.message_handler.query_data_trust_status", return_value=trust),
            patch("qq_bot.message_handler.build_agent_reply", return_value=evidence_reply) as agent,
            patch("qq_bot.message_handler.send_message") as sender,
        ):
            result = handle_message(event, send=False, entitlement_store=store)

        self.assertTrue(result["allowed"])
        self.assertEqual(result["feature_name"], "qa_deep_analysis")
        self.assertEqual(result["tier"], "advanced")
        self.assertFalse(result["sent"])
        self.assertIn("观察事实", result["reply"])
        self.assertIn("研究边界", result["reply"])
        self.assertNotIn("openid-user-a", json.dumps(result, ensure_ascii=False))
        agent.assert_called_once()
        sender.assert_not_called()

    def test_recognized_sector_phrasings_reach_agent_without_help_or_clarification(self) -> None:
        from qq_bot import message_handler
        from qq_bot.agent_query import ConversationContext
        from qq_bot.entitlements import EntitlementStore

        message_handler._CONVERSATION_CONTEXT = ConversationContext()
        event = {
            "message_type": "group",
            "group_id": 1001,
            "user_id": 7,
            "raw_message": "光伏为什么上涨",
        }
        store = EntitlementStore(groups={1001: "advanced"})
        trust = {
            "status": "fresh",
            "official_push_allowed": True,
            "latest_trade_date": "2026-06-30",
        }
        seen_queries: list[dict] = []

        def fake_agent(query: dict, **_: object) -> str:
            seen_queries.append(query)
            return "光伏设备板块证据摘要"

        with (
            patch("qq_bot.message_handler.QQ_BOT_AI_QA_ENABLED", True),
            patch("qq_bot.message_handler.query_data_trust_status", return_value=trust),
            patch("qq_bot.message_handler.build_agent_reply", side_effect=fake_agent),
        ):
            first = message_handler.handle_message(event, send=False, entitlement_store=store)
            event["raw_message"] = "板块光伏"
            second = message_handler.handle_message(event, send=False, entitlement_store=store)

        self.assertIn("光伏设备板块证据摘要", first["reply"])
        self.assertEqual(first["intent"]["type"], "deep_analysis")
        self.assertEqual(second["intent"]["type"], "sector")
        self.assertIn("光伏设备板块证据摘要", second["reply"])
        self.assertEqual(seen_queries[0]["intent"], "sector_move_reason")
        self.assertEqual(seen_queries[0]["topic"], "光伏设备")
        self.assertEqual(seen_queries[1]["intent"], "sector_topic")
        self.assertEqual(seen_queries[1]["topic"], "光伏设备")


if __name__ == "__main__":
    unittest.main()
