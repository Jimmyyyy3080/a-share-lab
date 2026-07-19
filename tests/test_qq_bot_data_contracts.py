from __future__ import annotations

import unittest

from qq_bot.data_contracts import ObservationMeta, can_support_current_claim, normalize_trust_state


class DataContractsTest(unittest.TestCase):
    def test_legacy_statuses_map_to_four_canonical_states(self) -> None:
        self.assertEqual(normalize_trust_state("ok", stale=False), "verified")
        self.assertEqual(normalize_trust_state("degraded", stale=False), "degraded")
        self.assertEqual(normalize_trust_state("ok", stale=True), "stale")
        self.assertEqual(normalize_trust_state("failed", stale=False), "unavailable")

    def test_only_current_verified_or_degraded_data_supports_current_claims(self) -> None:
        verified = ObservationMeta(source="fake", as_of="2026-07-01", trust_state="verified")
        degraded = ObservationMeta(source="fake", as_of="2026-07-01", trust_state="degraded")
        stale = ObservationMeta(source="fake", as_of="2026-06-30", trust_state="stale")

        self.assertTrue(can_support_current_claim(verified))
        self.assertTrue(can_support_current_claim(degraded))
        self.assertFalse(can_support_current_claim(stale))

    def test_snapshot_configuration_uses_local_runtime_directory(self) -> None:
        from qq_bot.config import QQ_BOT_SNAPSHOT_DIR, QQ_BOT_SNAPSHOT_SCHEMA_VERSION

        self.assertEqual(QQ_BOT_SNAPSHOT_SCHEMA_VERSION, 1)
        self.assertEqual(QQ_BOT_SNAPSHOT_DIR.name, "snapshots")


if __name__ == "__main__":
    unittest.main()
