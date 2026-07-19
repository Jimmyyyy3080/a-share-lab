from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qq_bot.security_master import SecurityMaster, SecurityRecord
from scripts.sync_security_master import run_sync


def _record(code: str = "300390") -> SecurityRecord:
    return SecurityRecord(
        security_id=f"XSHE:{code}",
        code=code,
        name="天华新能",
        exchange="XSHE",
        listing_status="listed",
        trading_status="active",
        list_date="2014-07-31",
        delist_date="",
        aliases=("天华超净",),
        former_codes=(),
        source="fixture",
        source_updated_at="2026-06-26T18:00:00+08:00",
        quality_flags=(),
    )


class SyncSecurityMasterTest(unittest.TestCase):
    def test_offline_mode_preserves_existing_master(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            master_path = root / "security_master.csv"
            status_path = root / "status.json"
            SecurityMaster([_record()]).save(master_path, status_path)
            before = master_path.read_bytes()

            result = run_sync(
                output_path=master_path,
                status_path=status_path,
                overrides_path=root / "missing.json",
                offline=True,
            )

            self.assertEqual(result["result"], "offline_preserved")
            self.assertEqual(master_path.read_bytes(), before)

    def test_failure_and_dry_run_never_replace_existing_master(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            master_path = root / "security_master.csv"
            status_path = root / "status.json"
            SecurityMaster([_record()]).save(master_path, status_path)
            before = master_path.read_bytes()

            failed = run_sync(
                output_path=master_path,
                status_path=status_path,
                overrides_path=root / "missing.json",
                fetcher=lambda _retries: (_ for _ in ()).throw(RuntimeError("upstream unavailable")),
            )
            dry_run = run_sync(
                output_path=master_path,
                status_path=status_path,
                overrides_path=root / "missing.json",
                dry_run=True,
                fetcher=lambda _retries: [
                    {
                        "code": "sz.300390",
                        "code_name": "天华新能",
                        "ipoDate": "2014-07-31",
                        "outDate": "",
                        "type": "1",
                        "status": "1",
                    }
                ],
            )

            self.assertEqual(failed["result"], "failed_preserved")
            self.assertEqual(dry_run["result"], "dry_run")
            self.assertEqual(master_path.read_bytes(), before)
            self.assertNotIn("secret", json.dumps(failed).lower())


if __name__ == "__main__":
    unittest.main()
