from __future__ import annotations

from datetime import date
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class IntradaySessionReplayTest(unittest.TestCase):
    def test_script_runs_directly_from_project_root(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [
                    sys.executable,
                    "scripts/replay_intraday_session.py",
                    "--synthetic",
                    "--date",
                    "2026-06-26",
                    "--output-dir",
                    tmp,
                ],
                cwd=project_root,
                text=True,
                capture_output=True,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"session_sample_count": 242', result.stdout)

    def test_cli_accepts_output_directory_for_daily_summary(self) -> None:
        from scripts.replay_intraday_session import build_parser

        args = build_parser().parse_args(["--synthetic", "--date", "2026-06-26", "--output-dir", "/tmp/eval"])

        self.assertEqual(args.output_dir, "/tmp/eval")

    def test_full_session_minutes_exclude_lunch_and_replay_estimates_misses(self) -> None:
        from scripts.replay_intraday_session import generate_session_minutes, replay_session

        minutes = generate_session_minutes(date(2026, 6, 26))
        samples = [
            {"timestamp": value.isoformat(sep=" "), "change_pct": 0.0, "alerted": False}
            for value in minutes
        ]
        samples[10]["change_pct"] = 6.0
        samples[10]["alerted"] = True
        samples[200]["change_pct"] = 7.0

        summary = replay_session(samples, change_threshold_pct=5.0)

        self.assertEqual(len(minutes), 242)
        self.assertFalse(any(value.hour == 12 for value in minutes))
        self.assertEqual(summary["session_sample_count"], 242)
        self.assertEqual(summary["qualified_count"], 2)
        self.assertEqual(summary["sent_count"], 1)
        self.assertEqual(summary["missed_alert_estimate"], 1)

    def test_replay_result_is_included_in_daily_evaluation_summary(self) -> None:
        from qq_bot.alert_evaluation import AlertEvaluationStore

        with tempfile.TemporaryDirectory() as tmp:
            store = AlertEvaluationStore(Path(tmp))
            store.record_replay_summary(
                {"session_sample_count": 242, "qualified_count": 4, "sent_count": 3, "missed_alert_estimate": 1},
                day=date(2026, 6, 26),
            )
            summary = store.daily_summary(day=date(2026, 6, 26))

        self.assertEqual(summary["replay"]["missed_alert_estimate"], 1)


if __name__ == "__main__":
    unittest.main()
