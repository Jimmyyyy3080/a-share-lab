from __future__ import annotations

import json
import subprocess
import sys
import unittest


class QQBotRealtimeValidationTest(unittest.TestCase):
    def test_validate_realtime_source_propagates_degraded_component_status(self) -> None:
        from qq_bot.realtime_validation import validate_realtime_source

        class FakeAdapter:
            def __init__(self, degraded_component: str) -> None:
                self.degraded_component = degraded_component

            def quote(self, codes: list[str]) -> dict:
                return {
                    "status": "degraded" if self.degraded_component == "quote" else "ok",
                    "source": "a-stock-data",
                    "quotes": {},
                }

            def sectors(self) -> dict:
                return {
                    "status": "degraded" if self.degraded_component == "sector" else "ok",
                    "source": "a-stock-data",
                    "sectors": [],
                }

        for component in ("quote", "sector"):
            with self.subTest(component=component):
                result = validate_realtime_source(adapter=FakeAdapter(component))

                self.assertEqual(result["status"], "degraded")

    def test_validate_realtime_source_reports_quote_sector_and_stale_details(self) -> None:
        from qq_bot.realtime_validation import validate_realtime_source

        class FakeAdapter:
            def quote(self, codes: list[str]) -> dict:
                return {
                    "status": "ok",
                    "source": "a-stock-data",
                    "quotes": {
                        "300390": {
                            "code": "300390",
                            "latest_quote_time": "2026-06-26 10:00:00",
                            "source": "a-stock-data",
                            "stale": False,
                        }
                    },
                }

            def sectors(self) -> dict:
                return {
                    "status": "stale",
                    "source": "a-stock-data",
                    "sectors": [
                        {
                            "name": "锂电池",
                            "latest_quote_time": "2026-06-26 09:30:00",
                            "source": "a-stock-data",
                            "stale": True,
                        }
                    ],
                    "reason": "实时板块时间滞后。",
                }

        result = validate_realtime_source(codes=["300390"], adapter=FakeAdapter())

        self.assertEqual(result["source"], "a-stock-data")
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["quote_status"], "ok")
        self.assertEqual(result["sector_status"], "stale")
        self.assertFalse(result["quote_stale"])
        self.assertTrue(result["sector_stale"])
        self.assertIn("实时板块时间滞后", result["reason"])

    def test_realtime_check_cli_outputs_json_without_network_when_source_disabled(self) -> None:
        run = subprocess.run(
            [sys.executable, "scripts/qq_bot_realtime_check.py", "--json", "--code", "300390"],
            text=True,
            capture_output=True,
            check=False,
        )

        self.assertIn(run.returncode, {0, 1, 2})
        payload = json.loads(run.stdout)
        self.assertIn("status", payload)
        self.assertIn("source", payload)
        self.assertNotIn("token", run.stdout.lower())


if __name__ == "__main__":
    unittest.main()
