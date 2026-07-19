from __future__ import annotations

import unittest

from qq_bot.coverage_validator import validate_coverage
from qq_bot.entity_resolver import EntityCandidate, EntityResolver
from qq_bot.query_contract import build_query_contract


def _resolver() -> EntityResolver:
    stock_rows = (
        ("000977", "浪潮信息", ("浪潮",)),
        ("603019", "中科曙光", ("中科曙光",)),
        ("600303", "曙光股份", ("曙光",)),
        ("002192", "融捷股份", ("融捷",)),
        ("300750", "宁德时代", ("宁德",)),
        ("300390", "天华新能", ("天华超净",)),
        ("300532", "今天国际", ()),
        ("300059", "东方财富", ()),
        ("300803", "指南针", ()),
        ("600630", "龙头股份", ("龙头",)),
    )
    sector_rows = (
        ("锂电池", ("锂电", "锂电板块")),
        ("半导体", ("芯片",)),
        ("医药", ("医药板块",)),
        ("机器人", ("机器人板块",)),
        ("军工", ("国防军工",)),
        ("创新药", ("创新药板块",)),
    )
    entries: list[tuple[EntityCandidate, tuple[str, ...]]] = []
    for code, name, aliases in stock_rows:
        entries.append(
            (
                EntityCandidate("stock", code, name, 1.0, "canonical"),
                (code, name, *aliases),
            )
        )
    for name, aliases in sector_rows:
        entries.append(
            (
                EntityCandidate("sector", name, name, 1.0, "canonical"),
                (name, *aliases),
            )
        )
    return EntityResolver(entries)


class UniversalQueryMatrixTest(unittest.TestCase):
    def setUp(self) -> None:
        self.resolver = _resolver()

    def _subjects(self, message: str) -> list[tuple[str, str]]:
        contract = build_query_contract(message, resolver=self.resolver)
        return [
            (unit.subject.type, unit.subject.canonical_id)
            for unit in contract.query_units
        ]

    def test_code_name_and_explicit_alias_forms_resolve_to_same_stock(self) -> None:
        forms = {
            "000977怎么样": "000977",
            "浪潮信息怎么样": "000977",
            "浪潮怎么样": "000977",
            "300390怎么样": "300390",
            "天华新能怎么样": "300390",
            "天华超净怎么样": "300390",
        }
        for message, code in forms.items():
            with self.subTest(message=message):
                self.assertEqual(self._subjects(message), [("stock", code)])

    def test_temporal_prefixes_and_nested_names_never_add_extra_stocks(self) -> None:
        cases = {
            "今天医药为什么上涨": [("sector", "医药")],
            "今天锂电怎么看": [("sector", "锂电池")],
            "今天国际怎么样": [("stock", "300532")],
            "中科曙光怎么样": [("stock", "603019")],
            "东方财富怎么样": [("stock", "300059")],
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                self.assertEqual(self._subjects(message), expected)

    def test_punctuation_variants_preserve_every_follow_up_requirement(self) -> None:
        messages = (
            "浪潮信息怎么样，风险是什么，什么条件失效",
            "浪潮信息怎么样？风险是什么？什么条件失效？",
            "浪潮信息怎么样;风险是什么;什么条件失效",
        )
        for message in messages:
            with self.subTest(message=message):
                contract = build_query_contract(message, resolver=self.resolver)
                self.assertEqual(len(contract.query_units), 1)
                unit = contract.query_units[0]
                self.assertEqual(unit.subject.canonical_id, "000977")
                self.assertTrue({"overview", "risk", "invalidation"}.issubset(unit.answer_requirements))

    def test_two_and_three_subject_comparisons_keep_subject_order(self) -> None:
        cases = {
            "浪潮信息和中科曙光哪个更强": ["000977", "603019"],
            "浪潮信息、中科曙光和融捷股份谁更抗跌": ["000977", "603019", "002192"],
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                contract = build_query_contract(message, resolver=self.resolver)
                self.assertEqual(len(contract.query_units), 1)
                unit = contract.query_units[0]
                self.assertEqual(unit.relation, "comparison")
                self.assertEqual(
                    [subject.canonical_id for subject in unit.comparison_subjects],
                    expected,
                )

    def test_conditional_comparison_keeps_condition_and_all_subjects(self) -> None:
        contract = build_query_contract(
            "如果半导体回调，浪潮信息和中科曙光谁更抗跌",
            resolver=self.resolver,
        )
        self.assertEqual(len(contract.query_units), 1)
        unit = contract.query_units[0]
        self.assertEqual(unit.relation, "conditional_comparison")
        self.assertEqual(unit.condition_text, "如果半导体回调")
        self.assertEqual(
            [subject.canonical_id for subject in unit.comparison_subjects],
            ["000977", "603019"],
        )

    def test_multi_subject_shared_capital_question_applies_requirement_to_every_subject(self) -> None:
        contract = build_query_contract(
            "机器人板块、军工和创新药今天资金往哪里走",
            resolver=self.resolver,
        )
        self.assertEqual(
            [unit.subject.canonical_id for unit in contract.query_units],
            ["机器人", "军工", "创新药"],
        )
        for unit in contract.query_units:
            self.assertIn("capital_flow", unit.answer_requirements)
            self.assertIn("sector_flow", unit.required_evidence)

    def test_mixed_sector_and_stock_questions_remain_independently_coverable(self) -> None:
        contract = build_query_contract(
            "锂电板块怎么样，融捷股份能买吗",
            resolver=self.resolver,
        )
        self.assertEqual(
            [(unit.subject.type, unit.subject.canonical_id) for unit in contract.query_units],
            [("sector", "锂电池"), ("stock", "002192")],
        )
        self.assertIn("sector_outlook", contract.query_units[0].answer_requirements)
        self.assertTrue(
            {"buyability", "risk"}.issubset(contract.query_units[1].answer_requirements)
        )
        self.assertEqual(contract.coverage_required, ["q1", "q2"])

    def test_role_nouns_are_predicates_not_stock_subjects(self) -> None:
        role_terms = ("龙头", "前排", "核心", "代表股")
        for role in role_terms:
            message = f"半导体板块{role}是谁，目前可以买了吗"
            with self.subTest(message=message):
                contract = build_query_contract(message, resolver=self.resolver)
                self.assertEqual(
                    [
                        (unit.subject.type, unit.subject.canonical_id)
                        for unit in contract.query_units
                    ],
                    [("sector", "半导体")],
                )
                self.assertTrue(
                    {"leader_identification", "buyability", "risk"}.issubset(
                        contract.query_units[0].answer_requirements
                    )
                )

        exact = build_query_contract("龙头股份怎么样", resolver=self.resolver)
        self.assertEqual(
            [(unit.subject.type, unit.subject.canonical_id) for unit in exact.query_units],
            [("stock", "600630")],
        )

    def test_unknown_entities_and_semantically_incomplete_answers_cannot_pass_coverage(self) -> None:
        unknown = build_query_contract("火星采矿怎么样", resolver=self.resolver)
        self.assertEqual(len(unknown.query_units), 1)
        self.assertEqual(unknown.query_units[0].status, "clarification_required")

        contract = build_query_contract(
            "浪潮信息怎么样，风险是什么，什么条件失效",
            resolver=self.resolver,
        )
        validation = validate_coverage(
            contract,
            {
                "q1": {
                    "status": "answered",
                    "subject_id": "000977",
                    "answered_intents": ["overview"],
                    "evidence_ids": ["ev-1"],
                    "text": "只回答了概况。",
                }
            },
        )
        self.assertFalse(validation.valid)
        self.assertIn("q1:risk", validation.missing_requirement_ids)
        self.assertIn("q1:invalidation", validation.missing_requirement_ids)

    def test_default_board_catalog_disambiguates_coordinated_sector_names(self) -> None:
        contract = build_query_contract(
            "机器人板块、军工和创新药今天资金往哪里走",
            resolver=EntityResolver.from_default_paths(),
        )
        self.assertEqual(
            [(unit.subject.type, unit.subject.canonical_id) for unit in contract.query_units],
            [("sector", "机器人"), ("sector", "军工"), ("sector", "创新药")],
        )
        self.assertTrue(
            all("capital_flow" in unit.answer_requirements for unit in contract.query_units)
        )


if __name__ == "__main__":
    unittest.main()
