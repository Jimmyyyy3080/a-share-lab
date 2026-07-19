from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qq_bot.research_memory import ResearchMemoryStore


class ResearchMemoryTest(unittest.TestCase):
    def test_memory_keeps_watchlist_and_preferences_per_hashed_actor(self) -> None:
        with TemporaryDirectory() as tmp:
            store = ResearchMemoryStore(Path(tmp))
            store.update(
                "actor-a",
                {
                    "watchlist": ["300390"],
                    "themes": ["锂电"],
                    "detail_mode": "summary",
                },
            )

            self.assertEqual(store.load("actor-a")["watchlist"], ["300390"])
            self.assertEqual(store.load("actor-b"), {})
            self.assertNotIn("actor-a", " ".join(path.name for path in Path(tmp).glob("*.json")))

    def test_memory_rejects_positions_cost_and_credentials(self) -> None:
        with TemporaryDirectory() as tmp:
            store = ResearchMemoryStore(Path(tmp))
            for payload in (
                {"positions": ["300390"]},
                {"cost_basis": 10.2},
                {"token": "fake"},
            ):
                with self.assertRaises(ValueError):
                    store.update("actor-a", payload)

    def test_prompt_context_is_bounded_and_resettable(self) -> None:
        with TemporaryDirectory() as tmp:
            store = ResearchMemoryStore(Path(tmp))
            store.update(
                "actor-a",
                {
                    "themes": [f"主题{i}" for i in range(120)],
                    "research_summaries": ["x" * 600 for _ in range(30)],
                },
            )

            context = store.build_prompt_context("actor-a")

            self.assertEqual(len(context["themes"]), 100)
            self.assertEqual(len(context["research_summaries"]), 20)
            self.assertTrue(all(len(item) <= 500 for item in context["research_summaries"]))
            store.reset("actor-a")
            self.assertEqual(store.load("actor-a"), {})

    def test_memory_configuration_uses_runtime_subdirectory(self) -> None:
        from qq_bot.config import QQ_BOT_RESEARCH_MEMORY_DIR

        self.assertEqual(QQ_BOT_RESEARCH_MEMORY_DIR.name, "research_memory")


if __name__ == "__main__":
    unittest.main()
