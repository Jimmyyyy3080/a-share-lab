from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest


class QQBotOutboxTest(unittest.TestCase):
    def test_push_scheduler_registers_outbox_drain_job(self) -> None:
        from qq_bot.push_scheduler import PushScheduler

        class Drainer:
            def drain_once(self) -> dict:
                return {"processed": 0, "delivered": 0, "failed": 0}

        scheduler = PushScheduler([1001], debug=True, outbox_drainer=Drainer())
        scheduler.start()
        try:
            ids = {job.id for job in scheduler.scheduler.get_jobs()}
        finally:
            scheduler.stop()

        self.assertIn("outbox_drain", ids)

    def test_enqueue_is_idempotent_and_contains_no_credentials(self) -> None:
        from qq_bot.outbox import OutboxStore

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "outbox.json"
            store = OutboxStore(path)
            first = store.enqueue(
                notification_key="daily:2026-06-26:1001",
                target_type="group",
                target_id=1001,
                message="日报已生成",
                feature_name="daily_report",
                data_status="fresh",
            )
            second = store.enqueue(
                notification_key="daily:2026-06-26:1001",
                target_type="group",
                target_id=1001,
                message="重复内容不应覆盖",
                feature_name="daily_report",
                data_status="fresh",
            )
            payload = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(payload["items"]), 1)
        self.assertEqual(payload["items"][0]["message"], "日报已生成")
        raw = json.dumps(payload).lower()
        self.assertNotIn("app_secret", raw)
        self.assertNotIn("api_key", raw)
        self.assertNotIn("token", raw)

    def test_drain_retries_failure_and_persists_delivery(self) -> None:
        from qq_bot.outbox import OutboxDrainer, OutboxStore

        attempts: list[str] = []

        def sender(target_type: str, target_id: int, message: str, **kwargs) -> bool:
            attempts.append(message)
            return len(attempts) >= 2

        with tempfile.TemporaryDirectory() as tmp:
            store = OutboxStore(Path(tmp) / "outbox.json")
            store.enqueue(
                notification_key="fault:2026-06-26:1001",
                target_type="group",
                target_id=1001,
                message="流水线失败摘要",
                feature_name="daily_report",
                data_status="failed",
            )
            drainer = OutboxDrainer(store=store, sender=sender, max_attempts=3)

            first = drainer.drain_once()
            second = drainer.drain_once()
            item = store.items()[0]

        self.assertEqual(first["failed"], 1)
        self.assertEqual(second["delivered"], 1)
        self.assertEqual(item["status"], "delivered")
        self.assertEqual(item["attempts"], 2)
        self.assertEqual(len(attempts), 2)

    def test_drain_applies_compliance_filter_before_official_send(self) -> None:
        from qq_bot.outbox import OutboxDrainer, OutboxStore

        sent: list[str] = []

        def sender(target_type: str, target_id: int, message: str, **kwargs) -> bool:
            sent.append(message)
            return True

        with tempfile.TemporaryDirectory() as tmp:
            store = OutboxStore(Path(tmp) / "outbox.json")
            store.enqueue(
                notification_key="safe:1",
                target_type="group",
                target_id=1001,
                message="建议买入并保证收益",
                feature_name="daily_report",
                data_status="fresh",
            )
            OutboxDrainer(store=store, sender=sender).drain_once()

        self.assertEqual(len(sent), 1)
        self.assertNotIn("买入", sent[0])
        self.assertNotIn("保证收益", sent[0])
        self.assertIn("不构成投资建议", sent[0])

    def test_push_scheduler_detects_delivered_daily_loop_and_avoids_fallback_duplicate(self) -> None:
        from qq_bot.outbox import OutboxStore
        from qq_bot.push_scheduler import PushScheduler

        with tempfile.TemporaryDirectory() as tmp:
            store = OutboxStore(Path(tmp) / "outbox.json")
            item = store.enqueue(
                notification_key="daily_loop:success:2026-06-26:1001",
                target_type="group",
                target_id=1001,
                message="report",
                feature_name="daily_report",
                data_status="fresh",
            )
            store.record_attempt(item["id"], delivered=True)
            scheduler = PushScheduler([1001], debug=True, outbox_store=store)

            self.assertTrue(scheduler._daily_loop_delivery_done(1001, "2026-06-26"))
            self.assertFalse(scheduler._daily_loop_delivery_done(1002, "2026-06-26"))


if __name__ == "__main__":
    unittest.main()
