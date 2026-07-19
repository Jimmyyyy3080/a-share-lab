from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class QQBotHealthCheckTest(unittest.TestCase):
    def test_v2_audit_contains_bounded_metrics_without_raw_evidence_or_secrets(self) -> None:
        from qq_bot.runtime_state import build_research_audit_record

        record = build_research_audit_record(
            research_rounds=2,
            tool_calls=8,
            tool_status_counts={"ok": 7, "degraded": 1},
            evidence_count=12,
            trust_summary={"verified": 10, "degraded": 2},
            reasoner_status="ok",
            claim_verification="allow",
            fallback_used=False,
            send_result="sent",
        )

        self.assertEqual(record["research_rounds"], 2)
        self.assertLessEqual(record["tool_calls"], 8)
        self.assertIn("claim_verification", record)
        serialized = json.dumps(record, ensure_ascii=False).lower()
        for forbidden in ("token", "secret", "authorization", "raw_evidence", "prompt"):
            self.assertNotIn(forbidden, serialized)

    def test_health_check_reports_snapshot_reasoner_and_claim_verifier(self) -> None:
        from scripts.qq_bot_health_check import run_health_check

        with tempfile.TemporaryDirectory() as tmp:
            result = run_health_check(
                entitlements_path=Path(tmp) / "entitlements.json",
                audit_log_path=Path(tmp) / "audit.jsonl",
            )

        for key in (
            "trusted_snapshots",
            "research_reasoner",
            "claim_verifier",
            "scheduled_push",
            "audit_log",
            "runtime_version",
            "rocket_full_market",
            "rocket_priority",
        ):
            self.assertIn(key, result["checks"])
        serialized = json.dumps(result, ensure_ascii=False).lower()
        self.assertNotIn("api_key", serialized)
        self.assertNotIn("app_secret", serialized)

    def test_daily_report_health_uses_latest_completed_exchange_session(self) -> None:
        from scripts.qq_bot_health_check import check_daily_report

        class Calendar:
            def latest_completed_session(self, now: datetime) -> date:
                return date(2026, 6, 26)

        with tempfile.TemporaryDirectory() as tmp:
            outputs = Path(tmp)
            (outputs / "a_share_daily_report_2026-06-26.md").write_text("report", encoding="utf-8")
            result = check_daily_report(
                outputs,
                calendar_service=Calendar(),
                now=datetime(2026, 6, 27, 10, 0),
            )

        self.assertTrue(result["ok"])
        self.assertEqual(result["report_date"], "2026-06-26")

    def test_env_example_exists_and_contains_no_real_secrets(self) -> None:
        path = Path("config/qq_bot.env.example")

        self.assertTrue(path.exists())
        text = path.read_text(encoding="utf-8")
        for name in [
            "QQ_PROTOCOL",
            "NAPCAT_HTTP_URL",
            "NAPCAT_WS_URL",
            "QQ_BOT_ENTITLEMENTS_PATH",
            "QQ_BOT_AUDIT_LOG_PATH",
            "QQ_BOT_AI_QA_ENABLED",
            "QQ_BOT_LLM_ENABLED",
            "QQ_BOT_REALTIME_SOURCE",
            "QQ_BOT_INTRADAY_V2_ENABLED",
        ]:
            self.assertIn(name, text)
        self.assertNotIn("sk-", text)
        self.assertNotIn("real_token", text.lower())
        self.assertNotIn("password=", text.lower())

    def test_deployment_docs_and_service_examples_exist_without_credentials(self) -> None:
        paths = [
            Path("docs/deployment/qq_bot_deployment.md"),
            Path("deploy/launchd/com.a-share-lab.qq-bot.plist.example"),
            Path("deploy/systemd/a-share-lab-qq-bot.service.example"),
        ]
        for path in paths:
            with self.subTest(path=str(path)):
                self.assertTrue(path.exists())
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("sk-", text)
                self.assertNotIn("real_token", text.lower())
                self.assertNotIn("app_secret=", text.lower())

    def test_health_check_returns_structured_status_with_temp_paths(self) -> None:
        from scripts.qq_bot_health_check import run_health_check

        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            entitlements = root / "qq_bot_entitlements.json"
            audit_log = root / "audit" / "audit.jsonl"
            entitlements.write_text('{"groups":{"100000001":"basic"}}', encoding="utf-8")
            result = run_health_check(entitlements_path=entitlements, audit_log_path=audit_log)

        self.assertIn(result["status"], {"healthy", "degraded", "failed"})
        self.assertIn("checks", result)
        for name in [
            "imports",
            "push_scheduler",
            "market_watcher",
            "data_trust",
            "daily_report",
            "entitlements",
            "audit_log",
            "realtime_adapter",
            "market_sync",
            "trading_calendar",
            "daily_research_loop",
            "official_outbox",
            "intraday_evaluation",
        ]:
            self.assertIn(name, result["checks"])

    def test_health_check_cli_outputs_json_and_text(self) -> None:
        json_run = subprocess.run(
            [sys.executable, "scripts/qq_bot_health_check.py"],
            cwd=Path.cwd(),
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertIn(json_run.returncode, {0, 2})
        parsed = json.loads(json_run.stdout)
        self.assertIn("status", parsed)

        text_run = subprocess.run(
            [sys.executable, "scripts/qq_bot_health_check.py", "--text", "--no-env-file"],
            cwd=Path.cwd(),
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertIn(text_run.returncode, {0, 2})
        self.assertIn("QQ Bot Health", text_run.stdout)


if __name__ == "__main__":
    unittest.main()
