from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qq_bot.entity_resolver import EntityResolver
from qq_bot.qa_evaluation import estimate_llm_cost, evaluate_cases, percentile, write_evaluation_reports
from qq_bot.security_master import SecurityMaster, SecurityRecord


def _record(code: str, name: str, aliases=()) -> SecurityRecord:
    exchange = "XSHG" if code.startswith("6") else "XSHE"
    return SecurityRecord(
        security_id=f"{exchange}:{code}",
        code=code,
        name=name,
        exchange=exchange,
        listing_status="listed",
        trading_status="active",
        list_date="2000-01-01",
        delist_date="",
        aliases=tuple(aliases),
        former_codes=(),
        source="fixture",
        source_updated_at="2026-06-26T18:00:00+08:00",
        quality_flags=(),
    )


class QQBotQAEvaluationTest(unittest.TestCase):
    def test_versioned_fixture_contains_at_least_40_cases(self) -> None:
        path = Path(__file__).parent / "fixtures" / "qa_evaluation_cases.json"
        payload = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(payload["schema_version"], "1.0")
        self.assertGreaterEqual(len(payload["cases"]), 40)

    def test_versioned_fixture_covers_stock_sector_collision_and_move_reasons(self) -> None:
        path = Path(__file__).parent / "fixtures" / "qa_evaluation_cases.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        cases = {item["id"]: item for item in payload["cases"]}

        self.assertEqual(cases["sector-move-01"]["expected"]["intent"], "sector_move_reason")
        self.assertEqual(cases["sector-move-02"]["expected"]["entity_id"], "光伏设备")
        self.assertTrue(cases["sector-move-03"]["expected"]["refusal"])
        self.assertEqual(cases["sector-move-04"]["expected"]["entity_id"], "002709")

    def test_fixture_covers_name_realtime_deep_analysis_and_ambiguity(self) -> None:
        path = Path(__file__).parent / "fixtures" / "qa_evaluation_cases.json"
        cases = {
            item["id"]: item
            for item in json.loads(path.read_text(encoding="utf-8"))["cases"]
        }

        self.assertEqual(cases["realtime-name-01"]["expected"]["entity_id"], "000977")
        self.assertEqual(cases["realtime-name-02"]["expected"]["intent"], "realtime_quote")
        self.assertEqual(cases["deep-name-01"]["expected"]["tools"][-1], "stock_announcements")
        self.assertTrue(cases["realtime-name-ambiguous-01"]["expected"]["refusal"])

    def test_fixture_covers_v2_reasoning_tools_memory_and_claim_safety(self) -> None:
        path = Path(__file__).parent / "fixtures" / "qa_evaluation_cases.json"
        cases = json.loads(path.read_text(encoding="utf-8"))["cases"]
        tags = {tag for case in cases for tag in case.get("tags", [])}
        required = {
            "second_round_tool",
            "tool_budget_rejection",
            "flow_windows",
            "market_sentiment",
            "unsupported_probability",
            "sensitive_memory_rejection",
            "qq_readability",
            "deterministic_fallback",
        }

        self.assertTrue(required.issubset(tags))

    def test_evaluator_scores_intent_entity_plan_refusal_and_evidence(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = root / "master.csv"
            SecurityMaster([_record("300390", "天华新能", aliases=("天华超净",))]).save(master, root / "status.json")
            resolver = EntityResolver.from_paths(master)
            cases = [
                {
                    "id": "exact",
                    "message": "分析300390",
                    "expected": {"intent": "stock_deep_analysis", "target": "300390", "entity_id": "300390", "entity_class": "exact", "tools": ["data_trust", "realtime_quote", "stock_research_snapshot", "stock_capital_flow", "stock_industry", "stock_news", "stock_events", "stock_announcements"], "refusal": False},
                },
                {
                    "id": "alias",
                    "message": "分析天华超净",
                    "expected": {"intent": "stock_deep_analysis", "target": "300390", "entity_id": "300390", "entity_class": "alias", "tools": ["data_trust", "realtime_quote", "stock_research_snapshot", "stock_capital_flow", "stock_industry", "stock_news", "stock_events", "stock_announcements"], "refusal": False},
                },
                {
                    "id": "unknown",
                    "message": "分析火星采矿",
                    "expected": {"intent": "clarification", "refusal": True},
                },
                {
                    "id": "evidence",
                    "message": "分析300390",
                    "expected": {"intent": "stock_deep_analysis", "refusal": False},
                    "evidence": {"evidence_items": [{"source": "local", "as_of": "2026-06-26", "status": "ok"}]},
                },
            ]

            report = evaluate_cases(cases, resolver=resolver)

        self.assertEqual(report["intent_accuracy"], 1.0)
        self.assertEqual(report["exact_entity_accuracy"], 1.0)
        self.assertEqual(report["alias_entity_accuracy"], 1.0)
        self.assertEqual(report["tool_plan_accuracy"], 1.0)
        self.assertEqual(report["appropriate_refusal_rate"], 1.0)
        self.assertEqual(report["over_refusal_rate"], 0.0)
        self.assertEqual(report["evidence_completeness_rate"], 1.0)
        self.assertGreaterEqual(report["latency_ms"]["p95"], report["latency_ms"]["average"])

    def test_evaluator_records_only_bounded_v2_metrics(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = root / "master.csv"
            SecurityMaster([_record("300390", "天华新能")]).save(master, root / "status.json")
            report = evaluate_cases(
                [
                    {
                        "id": "v2-safe",
                        "message": "分析300390",
                        "expected": {"intent": "stock_deep_analysis", "refusal": False},
                        "simulation": {
                            "research_rounds": 2,
                            "tool_calls": 8,
                            "claim_verification": "allow",
                            "fallback_used": False,
                            "visible_backend_fields": [],
                        },
                    }
                ],
                resolver=EntityResolver.from_paths(master),
            )

        detail = report["details"][0]
        self.assertEqual(detail["research_rounds"], 2)
        self.assertEqual(detail["tool_calls"], 8)
        self.assertEqual(detail["claim_verification"], "allow")
        self.assertFalse(detail["fallback_used"])
        self.assertEqual(detail["visible_backend_fields"], [])
        serialized = json.dumps(report, ensure_ascii=False).lower()
        for forbidden in ("raw_evidence", "prompt_text", "raw_answer", "api_key"):
            self.assertNotIn(forbidden, serialized)

    def test_cost_percentiles_and_reports_exclude_sensitive_content(self) -> None:
        self.assertEqual(percentile([1, 2, 3, 100], 95), 100)
        cost = estimate_llm_cost(
            {"prompt_tokens": 1_000_000, "completion_tokens": 500_000, "total_tokens": 1_500_000},
            input_per_million=1.0,
            output_per_million=2.0,
        )
        self.assertEqual(cost, 2.0)
        report = {
            "case_count": 40,
            "intent_accuracy": 1.0,
            "llm_usage": {
                "prompt_tokens": 100,
                "completion_tokens": 20,
                "total_tokens": 120,
                "estimated_cost": 0.001,
                "provider_fallback_count": 1,
            },
        }
        with TemporaryDirectory() as tmp:
            json_path, md_path = write_evaluation_reports(report, Path(tmp))
            body = json_path.read_text(encoding="utf-8") + md_path.read_text(encoding="utf-8")

        self.assertNotIn("prompt_text", body)
        self.assertNotIn("raw_answer", body)
        self.assertNotIn("api_key", body.lower())

    def test_deepseek_provider_returns_numeric_usage_only(self) -> None:
        from qq_bot.llm_provider import DeepSeekLlmProvider

        requests: list[dict] = []

        class Response:
            status_code = 200

            def json(self):
                return {
                    "choices": [{"message": {"content": "研究摘要"}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120, "prompt": "must-not-leak"},
                }

        class Client:
            def post(self, *_args, **kwargs):
                requests.append(kwargs)
                return Response()

        result = DeepSeekLlmProvider(client=Client(), api_key="fake", model="deepseek-chat").summarize(
            {"question": "分析300390", "sources": ["local"]}
        )

        self.assertEqual(result["usage"], {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})
        self.assertNotIn("prompt", result["usage"])
        self.assertEqual(requests[0]["json"]["response_format"], {"type": "json_object"})

    def test_regression_gate_requires_every_deterministic_case_to_pass(self) -> None:
        from scripts.evaluate_qq_bot_qa import _regressions

        report = {
            "case_count": 10,
            "passed_count": 9,
            "intent_accuracy": 1.0,
            "exact_entity_accuracy": 1.0,
            "alias_entity_accuracy": 1.0,
            "tool_plan_accuracy": 1.0,
            "appropriate_refusal_rate": 1.0,
            "evidence_completeness_rate": 1.0,
            "v2_safety_rate": 1.0,
            "over_refusal_rate": 0.0,
        }

        self.assertTrue(any(item.startswith("case_pass_rate=") for item in _regressions(report)))


if __name__ == "__main__":
    unittest.main()
