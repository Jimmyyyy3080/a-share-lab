from __future__ import annotations

import importlib
from pathlib import Path
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class QQBotT01T03Test(unittest.TestCase):
    def test_phase1_skeleton_modules_are_importable_without_member_manager(self) -> None:
        expected_modules = [
            "qq_bot",
            "qq_bot.config",
            "qq_bot.bot",
            "qq_bot.message_handler",
            "qq_bot.market_watcher",
            "qq_bot.push_scheduler",
            "qq_bot.response_templates",
            "qq_bot.compliance",
        ]
        for module_name in expected_modules:
            with self.subTest(module=module_name):
                importlib.import_module(module_name)

        self.assertTrue((PROJECT_ROOT / "qq_bot" / "data").is_dir())
        self.assertFalse((PROJECT_ROOT / "qq_bot" / "member_manager.py").exists())

    def test_config_matches_phase1_read_only_defaults(self) -> None:
        from qq_bot import config

        self.assertEqual(config.PROJECT_ROOT, PROJECT_ROOT)
        self.assertEqual(config.OUTPUTS_DIR, PROJECT_ROOT / "outputs")
        self.assertEqual(config.DATA_DIR, PROJECT_ROOT / "data")
        self.assertEqual(config.QQ_BOT_DIR, PROJECT_ROOT / "qq_bot")
        self.assertEqual(config.NAPCAT_HTTP_URL, "http://127.0.0.1:10800")
        self.assertEqual(config.NAPCAT_WS_URL, "ws://127.0.0.1:10801")
        self.assertEqual(config.QQ_BOT_APP_ID, "")
        self.assertEqual(config.QQ_BOT_APP_SECRET, "")
        self.assertFalse(config.A_STOCK_DATA_ENRICHMENT_ENABLED)
        self.assertEqual(config.WATCH_INTERVAL_SECONDS, 300)
        self.assertEqual(config.PLATE_WATCH_INTERVAL_SECONDS, 60)
        self.assertEqual(config.ROCKET_THRESHOLD_PCT, 5.0)
        self.assertEqual(config.PLATE_RISE_THRESHOLD_PCT, 3.0)
        self.assertIn("不构成投资建议", config.DISCLAIMER)
        self.assertFalse(hasattr(config, "PLANS"))
        self.assertFalse(hasattr(config, "FREE_DAILY_QUERY_LIMIT"))

    def test_compliance_sanitizes_and_appends_disclaimer_once(self) -> None:
        from qq_bot.compliance import (
            append_disclaimer,
            contains_banned_words,
            finalize_output,
            sanitize_output,
        )
        from qq_bot.config import DISCLAIMER

        self.assertEqual(contains_banned_words("这个票可以买入吗"), ["买入"])
        self.assertEqual(contains_banned_words("这个票怎么看"), [])
        self.assertNotIn("买入", sanitize_output("推荐买入600519"))

        finalized = finalize_output("推荐买入600519贵州茅台")
        self.assertNotIn("推荐", finalized)
        self.assertNotIn("买入", finalized)
        self.assertNotIn("买点", finalize_output("买点:强势回踩"))
        self.assertIn("观察点", finalize_output("买点:强势回踩"))
        self.assertIn(DISCLAIMER, finalized)
        self.assertEqual(finalized.count(DISCLAIMER), 1)
        self.assertEqual(append_disclaimer(finalized).count(DISCLAIMER), 1)


if __name__ == "__main__":
    unittest.main()
