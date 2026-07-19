from __future__ import annotations

from pathlib import Path
import unittest

from scripts.audit_repository_cleanup import classify_candidate


class RepositoryCleanupAuditTest(unittest.TestCase):
    def test_referenced_source_is_never_marked_delete(self) -> None:
        result = classify_candidate(
            Path("qq_bot/legacy.py"),
            references=["qq_bot/message_handler.py"],
            replacement="qq_bot/research_orchestrator.py",
        )

        self.assertEqual(result["decision"], "keep")

    def test_unreferenced_reproducible_generated_file_is_review_not_automatic_delete(self) -> None:
        result = classify_candidate(
            Path("output/tmp/example.png"),
            references=[],
            replacement="reproducible",
        )

        self.assertEqual(result["decision"], "review")

    def test_credentials_and_runtime_data_are_always_protected(self) -> None:
        for path in (
            Path("config/qq_bot.env"),
            Path("qq_bot/data/audit/qq_bot_audit.jsonl"),
            Path("qq_bot/data/snapshots/sector/example.json"),
            Path("repos/akquant/README.md"),
        ):
            with self.subTest(path=str(path)):
                result = classify_candidate(path, references=[], replacement="")
                self.assertEqual(result["decision"], "keep")


if __name__ == "__main__":
    unittest.main()
