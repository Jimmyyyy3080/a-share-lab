from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import intraday_missing_batch


class IntradayMissingBatchTest(unittest.TestCase):
    def test_import_subprocess_timeout_writes_status_and_returns_124(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            status_path = Path(tmp) / "intraday_status.json"
            with mock.patch.object(intraday_missing_batch, "STATUS_JSON", status_path), mock.patch.object(
                intraday_missing_batch, "all_symbols", return_value=["000001"]
            ), mock.patch.object(intraday_missing_batch, "missing_periods", return_value=["60m"]), mock.patch.object(
                subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd=["import"], timeout=1)
            ), mock.patch.object(sys, "argv", ["intraday_missing_batch.py", "--batch-size", "1", "--import-timeout", "1"]):
                rc = intraday_missing_batch.main()

            self.assertEqual(rc, 124)
            payload = json.loads(status_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["returncode"], 124)
            self.assertTrue(payload["timed_out"])


if __name__ == "__main__":
    unittest.main()
