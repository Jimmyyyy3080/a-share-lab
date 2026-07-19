from __future__ import annotations

from dataclasses import FrozenInstanceError
import unittest

from qq_bot.entity_resolver import EntityCandidate, EntityResolver
from qq_bot.movement_query import (
    MovementQuestion,
    MovementSubjectResolution,
    parse_movement_question,
    resolve_movement_subject,
)


class MovementQueryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.resolver = EntityResolver(
            [
                (
                    EntityCandidate("stock", "300093", "金刚光伏", 1.0, "canonical"),
                    ["金刚光伏", "光伏"],
                ),
                (
                    EntityCandidate("stock", "002709", "天赐材料", 1.0, "canonical"),
                    ["天赐材料"],
                ),
                (
                    EntityCandidate("sector", "光伏设备", "光伏设备", 1.0, "canonical"),
                    ["光伏", "光伏板块"],
                ),
                (
                    EntityCandidate("sector", "医药", "医药", 1.0, "canonical"),
                    ["医药", "医药板块", "医药行业", "医药生物"],
                ),
            ]
        )

    def test_contracts_are_immutable(self) -> None:
        question = MovementQuestion(raw="医药上涨原因", subject="医药", movement="上涨")
        resolution = MovementSubjectResolution(status="unknown")

        with self.assertRaises(FrozenInstanceError):
            question.subject = "光伏"  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            resolution.status = "resolved"  # type: ignore[misc]

    def test_parses_all_supported_movements(self) -> None:
        movements = ("涨停", "跌停", "大涨", "大跌", "上涨", "下跌", "拉升", "跳水")
        for movement in movements:
            with self.subTest(movement=movement):
                parsed = parse_movement_question(f"天赐材料为什么{movement}")
                self.assertIsNotNone(parsed)
                self.assertEqual((parsed.subject, parsed.movement), ("天赐材料", movement))

    def test_parses_causal_word_orders_and_leading_day(self) -> None:
        cases = {
            "今天医药为什么上涨": ("医药", "上涨"),
            "为什么天赐材料大涨": ("天赐材料", "大涨"),
            "今日光伏下跌的原因": ("光伏", "下跌"),
            "医药跳水为什么": ("医药", "跳水"),
            "天赐材料上涨是什么原因": ("天赐材料", "上涨"),
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                parsed = parse_movement_question(value)
                self.assertIsNotNone(parsed)
                self.assertEqual((parsed.subject, parsed.movement), expected)

    def test_ignores_terminal_chinese_and_ascii_question_marks(self) -> None:
        cases = ("为什么医药上涨？", "医药为什么上涨?")
        for value in cases:
            with self.subTest(value=value):
                parsed = parse_movement_question(value)
                self.assertIsNotNone(parsed)
                self.assertEqual((parsed.subject, parsed.movement), ("医药", "上涨"))

    def test_extracts_explicit_kind_and_removes_marker_suffix(self) -> None:
        for marker in ("板块", "行业", "概念", "方向"):
            with self.subTest(marker=marker):
                parsed = parse_movement_question(f"光伏{marker}为什么拉升")
                self.assertEqual((parsed.subject, parsed.explicit_kind), ("光伏", "sector"))

        parsed = parse_movement_question("天赐材料股票为什么上涨")
        self.assertEqual((parsed.subject, parsed.explicit_kind), ("天赐材料", "stock"))

    def test_explicit_sector_and_unique_stock_resolution(self) -> None:
        sector = resolve_movement_subject(
            parse_movement_question("光伏板块为什么拉升"), self.resolver
        )
        stock = resolve_movement_subject(
            parse_movement_question("天赐材料为什么上涨"), self.resolver
        )

        self.assertEqual(
            (sector.status, sector.kind, sector.canonical_id),
            ("resolved", "sector", "光伏设备"),
        )
        self.assertEqual(
            (stock.status, stock.kind, stock.canonical_id),
            ("resolved", "stock", "002709"),
        )

    def test_explicit_stock_marker_selects_stock_during_collision(self) -> None:
        result = resolve_movement_subject(
            parse_movement_question("光伏股票为什么上涨"), self.resolver
        )

        self.assertEqual(
            (result.status, result.kind, result.canonical_id),
            ("resolved", "stock", "300093"),
        )

    def test_plain_collision_requires_clarification(self) -> None:
        result = resolve_movement_subject(
            parse_movement_question("光伏为什么上涨"), self.resolver
        )

        self.assertEqual(result.status, "ambiguous")
        self.assertEqual({item.kind for item in result.candidates}, {"stock", "sector"})
        self.assertEqual(result.canonical_id, "")

    def test_preserves_ambiguous_underlying_resolution(self) -> None:
        resolver = EntityResolver(
            [
                (
                    EntityCandidate("stock", "600001", "动力科技", 1.0, "canonical"),
                    ["动力"],
                ),
                (
                    EntityCandidate("stock", "000002", "动力股份", 1.0, "canonical"),
                    ["动力"],
                ),
            ]
        )

        result = resolve_movement_subject(
            parse_movement_question("动力为什么上涨"), resolver
        )

        self.assertEqual(result.status, "ambiguous")
        self.assertEqual(
            {item.canonical_id for item in result.candidates}, {"600001", "000002"}
        )
        self.assertEqual(result.canonical_id, "")

    def test_mixed_resolved_and_ambiguous_classes_require_clarification(self) -> None:
        resolver = EntityResolver(
            [
                (
                    EntityCandidate("sector", "动力", "动力", 1.0, "canonical"),
                    ["动力"],
                ),
                (
                    EntityCandidate("stock", "600001", "动力科技", 1.0, "canonical"),
                    ["动力"],
                ),
                (
                    EntityCandidate("stock", "000002", "动力股份", 1.0, "canonical"),
                    ["动力"],
                ),
            ]
        )

        result = resolve_movement_subject(
            parse_movement_question("动力为什么上涨"), resolver
        )

        self.assertEqual(result.status, "ambiguous")
        self.assertEqual(
            {(item.kind, item.canonical_id) for item in result.candidates},
            {("sector", "动力"), ("stock", "600001"), ("stock", "000002")},
        )
        self.assertEqual(result.canonical_id, "")

        sector = resolve_movement_subject(
            parse_movement_question("动力板块为什么上涨"), resolver
        )
        stock = resolve_movement_subject(
            parse_movement_question("动力股票为什么上涨"), resolver
        )
        self.assertEqual(
            (sector.status, sector.kind, sector.canonical_id),
            ("resolved", "sector", "动力"),
        )
        self.assertEqual(stock.status, "ambiguous")
        self.assertEqual(
            {item.canonical_id for item in stock.candidates}, {"600001", "000002"}
        )

    def test_exact_sector_beats_only_low_confidence_fuzzy_stock_candidates(self) -> None:
        resolver = EntityResolver(
            [
                (
                    EntityCandidate("sector", "半导体", "半导体", 1.0, "canonical"),
                    ["半导体", "芯片"],
                ),
                (
                    EntityCandidate("stock", "603290", "斯达半导", 1.0, "canonical"),
                    ["斯达半导", "半导"],
                ),
                (
                    EntityCandidate("stock", "688261", "东微半导", 1.0, "canonical"),
                    ["东微半导", "半导"],
                ),
            ]
        )

        result = resolve_movement_subject(
            parse_movement_question("半导体为什么上涨"), resolver
        )

        self.assertEqual(
            (result.status, result.kind, result.canonical_id),
            ("resolved", "sector", "半导体"),
        )

    def test_medical_alias_resolves_to_canonical_sector(self) -> None:
        parsed = parse_movement_question("今天医药为什么上涨")
        result = resolve_movement_subject(parsed, self.resolver)

        self.assertEqual((parsed.subject, parsed.movement), ("医药", "上涨"))
        self.assertEqual(
            (result.status, result.kind, result.canonical_id),
            ("resolved", "sector", "医药"),
        )

    def test_unknown_and_low_confidence_do_not_select(self) -> None:
        unknown = resolve_movement_subject(
            parse_movement_question("火星采矿为什么下跌"), self.resolver
        )
        low_confidence = resolve_movement_subject(
            parse_movement_question("超级天赐材料为什么上涨"), self.resolver
        )

        self.assertEqual(unknown.status, "unknown")
        self.assertEqual(unknown.canonical_id, "")
        self.assertEqual(low_confidence.status, "unknown")
        self.assertEqual(low_confidence.canonical_id, "")
        self.assertTrue(low_confidence.candidates)
        self.assertLess(low_confidence.candidates[0].confidence, 0.86)

    def test_non_movement_question_is_not_parsed(self) -> None:
        self.assertIsNone(parse_movement_question("医药怎么看"))


if __name__ == "__main__":
    unittest.main()
