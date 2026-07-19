from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qq_bot.config import DISCLAIMER
from qq_bot.entity_resolver import EntityCandidate, EntityResolver
from qq_bot.query_contract import build_query_contract
from qq_bot.query_executor import build_contract_reply
from qq_bot.security_master import SecurityMaster, SecurityRecord


def _record(code: str, name: str) -> SecurityRecord:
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
        aliases=(),
        former_codes=(),
        source="fixture",
        source_updated_at="2026-07-13T18:00:00+08:00",
        quality_flags=(),
    )


class QueryExecutorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        master = root / "master.csv"
        SecurityMaster([_record("002192", "融捷股份")]).save(master, root / "status.json")
        stocks = EntityResolver.from_paths(master)
        self.resolver = EntityResolver(
            [
                *stocks._entries,
                (
                    EntityCandidate("sector", "锂电池", "锂电池", 1.0, "canonical"),
                    ["锂电", "锂电板块", "锂电池"],
                ),
            ]
        )
        self.addCleanup(self.tmp.cleanup)

    def test_every_query_unit_is_executed_and_disclaimer_appears_once(self) -> None:
        contract = build_query_contract(
            "锂电板块怎么样，融捷股份能买吗？",
            resolver=self.resolver,
        )
        calls: list[str] = []

        def reply_builder(query: dict, **_: object) -> str:
            calls.append(query["query_unit_id"])
            return f"研究结果 {query['query_unit_id']}\n{DISCLAIMER}"

        result = build_contract_reply(contract, reply_builder=reply_builder)

        self.assertEqual(calls, ["q1", "q2"])
        self.assertTrue(result.coverage.valid)
        self.assertEqual(result.outcomes, {"q1": "answered", "q2": "answered"})
        self.assertIn("【问题1：锂电池】", result.text)
        self.assertIn("【问题2：融捷股份】", result.text)
        self.assertEqual(result.text.count(DISCLAIMER), 1)

    def test_one_failed_unit_degrades_without_hiding_other_answers(self) -> None:
        contract = build_query_contract(
            "锂电板块怎么样，融捷股份能买吗？",
            resolver=self.resolver,
        )

        def reply_builder(query: dict, **_: object) -> str:
            if query["query_unit_id"] == "q2":
                raise TimeoutError("fixture timeout")
            return "锂电池证据已返回"

        result = build_contract_reply(contract, reply_builder=reply_builder)

        self.assertTrue(result.coverage.valid)
        self.assertEqual(result.outcomes["q1"], "answered")
        self.assertEqual(result.outcomes["q2"], "degraded")
        self.assertIn("锂电池证据已返回", result.text)
        self.assertIn("本次研究超时", result.text)

    def test_router_recognizes_mixed_query_instead_of_help(self) -> None:
        from qq_bot.message_handler import parse_intent

        intent = parse_intent(
            "锂电板块怎么样 融捷股份能买吗",
            resolver=self.resolver,
        )

        self.assertEqual(intent["type"], "research")
        self.assertEqual(len(intent["query_contract"]["query_units"]), 2)

    def test_router_recognizes_single_sector_role_and_buyability_query(self) -> None:
        from qq_bot.message_handler import parse_intent

        intent = parse_intent("半导体板块龙头是谁，目前可以买了吗")

        self.assertEqual(intent["type"], "research")
        units = intent["query_contract"]["query_units"]
        self.assertEqual(len(units), 1)
        self.assertEqual(units[0]["subject"]["type"], "sector")
        self.assertEqual(units[0]["subject"]["name"], "半导体")
        self.assertIn("leader_identification", units[0]["intents"])
        self.assertIn("buyability", units[0]["intents"])

    def test_structured_answer_cannot_claim_coverage_for_unanswered_intents(self) -> None:
        contract = build_query_contract(
            "融捷股份能买吗，风险是什么，什么条件失效",
            resolver=self.resolver,
        )

        def reply_builder(query: dict, **_: object) -> dict[str, object]:
            return {
                "text": "融捷股份有波动。",
                "status": "answered",
                "subject_id": query["target"],
                "answered_intents": ["overview"],
                "evidence_ids": ["ev-1"],
            }

        result = build_contract_reply(contract, reply_builder=reply_builder)

        self.assertFalse(result.coverage.valid)
        self.assertIn("q1:risk", result.coverage.missing_requirement_ids)
        self.assertIn("q1:invalidation", result.coverage.missing_requirement_ids)

    def test_core_agent_builder_is_requested_to_return_semantic_coverage_metadata(self) -> None:
        contract = build_query_contract(
            "融捷股份能买吗，风险是什么，什么条件失效",
            resolver=self.resolver,
        )
        seen: list[bool] = []

        def core_builder(query: dict, **kwargs: object) -> dict[str, object]:
            seen.append(bool(kwargs.get("return_metadata")))
            return {
                "text": "已回答研究状态、风险和失效条件。",
                "status": "answered",
                "subject_id": query["target"],
                "answered_intents": list(query["answer_requirements"]),
                "evidence_ids": ["E1"],
            }

        core_builder.__module__ = "qq_bot.llm_summarizer"
        core_builder.__name__ = "build_agent_reply"
        result = build_contract_reply(contract, reply_builder=core_builder)

        self.assertEqual(seen, [True])
        self.assertTrue(result.coverage.valid)

    def test_shared_multi_sector_capital_question_is_rendered_as_one_comparison(self) -> None:
        resolver = EntityResolver(
            [
                (
                    EntityCandidate("sector", name, name, 1.0, "canonical"),
                    [name, f"{name}板块"],
                )
                for name in ("机器人", "军工", "创新药")
            ]
        )
        contract = build_query_contract(
            "机器人板块、军工和创新药今天资金往哪里走",
            resolver=resolver,
        )

        def reply_builder(query: dict, **_: object) -> dict[str, object]:
            name = query["entity"]["name"]
            return {
                "text": f"{name}资金数据暂不可用。",
                "status": "degraded",
                "answer_payload": {
                    "kind": "sector_capital",
                    "name": name,
                    "as_of": "2026-07-14",
                    "change_pct": -1.0,
                    "periods": {},
                },
            }

        result = build_contract_reply(contract, reply_builder=reply_builder)

        self.assertTrue(result.coverage.valid)
        self.assertIn("📊 多板块资金对比｜机器人、军工、创新药", result.text)
        self.assertNotIn("【问题1", result.text)
        self.assertEqual(result.text.count("【数据限制】"), 1)


if __name__ == "__main__":
    unittest.main()
