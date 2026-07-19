from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class QQBotDeploymentStabilityTest(unittest.TestCase):
    def test_cache_scanner_direct_entry_can_import_project_packages(self) -> None:
        run = subprocess.run(
            [sys.executable, "scripts/cache_based_candidate_scanner.py", "--help"],
            text=True,
            capture_output=True,
            check=False,
        )

        self.assertEqual(run.returncode, 0, run.stderr)

    def test_professional_signal_engine_direct_entry_can_import_project_packages(self) -> None:
        run = subprocess.run(
            [sys.executable, "scripts/professional_signal_engine.py", "--check-imports"],
            text=True,
            capture_output=True,
            check=False,
        )

        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("imports ok", run.stdout.lower())

    def test_stable_pipeline_builds_current_research_artifacts_in_order(self) -> None:
        text = Path("scripts/daily_stable_baostock_pipeline.sh").read_text(encoding="utf-8")

        for script in (
            "akquant_factor_adapter.py",
            "build_visual_dashboard_data.py",
            "build_agent_stock_pool.py",
        ):
            self.assertIn(script, text)
        self.assertLess(text.index("akquant_factor_adapter.py"), text.index("build_visual_dashboard_data.py"))
        self.assertLess(text.index("build_visual_dashboard_data.py"), text.index("build_agent_stock_pool.py"))

    def test_stable_pipeline_refreshes_security_master_before_partition_repair(self) -> None:
        text = Path("scripts/daily_stable_baostock_pipeline.sh").read_text(encoding="utf-8")

        self.assertIn("sync_security_master.py", text)
        self.assertLess(text.index("sync_security_master.py"), text.index("repair_recent_daily_coverage.py"))

    def test_deepseek_timeout_is_explicit_for_local_and_cloud_rollout(self) -> None:
        example = Path("config/qq_bot.env.example").read_text(encoding="utf-8")
        deployment = Path("docs/deployment/qq_bot_deployment.md").read_text(encoding="utf-8")

        self.assertIn("QQ_BOT_LLM_TIMEOUT_SECONDS=20", example)
        self.assertIn("QQ_BOT_LLM_TIMEOUT_SECONDS=20", deployment)

    def test_realtime_rocket_rollout_docs_include_cloud_and_qq_acceptance_steps(self) -> None:
        text = Path("docs/deployment/qq_bot_deployment.md").read_text(encoding="utf-8")

        for expected in (
            "git pull --ff-only origin main",
            "systemctl stop qq-bot.service",
            "QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT=on",
            "QQ_BOT_ROCKET_FULL_MARKET_INTERVAL_SECONDS=60",
            "systemctl enable --now qq-bot.service",
            "systemctl start a-share-lab-qq-bot-health.service",
            "版本状态",
            "浪潮信息现在多少钱",
            "分析浪潮信息",
            "不提交订单",
        ):
            self.assertIn(expected, text)
    def test_default_audit_log_path_is_dated_and_override_still_works(self) -> None:
        from qq_bot.entitlements import record_audit, resolve_audit_log_path

        with tempfile.TemporaryDirectory() as tmp_dir:
            base = Path(tmp_dir)
            default_path = resolve_audit_log_path(base_dir=base, today=date(2026, 6, 26))
            override_path = base / "legacy_audit.jsonl"
            record_audit(
                target_type="group",
                target_id=1017570665,
                feature_name="daily_report",
                tier="internal",
                data_status="fresh",
                send_result=True,
                audit_log_path=override_path,
            )
            self.assertTrue(override_path.exists())
            record = json.loads(override_path.read_text(encoding="utf-8").strip())

        self.assertEqual(default_path.name, "qq_bot_audit_2026-06-26.jsonl")
        self.assertEqual(record["target_id"], 1017570665)

    def test_start_script_debug_once_uses_group_without_requiring_napcat(self) -> None:
        run = subprocess.run(
            [sys.executable, "scripts/start_qq_bot.py", "--group", "1017570665", "--debug", "--once"],
            text=True,
            capture_output=True,
            check=False,
        )

        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("1017570665", run.stdout)
        self.assertIn("debug=True", run.stdout)
        self.assertNotIn("secret", run.stdout.lower())
        self.assertNotIn("token", run.stdout.lower())

    def test_health_service_examples_exist_without_credentials(self) -> None:
        paths = [
            Path("deploy/systemd/a-share-lab-qq-bot-health.service.example"),
            Path("deploy/systemd/a-share-lab-qq-bot-health.timer.example"),
            Path("deploy/launchd/com.a-share-lab.qq-bot-health.plist.example"),
        ]
        for path in paths:
            with self.subTest(path=str(path)):
                self.assertTrue(path.exists())
                text = path.read_text(encoding="utf-8")
                self.assertIn("qq_bot_health_check.py", text)
                self.assertNotIn("sk-", text)
                self.assertNotIn("real_token", text.lower())

        service_text = paths[0].read_text(encoding="utf-8")
        self.assertIn("User=ubuntu", service_text)
        self.assertIn("WorkingDirectory=/home/ubuntu/a-share-lab", service_text)
        self.assertIn("Environment=HOME=/home/ubuntu", service_text)
        self.assertIn("EnvironmentFile=/etc/qq-official-bot.env", service_text)
        self.assertIn("/home/ubuntu/venv/qq_bot/bin/python", service_text)
        self.assertNotIn("/ABSOLUTE/PATH/TO", service_text)


if __name__ == "__main__":
    unittest.main()
