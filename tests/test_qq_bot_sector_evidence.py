from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest


class FakeSectorAdapter:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def sectors(self) -> dict:
        return self.payload


class SectorDefinitionTest(unittest.TestCase):
    def test_loads_immutable_definition_and_safely_falls_back(self) -> None:
        from qq_bot.sector_evidence import SectorDefinition, load_sector_definition

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sector_aliases.json"
            path.write_text(
                json.dumps(
                    {
                        "sectors": [
                            {
                                "name": "医药",
                                "aliases": ["医药生物"],
                                "source_names": ["医药商业", "中药"],
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            definition = load_sector_definition(" 医药 ", path=path)

            self.assertEqual(
                definition,
                SectorDefinition("医药", aliases=("医药生物",), source_names=("医药商业", "中药")),
            )
            with self.assertRaises(FrozenInstanceError):
                definition.name = "中药"  # type: ignore[misc]

            self.assertEqual(load_sector_definition("未知", path=path), SectorDefinition("未知"))
            path.write_text("{bad json", encoding="utf-8")
            self.assertEqual(load_sector_definition("医药", path=path), SectorDefinition("医药"))
            self.assertEqual(
                load_sector_definition("医药", path=path.parent / "missing.json"),
                SectorDefinition("医药"),
            )


class SectorEvidenceTest(unittest.TestCase):
    NOW = datetime(2026, 6, 29, 10, 31)

    def test_exact_sector_match_preserves_structure(self) -> None:
        from qq_bot.sector_evidence import build_sector_realtime_snapshot

        adapter = FakeSectorAdapter(
            {
                "status": "ok",
                "source": "adapter-source",
                "sectors": [
                    {
                        "name": " 锂电池板块 ",
                        "change_pct": 3.2,
                        "up_count": 12,
                        "down_count": 3,
                        "flat_count": 1,
                        "breadth": 16,
                        "lead_names": ["宁德时代"],
                        "leader_change_pct": 5.4,
                        "latest_quote_time": "2026-06-29 10:30:00",
                        "source": "eastmoney",
                        "stale": False,
                    },
                    {"name": "锂电", "change_pct": 99.0, "up_count": 1},
                ],
            }
        )

        result = build_sector_realtime_snapshot(
            "锂电池", ["锂电池板块"], [], adapter, now=self.NOW
        )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["matched_names"], ["锂电池板块"])
        self.assertEqual((result["up_count"], result["down_count"], result["flat_count"]), (12, 3, 1))
        self.assertEqual(result["breadth"], 16)
        self.assertAlmostEqual(result["breadth_ratio"], 0.8)
        self.assertEqual(result["change_pct"], 3.2)
        self.assertEqual(result["leader_change_pct"], 5.4)
        self.assertEqual(result["leaders"], ["宁德时代"])
        self.assertEqual(result["latest_quote_time"], "2026-06-29 10:30:00")
        self.assertEqual(result["fetch_time"], "2026-06-29 10:31:00")
        self.assertEqual(result["sources"], ["eastmoney"])
        self.assertEqual(result["source"], "eastmoney")
        self.assertFalse(result["stale"])
        self.assertFalse(result["fallback"])
        self.assertEqual(result["quality_flags"], [])

    def test_medical_family_aggregates_only_known_source_names(self) -> None:
        from qq_bot.sector_evidence import build_sector_realtime_snapshot

        adapter = FakeSectorAdapter(
            {
                "status": "ok",
                "source": "a-stock-data/eastmoney-sector",
                "sectors": [
                    {
                        "name": "医药商业",
                        "change_pct": 2.0,
                        "up_count": 10,
                        "down_count": 4,
                        "flat_count": 1,
                        "breadth": 15,
                        "lead_names": ["第一医药", "共同龙头"],
                        "latest_quote_time": "2026-06-29 10:29:00",
                        "source": "eastmoney-a",
                    },
                    {
                        "name": "中药",
                        "change_pct": 1.0,
                        "up_count": 8,
                        "down_count": 3,
                        "flat_count": 0,
                        "breadth": 11,
                        "lead_names": ["共同龙头", "同仁堂"],
                        "latest_quote_time": "2026-06-29 10:30:00",
                        "source": "eastmoney-b",
                    },
                    {"name": "医疗器械", "change_pct": 50.0, "up_count": 99},
                ],
            }
        )

        result = build_sector_realtime_snapshot(
            canonical_name="医药",
            aliases=["医药生物"],
            source_names=["医药商业", "中药"],
            adapter=adapter,
            now=self.NOW,
        )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["matched_names"], ["医药商业", "中药"])
        self.assertEqual((result["up_count"], result["down_count"], result["flat_count"]), (18, 7, 1))
        self.assertEqual(result["breadth"], 26)
        self.assertAlmostEqual(result["breadth_ratio"], 18 / 25)
        self.assertAlmostEqual(result["change_pct"], (2.0 * 15 + 1.0 * 11) / 26)
        self.assertEqual(result["leaders"], ["第一医药", "共同龙头", "同仁堂"])
        self.assertEqual(result["latest_quote_time"], "2026-06-29 10:30:00")
        self.assertEqual(result["sources"], ["eastmoney-a", "eastmoney-b"])

    def test_exact_match_takes_precedence_over_family_components(self) -> None:
        from qq_bot.sector_evidence import build_sector_realtime_snapshot

        adapter = FakeSectorAdapter(
            {
                "status": "ok",
                "source": "eastmoney",
                "sectors": [
                    {
                        "name": "医药",
                        "change_pct": 3.0,
                        "up_count": 20,
                        "down_count": 5,
                        "flat_count": 1,
                        "breadth": 26,
                        "latest_quote_time": "2026-06-29 10:30:00",
                        "source": "eastmoney",
                    },
                    {
                        "name": "医药商业",
                        "change_pct": 2.0,
                        "up_count": 10,
                        "down_count": 4,
                        "flat_count": 1,
                        "breadth": 15,
                        "latest_quote_time": "2026-06-29 10:30:00",
                        "source": "eastmoney",
                    },
                    {
                        "name": "中药",
                        "change_pct": 1.0,
                        "up_count": 8,
                        "down_count": 3,
                        "flat_count": 0,
                        "breadth": 11,
                        "latest_quote_time": "2026-06-29 10:30:00",
                        "source": "eastmoney",
                    },
                ],
            }
        )

        result = build_sector_realtime_snapshot(
            "医药",
            ["医药生物"],
            ["医药商业", "中药"],
            adapter,
            now=self.NOW,
        )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["matched_names"], ["医药"])
        self.assertEqual((result["up_count"], result["down_count"], result["flat_count"]), (20, 5, 1))
        self.assertEqual(result["breadth"], 26)
        self.assertEqual(result["change_pct"], 3.0)

    def test_missing_counts_use_unweighted_change_without_fabrication(self) -> None:
        from qq_bot.sector_evidence import build_sector_realtime_snapshot

        result = build_sector_realtime_snapshot(
            "医药",
            [],
            ["医药商业", "中药"],
            FakeSectorAdapter(
                {
                    "status": "ok",
                    "source": "eastmoney",
                    "sectors": [
                        {"name": "医药商业", "change_pct": 2.0},
                        {"name": "中药", "change_pct": 1.0},
                    ],
                }
            ),
            now=self.NOW,
        )

        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["change_pct"], 1.5)
        self.assertIsNone(result["up_count"])
        self.assertIsNone(result["down_count"])
        self.assertIsNone(result["flat_count"])
        self.assertIsNone(result["breadth"])
        self.assertIsNone(result["breadth_ratio"])
        self.assertIn("unweighted_change", result["quality_flags"])
        self.assertIn("missing_counts", result["quality_flags"])

    def test_partial_counts_are_summed_but_not_treated_as_total_breadth(self) -> None:
        from qq_bot.sector_evidence import build_sector_realtime_snapshot

        result = build_sector_realtime_snapshot(
            "医药",
            [],
            ["医药商业"],
            FakeSectorAdapter(
                {
                    "status": "ok",
                    "source": "eastmoney",
                    "sectors": [{"name": "医药商业", "change_pct": 2.0, "up_count": 4}],
                }
            ),
            now=self.NOW,
        )

        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["up_count"], 4)
        self.assertIsNone(result["down_count"])
        self.assertIsNone(result["breadth"])
        self.assertIsNone(result["breadth_ratio"])
        self.assertIn("partial_counts", result["quality_flags"])
        self.assertIn("unweighted_change", result["quality_flags"])

    def test_source_statuses_and_fallback_are_explicit(self) -> None:
        from qq_bot.sector_evidence import build_sector_realtime_snapshot

        failed = build_sector_realtime_snapshot(
            "医药",
            [],
            [],
            FakeSectorAdapter({"status": "failed", "source": "remote", "reason": "timeout"}),
            now=self.NOW,
        )
        empty = build_sector_realtime_snapshot(
            "医药", [], [], FakeSectorAdapter({"status": "empty", "source": "remote", "sectors": []}), now=self.NOW
        )
        stale = build_sector_realtime_snapshot(
            "医药",
            [],
            [],
            FakeSectorAdapter(
                {
                    "status": "stale",
                    "source": "a-stock-data/local-sector-cache",
                    "sectors": [
                        {
                            "name": "医药",
                            "change_pct": 1.0,
                            "latest_quote_time": "2026-06-29 09:30:00",
                            "source": "a-stock-data/local-sector-cache",
                            "stale": True,
                        }
                    ],
                }
            ),
            now=self.NOW,
        )

        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["reason"], "timeout")
        self.assertEqual(empty["status"], "empty")
        self.assertEqual(stale["status"], "stale")
        self.assertTrue(stale["stale"])
        self.assertTrue(stale["fallback"])
        self.assertIn("fallback_source", stale["quality_flags"])
        self.assertEqual(stale["sources"], ["a-stock-data/local-sector-cache"])

    def test_degraded_source_cannot_become_ok(self) -> None:
        from qq_bot.sector_evidence import build_sector_realtime_snapshot

        result = build_sector_realtime_snapshot(
            "医药",
            [],
            [],
            FakeSectorAdapter(
                {
                    "status": "degraded",
                    "source": "eastmoney",
                    "sectors": [
                        {
                            "name": "医药",
                            "change_pct": 2.0,
                            "up_count": 10,
                            "down_count": 4,
                            "flat_count": 1,
                            "breadth": 15,
                            "latest_quote_time": "2026-06-29 10:30:00",
                            "source": "eastmoney",
                        }
                    ],
                }
            ),
            now=self.NOW,
        )

        self.assertEqual(result["status"], "degraded")
        self.assertIn("source_degraded", result["quality_flags"])

    def test_unknown_source_status_cannot_become_ok(self) -> None:
        from qq_bot.sector_evidence import build_sector_realtime_snapshot

        result = build_sector_realtime_snapshot(
            "医药",
            [],
            [],
            FakeSectorAdapter(
                {
                    "status": "mystery",
                    "source": "eastmoney",
                    "sectors": [
                        {
                            "name": "医药",
                            "change_pct": 2.0,
                            "up_count": 10,
                            "down_count": 4,
                            "flat_count": 1,
                            "breadth": 15,
                            "latest_quote_time": "2026-06-29 10:30:00",
                            "source": "eastmoney",
                        }
                    ],
                }
            ),
            now=self.NOW,
        )

        self.assertEqual(result["status"], "degraded")
        self.assertIn("unknown_source_status", result["quality_flags"])

    def test_non_finite_values_are_missing_with_explicit_quality(self) -> None:
        from qq_bot.sector_evidence import build_sector_realtime_snapshot

        try:
            result = build_sector_realtime_snapshot(
                "医药",
                [],
                [],
                FakeSectorAdapter(
                    {
                        "status": "ok",
                        "source": "eastmoney",
                        "sectors": [
                            {
                                "name": "医药",
                                "change_pct": float("nan"),
                                "up_count": float("inf"),
                                "down_count": float("-inf"),
                                "flat_count": "Infinity",
                                "breadth": "NaN",
                                "leader_change_pct": "-Infinity",
                                "latest_quote_time": "2026-06-29 10:30:00",
                                "source": "eastmoney",
                            }
                        ],
                    }
                ),
                now=self.NOW,
            )
        except OverflowError as exc:
            self.fail(f"non-finite value raised OverflowError: {exc}")

        self.assertEqual(result["status"], "degraded")
        self.assertIsNone(result["change_pct"])
        self.assertIsNone(result["up_count"])
        self.assertIsNone(result["down_count"])
        self.assertIsNone(result["flat_count"])
        self.assertIsNone(result["breadth"])
        self.assertIsNone(result["leader_change_pct"])
        self.assertIn("invalid_numeric", result["quality_flags"])
        self.assertIn("missing_counts", result["quality_flags"])
        self.assertIn("missing_change", result["quality_flags"])

    def test_missing_quote_time_preserves_empty_market_time_and_fetch_time(self) -> None:
        from qq_bot.sector_evidence import build_sector_realtime_snapshot

        result = build_sector_realtime_snapshot(
            "医药",
            [],
            [],
            FakeSectorAdapter(
                {
                    "status": "ok",
                    "source": "eastmoney",
                    "sectors": [
                        {
                            "name": "医药",
                            "change_pct": 2.0,
                            "up_count": 10,
                            "down_count": 4,
                            "flat_count": 1,
                            "breadth": 15,
                            "latest_quote_time": "",
                            "fetch_time": "2026-06-29 10:29:30",
                            "source": "eastmoney",
                        }
                    ],
                }
            ),
            now=self.NOW,
        )

        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["latest_quote_time"], "")
        self.assertEqual(result["fetch_time"], "2026-06-29 10:31:00")
        self.assertIn("missing_quote_time", result["quality_flags"])

    def test_malformed_sector_collections_fail_while_empty_list_is_empty(self) -> None:
        from qq_bot.sector_evidence import build_sector_realtime_snapshot

        for malformed in ({"name": "医药"}, "医药", None):
            with self.subTest(malformed=malformed):
                result = build_sector_realtime_snapshot(
                    "医药",
                    [],
                    [],
                    FakeSectorAdapter({"status": "ok", "source": "eastmoney", "sectors": malformed}),
                    now=self.NOW,
                )
                self.assertEqual(result["status"], "failed")
                self.assertIn("invalid_source_payload", result["quality_flags"])

        empty = build_sector_realtime_snapshot(
            "医药",
            [],
            [],
            FakeSectorAdapter({"status": "ok", "source": "eastmoney", "sectors": []}),
            now=self.NOW,
        )
        self.assertEqual(empty["status"], "empty")

    def test_unknown_sector_and_no_match_return_empty(self) -> None:
        from qq_bot.sector_evidence import build_sector_realtime_snapshot

        result = build_sector_realtime_snapshot(
            "不存在",
            [],
            [],
            FakeSectorAdapter(
                {"status": "ok", "source": "eastmoney", "sectors": [{"name": "医药", "up_count": 3}]}
            ),
            now=self.NOW,
        )

        self.assertEqual(result["status"], "empty")
        self.assertEqual(result["matched_names"], [])
        self.assertIn("no_match", result["quality_flags"])
        self.assertIsNone(result["up_count"])
        self.assertIsNone(result["change_pct"])


if __name__ == "__main__":
    unittest.main()
