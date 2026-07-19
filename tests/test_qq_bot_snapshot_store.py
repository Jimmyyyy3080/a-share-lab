from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qq_bot.snapshot_store import SnapshotStore


class SnapshotStoreTest(unittest.TestCase):
    def test_round_trip_preserves_schema_and_latest_pointer(self) -> None:
        with TemporaryDirectory() as tmp:
            store = SnapshotStore(Path(tmp))
            saved = store.write(
                domain="sector_flow",
                target="半导体",
                payload={"main_flow_1d_yi": 12.3},
                meta={"source": "fake", "as_of": "2026-07-01", "trust_state": "verified"},
            )

            loaded = store.read_latest("sector_flow", "半导体")

            self.assertEqual(saved["schema_version"], 1)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded["payload"]["main_flow_1d_yi"], 12.3)
            self.assertEqual(list(Path(tmp).rglob("*.tmp")), [])

    def test_snapshot_rejects_sensitive_keys(self) -> None:
        with TemporaryDirectory() as tmp:
            store = SnapshotStore(Path(tmp))

            with self.assertRaises(ValueError):
                store.write(
                    "quote",
                    "000001",
                    {"token": "fake-secret"},
                    {"source": "fake", "as_of": "2026-07-01"},
                )

            self.assertEqual(list(Path(tmp).rglob("*.json")), [])


if __name__ == "__main__":
    unittest.main()
