from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest


class QQBotEnvLoaderTest(unittest.TestCase):
    def test_load_env_file_sets_values_without_overwriting_existing_by_default(self) -> None:
        from qq_bot.env_loader import load_env_file

        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "qq_bot.env"
            path.write_text(
                "\n".join(
                    [
                        "# local config",
                        "QQ_BOT_REALTIME_SOURCE=a-stock-data",
                        "QQ_BOT_LLM_PROVIDER=deepseek",
                        "DEEPSEEK_API_KEY=",
                    ]
                ),
                encoding="utf-8",
            )
            old_value = os.environ.get("QQ_BOT_LLM_PROVIDER")
            os.environ["QQ_BOT_LLM_PROVIDER"] = "disabled"
            try:
                loaded = load_env_file(path)
                self.assertEqual(os.environ["QQ_BOT_REALTIME_SOURCE"], "a-stock-data")
                self.assertEqual(os.environ["QQ_BOT_LLM_PROVIDER"], "disabled")
                self.assertNotIn("DEEPSEEK_API_KEY", loaded)
            finally:
                os.environ.pop("QQ_BOT_REALTIME_SOURCE", None)
                if old_value is None:
                    os.environ.pop("QQ_BOT_LLM_PROVIDER", None)
                else:
                    os.environ["QQ_BOT_LLM_PROVIDER"] = old_value


if __name__ == "__main__":
    unittest.main()
