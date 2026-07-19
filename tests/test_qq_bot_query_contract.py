from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qq_bot.agent_query import ConversationContext
from qq_bot.coverage_validator import validate_coverage
from qq_bot.entity_resolver import EntityCandidate, EntityResolver
from qq_bot.query_contract import build_query_contract, query_unit_to_structured_query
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


class QueryContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        master = root / "master.csv"
        SecurityMaster(
            [
                _record("000977", "浪潮信息"),
                _record("603019", "中科曙光"),
                _record("600303", "曙光股份"),
                _record("002192", "融捷股份"),
                _record("300750", "宁德时代"),
                _record("300532", "今天国际"),
                _record("688353", "华盛锂电"),
                _record("300059", "东方财富"),
                _record("688318", "财富趋势"),
                _record("600630", "龙头股份"),
            ]
        ).save(master, root / "status.json")
        stock_resolver = EntityResolver.from_paths(master)
        sector_entries = [
            (
                EntityCandidate("sector", "锂电池", "锂电池", 1.0, "canonical"),
                ["锂电", "锂电池", "锂电板块"],
            ),
            (
                EntityCandidate("sector", "半导体", "半导体", 1.0, "canonical"),
                ["半导体", "芯片", "半导体板块"],
            ),
            (
                EntityCandidate("sector", "医药", "医药", 1.0, "canonical"),
                ["医药", "医药板块"],
            ),
        ]
        self.resolver = EntityResolver([*stock_resolver._entries, *sector_entries])
        self.addCleanup(self.tmp.cleanup)

    def test_mixed_sector_and_stock_become_two_query_units(self) -> None:
        contract = build_query_contract(
            "锂电板块怎么样，融捷股份能买吗？",
            resolver=self.resolver,
        )

        self.assertEqual(len(contract.query_units), 2)
        sector, stock = contract.query_units
        self.assertEqual((sector.subject.type, sector.subject.name), ("sector", "锂电池"))
        self.assertIn("sector_outlook", sector.intents)
        self.assertEqual((stock.subject.type, stock.subject.code), ("stock", "002192"))
        self.assertIn("buyability", stock.intents)
        self.assertIn("risk", stock.intents)

    def test_punctuation_and_whitespace_do_not_change_core_contract(self) -> None:
        variants = (
            "锂电板块怎么样，融捷股份能买吗？",
            "锂电板块怎么样 融捷股份能买吗",
            "锂电板块怎么样\n融捷股份能买吗",
            " 锂电板块怎么样； 融捷股份能买吗 ",
        )

        signatures = []
        for text in variants:
            contract = build_query_contract(text, resolver=self.resolver)
            signatures.append(
                [
                    (
                        unit.subject.type,
                        unit.subject.code or unit.subject.name,
                        tuple(unit.intents),
                    )
                    for unit in contract.query_units
                ]
            )

        self.assertTrue(all(signature == signatures[0] for signature in signatures[1:]))

    def test_name_and_code_produce_equivalent_stock_task(self) -> None:
        by_name = build_query_contract("浪潮信息怎么样", resolver=self.resolver)
        by_code = build_query_contract("000977怎么样", resolver=self.resolver)

        self.assertEqual(len(by_name.query_units), 1)
        self.assertEqual(len(by_code.query_units), 1)
        self.assertEqual(by_name.query_units[0].subject.code, "000977")
        self.assertEqual(by_code.query_units[0].subject.code, "000977")
        self.assertEqual(by_name.query_units[0].intents, by_code.query_units[0].intents)
        query = query_unit_to_structured_query(by_name.query_units[0])
        self.assertIn("market_status", query["required_tools"])
        self.assertIn("market_sentiment", query["required_tools"])

    def test_stock_comparison_is_one_explicit_comparison_task(self) -> None:
        contract = build_query_contract(
            "浪潮信息和中科曙光哪个更强",
            resolver=self.resolver,
        )

        self.assertEqual(len(contract.query_units), 1)
        unit = contract.query_units[0]
        self.assertIn("comparison", unit.intents)
        self.assertEqual([subject.code for subject in unit.comparison_subjects], ["000977", "603019"])
        query = query_unit_to_structured_query(unit)
        self.assertEqual(query["intent"], "compare")
        self.assertEqual(query["target"], "000977,603019")

    def test_temporal_and_sector_words_do_not_create_stock_units(self) -> None:
        cases = {
            "今天医药为什么上涨": [("sector", "医药")],
            "今天锂电怎么看": [("sector", "锂电池")],
        }

        for message, expected in cases.items():
            with self.subTest(message=message):
                contract = build_query_contract(message, resolver=self.resolver)
                self.assertEqual(
                    [
                        (unit.subject.type, unit.subject.canonical_id)
                        for unit in contract.query_units
                    ],
                    expected,
                )

    def test_full_stock_name_does_not_emit_nested_other_stock(self) -> None:
        comparison = build_query_contract(
            "浪潮信息和中科曙光哪个更强",
            resolver=self.resolver,
        )
        wealth = build_query_contract("东方财富怎么样", resolver=self.resolver)

        self.assertEqual(
            [subject.code for subject in comparison.query_units[0].comparison_subjects],
            ["000977", "603019"],
        )
        self.assertEqual(len(wealth.query_units), 1)
        self.assertEqual(wealth.query_units[0].subject.code, "300059")

    def test_follow_up_risk_and_invalidation_requirements_are_preserved(self) -> None:
        contract = build_query_contract(
            "浪潮信息能买吗，风险是什么，什么条件失效",
            resolver=self.resolver,
        )

        self.assertEqual(len(contract.query_units), 1)
        unit = contract.query_units[0]
        self.assertIn("buyability", unit.intents)
        self.assertIn("risk", unit.intents)
        self.assertIn("invalidation", unit.intents)
        self.assertIn("invalidation", unit.answer_requirements)
        self.assertIn("什么条件失效", unit.question_text)

    def test_sector_leader_and_buyability_remain_one_sector_query(self) -> None:
        variants = (
            "半导体板块龙头是谁，目前可以买了吗",
            "半导体龙头是谁 现在可以买吗",
            "半导体板块的核心股有哪些？现阶段能否买？",
        )
        for message in variants:
            with self.subTest(message=message):
                contract = build_query_contract(message, resolver=self.resolver)
                self.assertEqual(len(contract.query_units), 1)
                unit = contract.query_units[0]
                self.assertEqual(
                    (unit.subject.type, unit.subject.canonical_id),
                    ("sector", "半导体"),
                )
                self.assertTrue(
                    {"leader_identification", "buyability", "risk"}.issubset(
                        unit.answer_requirements
                    )
                )
                query = query_unit_to_structured_query(unit)
                self.assertIn("leader_identification", query["requested_intents"])
                self.assertIn("buyability", query["requested_intents"])
                self.assertEqual(
                    query["required_tools"],
                    [
                        "data_trust",
                        "sector_topic",
                        "sector_realtime_snapshot",
                        "sector_flow",
                        "market_status",
                        "market_sentiment",
                    ],
                )
                self.assertEqual(query["optional_tools"], ["sector_news_context"])

    def test_full_stock_name_with_role_word_still_resolves_exactly(self) -> None:
        contract = build_query_contract("龙头股份怎么样", resolver=self.resolver)

        self.assertEqual(len(contract.query_units), 1)
        self.assertEqual(contract.query_units[0].subject.code, "600630")

    def test_conditional_comparison_is_one_related_query_unit(self) -> None:
        contract = build_query_contract(
            "如果半导体回调，浪潮信息和中科曙光谁更抗跌",
            resolver=self.resolver,
        )

        self.assertEqual(len(contract.query_units), 1)
        unit = contract.query_units[0]
        self.assertEqual(unit.relation, "conditional_comparison")
        self.assertEqual(unit.condition_text, "如果半导体回调")
        self.assertEqual([subject.code for subject in unit.comparison_subjects], ["000977", "603019"])
        self.assertIn("comparison", unit.answer_requirements)

    def test_market_sector_stock_and_capital_follow_up_are_all_preserved(self) -> None:
        contract = build_query_contract(
            "先看看大盘，再看看半导体和浪潮信息，另外资金有没有撤退？",
            resolver=self.resolver,
        )

        self.assertEqual(len(contract.query_units), 3)
        self.assertEqual([unit.subject.type for unit in contract.query_units], ["market", "sector", "stock"])
        self.assertIn("market_outlook", contract.query_units[0].intents)
        self.assertIn("sector_outlook", contract.query_units[1].intents)
        self.assertIn("capital_flow", contract.query_units[2].intents)

    def test_unknown_subject_does_not_remove_known_subject(self) -> None:
        contract = build_query_contract(
            "浪潮信息怎么样，火星科技怎么样",
            resolver=self.resolver,
        )

        self.assertEqual(contract.query_units[0].subject.code, "000977")
        self.assertEqual(contract.query_units[-1].status, "clarification_required")
        self.assertIn("火星科技", contract.unresolved_spans)

    def test_pronoun_follow_up_reuses_only_same_actor_context(self) -> None:
        context = ConversationContext()
        actor_a = ("group", 1001, "actor-a")
        actor_b = ("group", 1001, "actor-b")
        first = build_query_contract(
            "浪潮信息怎么样",
            resolver=self.resolver,
            context=context,
            context_key=actor_a,
        )
        follow_up = build_query_contract(
            "它的资金有没有撤退",
            resolver=self.resolver,
            context=context,
            context_key=actor_a,
        )
        other_user = build_query_contract(
            "它的资金有没有撤退",
            resolver=self.resolver,
            context=context,
            context_key=actor_b,
        )

        self.assertEqual(first.query_units[0].subject.code, "000977")
        self.assertEqual(follow_up.query_units[0].subject.code, "000977")
        self.assertIn("capital_flow", follow_up.query_units[0].intents)
        self.assertEqual(other_user.query_units[0].status, "clarification_required")

    def test_coverage_validator_rejects_silent_omission(self) -> None:
        contract = build_query_contract(
            "锂电板块怎么样，融捷股份能买吗？",
            resolver=self.resolver,
        )
        incomplete = validate_coverage(
            contract,
            {contract.query_units[0].id: "answered"},
        )
        complete = validate_coverage(
            contract,
            {
                contract.query_units[0].id: "answered",
                contract.query_units[1].id: "degraded",
            },
        )

        self.assertFalse(incomplete.valid)
        self.assertEqual(incomplete.missing_unit_ids, (contract.query_units[1].id,))
        self.assertTrue(complete.valid)
        self.assertEqual(complete.covered_count, 2)

    def test_coverage_validator_rejects_answered_status_with_missing_intents(self) -> None:
        contract = build_query_contract(
            "浪潮信息能买吗，风险是什么，什么条件失效",
            resolver=self.resolver,
        )
        unit = contract.query_units[0]

        result = validate_coverage(
            contract,
            {
                unit.id: {
                    "status": "answered",
                    "subject_id": "000977",
                    "answered_intents": ["overview"],
                    "evidence_ids": ["ev-1"],
                    "text": "有内容，但没有回答风险和失效条件。",
                }
            },
        )

        self.assertFalse(result.valid)
        self.assertIn(f"{unit.id}:risk", result.missing_requirement_ids)
        self.assertIn(f"{unit.id}:invalidation", result.missing_requirement_ids)


if __name__ == "__main__":
    unittest.main()
