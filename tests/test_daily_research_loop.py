from __future__ import annotations

from datetime import date, datetime
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class Calendar:
    def latest_completed_session(self, now: datetime) -> date:
        return date(2026, 6, 26)

    def health(self) -> dict:
        return {"available": True, "source": "test/XSHG"}


class DailyResearchLoopTest(unittest.TestCase):
    def test_subprocess_commands_include_project_root_on_pythonpath(self) -> None:
        from qq_bot.daily_pipeline import _run_command

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch("qq_bot.daily_pipeline.subprocess.run") as run:
                run.return_value.returncode = 0
                run.return_value.stdout = "ok"
                run.return_value.stderr = ""

                result = _run_command(["python", "scripts/example.py"], cwd=root, timeout_seconds=10)

        child_env = run.call_args.kwargs["env"]
        self.assertTrue(result["ok"])
        self.assertIn(str(root.resolve()), child_env["PYTHONPATH"].split(os.pathsep))

    def test_default_step_contract_includes_selection_signals_report_and_trust(self) -> None:
        from qq_bot.daily_pipeline import build_default_steps

        names = [step.name for step in build_default_steps(project_root=Path.cwd())]

        self.assertEqual(names, ["sync_validation", "freshness", "selection", "signals", "report", "trust"])

    def test_cli_supports_target_dry_run_force_and_resume_controls(self) -> None:
        from scripts.run_daily_research_loop import build_parser

        args = build_parser().parse_args(["--target-date", "2026-06-26", "--dry-run-delivery", "--force", "--no-resume"])

        self.assertEqual(args.target_date, "2026-06-26")
        self.assertTrue(args.dry_run_delivery)
        self.assertTrue(args.force)
        self.assertFalse(args.resume)

    def test_cli_research_loop_keeps_all_delivery_backend_only(self) -> None:
        from scripts.run_daily_research_loop import build_parser, delivery_groups

        args = build_parser().parse_args(["--target-date", "2026-06-26"])

        self.assertEqual(delivery_groups(args), [])

    def test_steps_run_in_order_retry_transient_failure_and_write_manifest(self) -> None:
        from qq_bot.daily_pipeline import DailyResearchPipeline, PipelineStep
        from qq_bot.outbox import OutboxStore

        calls: list[str] = []
        signal_attempts = 0

        def success(name: str):
            def run(target: str) -> dict:
                calls.append(name)
                return {"ok": True, "detail": target, "artifacts": []}

            return run

        def flaky_signal(target: str) -> dict:
            nonlocal signal_attempts
            signal_attempts += 1
            calls.append("signals")
            if signal_attempts == 1:
                raise TimeoutError("temporary timeout")
            return {"ok": True, "detail": target, "artifacts": []}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pipeline = DailyResearchPipeline(
                status_path=root / "status.json",
                outbox=OutboxStore(root / "outbox.json"),
                target_groups=[1001],
                calendar=Calendar(),
                steps=[
                    PipelineStep("sync_validation", success("sync"), max_attempts=1),
                    PipelineStep("freshness", success("freshness"), max_attempts=1),
                    PipelineStep("signals", flaky_signal, max_attempts=2, retry_delay_seconds=0),
                    PipelineStep("report", success("report"), max_attempts=1),
                    PipelineStep("trust", lambda target: {"ok": True, "official_push_allowed": True, "detail": target}, max_attempts=1),
                ],
            )

            result = pipeline.run(target_date="2026-06-26")
            manifest = json.loads((root / "status.json").read_text(encoding="utf-8"))

        self.assertEqual(result["result"], "success")
        self.assertEqual(calls, ["sync", "freshness", "signals", "signals", "report"])
        self.assertEqual(manifest["steps"]["signals"]["attempts"], 2)
        self.assertEqual(manifest["steps"]["signals"]["status"], "success")
        self.assertEqual(manifest["notification_count"], 1)

    def test_permanent_failure_records_step_and_enqueues_one_fault(self) -> None:
        from qq_bot.daily_pipeline import DailyResearchPipeline, PipelineStep
        from qq_bot.outbox import OutboxStore

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outbox = OutboxStore(root / "outbox.json")
            pipeline = DailyResearchPipeline(
                status_path=root / "status.json",
                outbox=outbox,
                target_groups=[1001],
                calendar=Calendar(),
                steps=[
                    PipelineStep(
                        "sync_validation",
                        lambda target: {"ok": False, "retryable": False, "detail": "coverage incomplete"},
                        max_attempts=3,
                    )
                ],
            )

            first = pipeline.run(target_date="2026-06-26")
            second = pipeline.run(target_date="2026-06-26")
            items = outbox.items()

        self.assertEqual(first["result"], "failed")
        self.assertEqual(second["result"], "failed")
        self.assertEqual(first["failed_step"], "sync_validation")
        self.assertEqual(first["steps"]["sync_validation"]["attempts"], 1)
        self.assertEqual(len(items), 1)
        self.assertIn("sync_validation", items[0]["message"])

    def test_resume_skips_valid_steps_but_rechecks_trust_and_deduplicates_success(self) -> None:
        from qq_bot.daily_pipeline import DailyResearchPipeline, PipelineStep
        from qq_bot.outbox import OutboxStore

        calls = {"signals": 0, "trust": 0}

        def signals(target: str) -> dict:
            calls["signals"] += 1
            return {"ok": True, "artifacts": []}

        def trust(target: str) -> dict:
            calls["trust"] += 1
            return {"ok": True, "official_push_allowed": True}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outbox = OutboxStore(root / "outbox.json")
            pipeline = DailyResearchPipeline(
                status_path=root / "status.json",
                outbox=outbox,
                target_groups=[1001],
                calendar=Calendar(),
                steps=[PipelineStep("signals", signals), PipelineStep("trust", trust)],
            )

            pipeline.run(target_date="2026-06-26")
            pipeline.run(target_date="2026-06-26", resume=True)
            items = outbox.items()

        self.assertEqual(calls["signals"], 1)
        self.assertEqual(calls["trust"], 2)
        self.assertEqual(len(items), 1)

    def test_trust_block_prevents_success_notification(self) -> None:
        from qq_bot.daily_pipeline import DailyResearchPipeline, PipelineStep
        from qq_bot.outbox import OutboxStore

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outbox = OutboxStore(root / "outbox.json")
            pipeline = DailyResearchPipeline(
                status_path=root / "status.json",
                outbox=outbox,
                target_groups=[1001],
                calendar=Calendar(),
                steps=[
                    PipelineStep("trust", lambda target: {"ok": True, "official_push_allowed": False, "detail": "stale report"})
                ],
            )

            result = pipeline.run(target_date="2026-06-26")
            items = outbox.items()

        self.assertEqual(result["result"], "blocked")
        self.assertIn("未通过", items[0]["message"])

    def test_success_notification_contains_generated_report_excerpt(self) -> None:
        from qq_bot.daily_pipeline import DailyResearchPipeline, PipelineStep
        from qq_bot.outbox import OutboxStore

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report_path = root / "a_share_daily_report_2026-06-26.md"

            def report(target: str) -> dict:
                report_path.write_text("# A股精简日报\n\n- 报告日期：2026-06-26\n- 今日观察：测试证据。", encoding="utf-8")
                return {"ok": True, "artifacts": [str(report_path)]}

            outbox = OutboxStore(root / "outbox.json")
            pipeline = DailyResearchPipeline(
                status_path=root / "status.json",
                outbox=outbox,
                target_groups=[1001],
                calendar=Calendar(),
                steps=[
                    PipelineStep("report", report),
                    PipelineStep("trust", lambda target: {"ok": True, "official_push_allowed": True}),
                ],
            )

            pipeline.run(target_date="2026-06-26")
            message = outbox.items()[0]["message"]

        self.assertIn("# A股精简日报", message)
        self.assertIn("今日观察：测试证据", message)



if __name__ == "__main__":
    unittest.main()
