from __future__ import annotations

import json
from pathlib import Path
import unittest


class QQBotLocalGroupStartupTest(unittest.TestCase):
    def test_local_group_is_configured_as_internal_without_secrets(self) -> None:
        path = Path("config/qq_bot_entitlements.json")

        self.assertTrue(path.exists())
        text = path.read_text(encoding="utf-8")
        payload = json.loads(text)

        self.assertEqual(payload["groups"]["1017570665"], "internal")
        self.assertNotIn("token", text.lower())
        self.assertNotIn("secret", text.lower())
        self.assertNotIn("sk-", text)
        self.assertNotIn("api_key", text.lower())


if __name__ == "__main__":
    unittest.main()
