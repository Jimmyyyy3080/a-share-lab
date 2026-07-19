from __future__ import annotations

from datetime import datetime
from pathlib import Path
import tempfile
import unittest


class IntradayAlertFeedbackTest(unittest.TestCase):
    def test_parser_and_entitlements_keep_feedback_internal_only(self) -> None:
        from qq_bot.entitlements import EntitlementStore
        from qq_bot.message_handler import parse_intent

        useful = parse_intent("预警有用 a1b2c3d4e5f60708")
        invalid = parse_intent("预警无效 a1b2c3d4e5f60708")
        status = parse_intent("预警评测状态")
        store = EntitlementStore(groups={1001: "advanced", 1002: "internal"})

        self.assertEqual(useful["type"], "alert_feedback")
        self.assertEqual(useful["label"], "useful")
        self.assertEqual(invalid["label"], "invalid")
        self.assertEqual(status["type"], "alert_evaluation_status")
        self.assertFalse(store.is_allowed("group", 1001, "alert_feedback"))
        self.assertTrue(store.is_allowed("group", 1002, "alert_feedback"))

    def test_feedback_is_idempotent_per_user_and_event(self) -> None:
        from qq_bot.alert_evaluation import AlertEvaluationStore

        with tempfile.TemporaryDirectory() as tmp:
            store = AlertEvaluationStore(Path(tmp))
            first = store.record_feedback(
                event_id="a1b2c3d4e5f60708",
                label="useful",
                event_type="watch_pool_stock_move",
                target_type="group",
                target_id=1001,
                user_id=7,
                tier="internal",
                now=datetime(2026, 6, 26, 12, 0),
            )
            second = store.record_feedback(
                event_id="a1b2c3d4e5f60708",
                label="invalid",
                event_type="watch_pool_stock_move",
                target_type="group",
                target_id=1001,
                user_id=7,
                tier="internal",
                now=datetime(2026, 6, 26, 12, 1),
            )
            feedback = store.feedback_records()

        self.assertEqual(first["event_id"], second["event_id"])
        self.assertEqual(len(feedback), 1)
        self.assertEqual(feedback[0]["label"], "invalid")

    def test_recommendation_requires_samples_is_bounded_and_supports_apply_rollback(self) -> None:
        from qq_bot.alert_evaluation import AlertEvaluationStore, ThresholdManager

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = AlertEvaluationStore(root)
            manager = ThresholdManager(root / "thresholds.json", evaluation_store=store)
            for index in range(9):
                store.record_feedback(
                    event_id=f"{index:016x}",
                    label="invalid",
                    event_type="watch_pool_stock_move",
                    target_type="group",
                    target_id=1001,
                    user_id=index,
                    tier="internal",
                )
            self.assertIsNone(manager.recommend("watch_pool_stock_move"))
            store.record_feedback(
                event_id="ffffffffffffffff",
                label="invalid",
                event_type="watch_pool_stock_move",
                target_type="group",
                target_id=1001,
                user_id=99,
                tier="internal",
            )

            recommendation = manager.recommend("watch_pool_stock_move")
            before = manager.active()["stock_change_pct"]
            applied = manager.apply(recommendation["id"], actor_tier="internal")
            after = manager.active()["stock_change_pct"]
            rolled_back = manager.rollback(actor_tier="internal")

        self.assertLessEqual(after - before, 0.5)
        self.assertEqual(applied["status"], "applied")
        self.assertEqual(rolled_back["stock_change_pct"], before)

    def test_advanced_user_cannot_apply_recommendation(self) -> None:
        from qq_bot.alert_evaluation import AlertEvaluationStore, ThresholdManager

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manager = ThresholdManager(root / "thresholds.json", evaluation_store=AlertEvaluationStore(root))
            with self.assertRaises(PermissionError):
                manager.apply("missing", actor_tier="advanced")


if __name__ == "__main__":
    unittest.main()
