from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts" / "cron_safe_runner.py"


class CronSafeRunnerTest(unittest.TestCase):
    def run_runner(self, lock_dir: Path, *command: str, timeout: int = 5) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(RUNNER),
                "--lock-dir",
                str(lock_dir),
                "--timeout",
                str(timeout),
                "--",
                *command,
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_refuses_to_run_when_active_lock_pid_is_alive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            lock_dir = tmp_path / "stable.lock"
            lock_dir.mkdir()
            (lock_dir / "pid").write_text(str(os.getpid()), encoding="utf-8")
            marker = tmp_path / "ran.txt"

            result = self.run_runner(lock_dir, sys.executable, "-c", f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')")

            self.assertEqual(result.returncode, 75)
            self.assertFalse(marker.exists())

    def test_removes_stale_lock_and_cleans_up_after_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            lock_dir = tmp_path / "stable.lock"
            lock_dir.mkdir()
            (lock_dir / "pid").write_text("999999", encoding="utf-8")
            marker = tmp_path / "ran.txt"

            result = self.run_runner(lock_dir, sys.executable, "-c", f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')")

            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertEqual(marker.read_text(encoding="utf-8"), "ran")
            self.assertFalse(lock_dir.exists())

    def test_times_out_child_process_and_removes_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_dir = Path(tmp) / "stable.lock"

            result = self.run_runner(lock_dir, sys.executable, "-c", "import time; time.sleep(30)", timeout=1)

            self.assertEqual(result.returncode, 124)
            self.assertFalse(lock_dir.exists())


if __name__ == "__main__":
    unittest.main()
