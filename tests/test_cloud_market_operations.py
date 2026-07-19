from __future__ import annotations

from pathlib import Path
import unittest


class CloudMarketOperationsTest(unittest.TestCase):
    def test_runtime_requirements_keep_httpx_compatible_with_mootdx(self) -> None:
        requirements = Path("qq_bot/requirements.txt").read_text(encoding="utf-8")

        self.assertIn("httpx>=0.25,<0.26", requirements)
        self.assertIn("mootdx>=0.11", requirements)

    def test_main_deployment_helper_never_deletes_remote_runtime_state(self) -> None:
        script = Path("scripts/deploy_to_tencent.sh").read_text(encoding="utf-8")

        self.assertNotIn("--delete", script)

    def test_systemd_market_sync_units_are_safe_and_scheduled(self) -> None:
        service = Path("deploy/systemd/a-share-lab-market-sync.service.example")
        first_timer = Path("deploy/systemd/a-share-lab-market-sync.timer.example")
        recheck_timer = Path("deploy/systemd/a-share-lab-market-sync-recheck.timer.example")

        for path in (service, first_timer, recheck_timer):
            with self.subTest(path=str(path)):
                self.assertTrue(path.exists())
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("DEEPSEEK_API_KEY=", text)
                self.assertNotIn("QQ_BOT_APP_SECRET=", text)
                self.assertNotIn("sk-", text)

        service_text = service.read_text(encoding="utf-8")
        self.assertIn("Type=oneshot", service_text)
        self.assertIn("scripts/sync_market_eod.py", service_text)
        self.assertIn("EnvironmentFile=", service_text)
        self.assertIn("Environment=HOME=/home/ubuntu", service_text)
        self.assertIn("15:20", first_timer.read_text(encoding="utf-8"))
        self.assertIn("16:10", recheck_timer.read_text(encoding="utf-8"))
        self.assertIn("Persistent=true", first_timer.read_text(encoding="utf-8"))

    def test_deployment_helper_is_resumable_and_never_deletes_cloud_data(self) -> None:
        script = Path("scripts/deploy_market_data_to_tencent.sh")
        self.assertTrue(script.exists())
        text = script.read_text(encoding="utf-8")

        self.assertIn("rsync", text)
        self.assertIn("--partial", text)
        self.assertNotIn("--info=progress2", text)
        self.assertIn("sha256sum", text)
        self.assertIn("cut -d", text)
        self.assertNotIn("--delete", text)
        self.assertNotIn("QQ_BOT_APP_SECRET", text)
        self.assertNotIn("DEEPSEEK_API_KEY", text)
        self.assertNotIn("sk-", text)

    def test_env_example_contains_market_runtime_paths_without_credentials(self) -> None:
        text = Path("config/qq_bot.env.example").read_text(encoding="utf-8")
        for name in (
            "MARKET_CACHE_PATH",
            "MARKET_SYNC_STATUS_PATH",
            "MARKET_SYNC_LOCK_PATH",
            "MARKET_SYNC_MIN_COVERAGE_RATIO",
            "MOOTDX_SERVERS",
        ):
            self.assertIn(name, text)

    def test_daily_loop_systemd_unit_runs_after_recheck_with_memory_guard(self) -> None:
        service = Path("deploy/systemd/a-share-lab-daily-research-loop.service.example")
        timer = Path("deploy/systemd/a-share-lab-daily-research-loop.timer.example")

        self.assertTrue(service.exists())
        self.assertTrue(timer.exists())
        service_text = service.read_text(encoding="utf-8")
        timer_text = timer.read_text(encoding="utf-8")
        self.assertIn("scripts/run_daily_research_loop.py", service_text)
        self.assertIn("MemoryMax=", service_text)
        self.assertIn("Environment=HOME=/home/ubuntu", service_text)
        self.assertIn("16:20", timer_text)
        self.assertIn("Persistent=true", timer_text)


if __name__ == "__main__":
    unittest.main()
