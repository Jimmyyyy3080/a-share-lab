from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qq_bot.entity_resolver import EntityResolver
from qq_bot.security_master import SecurityMaster, SecurityRecord


def _record(code: str, name: str, *, aliases=(), former_codes=()) -> SecurityRecord:
    exchange = "XSHG" if code.startswith("6") else "XSHE"
    return SecurityRecord(
        security_id=f"{exchange}:{former_codes[0] if former_codes else code}",
        code=code,
        name=name,
        exchange=exchange,
        listing_status="listed",
        trading_status="active",
        list_date="2000-01-01",
        delist_date="",
        aliases=tuple(aliases),
        former_codes=tuple(former_codes),
        source="fixture",
        source_updated_at="2026-06-26T18:00:00+08:00",
        quality_flags=(),
    )


class QQBotEntityResolverTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.master_path = root / "master.csv"
        self.alias_path = root / "sectors.json"
        SecurityMaster(
            [
                _record("300390", "天华新能", aliases=("天华超净",), former_codes=("300111",)),
                _record("600519", "贵州茅台"),
                _record("300750", "宁德时代"),
                _record("600001", "动力科技", aliases=("动力",)),
                _record("000002", "动力股份", aliases=("动力",)),
                _record("000788", "北大医药"),
                _record("000963", "华东医药"),
                _record("300532", "今天国际"),
                _record("688353", "华盛锂电"),
                _record("603019", "中科曙光"),
                _record("600303", "曙光股份"),
                _record("600630", "龙头股份"),
                _record("300059", "东方财富"),
                _record("688318", "财富趋势"),
                _record("600003", "*ST示例"),
            ]
        ).save(self.master_path, root / "master.json")
        self.alias_path.write_text(
            json.dumps(
                {
                    "sectors": [
                        {"name": "锂电池", "aliases": ["锂电", "锂电板块"]},
                        {"name": "医药", "aliases": ["医药", "医药板块"]},
                        {"name": "人工智能", "aliases": ["AI", "AI概念"]},
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.resolver = EntityResolver.from_paths(self.master_path, self.alias_path)
        self.addCleanup(self.tmp.cleanup)

    def test_resolves_code_formats_exact_names_st_and_short_names(self) -> None:
        for query in ("300390", "SZ300390", "300390.SZ", "天华新能", "天华"):
            with self.subTest(query=query):
                result = self.resolver.resolve(query, expected_kind="stock")
                self.assertEqual(result.status, "resolved")
                self.assertEqual(result.selected.canonical_id, "300390")
        st = self.resolver.resolve("ST 示例", expected_kind="stock")
        self.assertEqual(st.selected.canonical_id, "600003")
        self.assertEqual(self.resolver.resolve("茅台", expected_kind="stock").selected.canonical_id, "600519")
        self.assertEqual(self.resolver.resolve("宁德", expected_kind="stock").selected.canonical_id, "300750")

    def test_resolves_former_name_former_code_and_sector_aliases(self) -> None:
        self.assertEqual(self.resolver.resolve("天华超净").selected.canonical_id, "300390")
        self.assertEqual(self.resolver.resolve("300111").selected.canonical_id, "300390")
        sector = self.resolver.resolve("AI概念", expected_kind="sector")
        self.assertEqual(sector.status, "resolved")
        self.assertEqual(sector.selected.name, "人工智能")
        self.assertEqual(self.resolver.resolve("锂电", expected_kind="sector").selected.name, "锂电池")

    def test_curated_sector_alias_wins_over_same_named_catalog_board(self) -> None:
        root = Path(self.tmp.name)
        alias_path = root / "curated_sectors.json"
        catalog_path = root / "sector_catalog.csv"
        alias_path.write_text(
            json.dumps(
                {
                    "sectors": [
                        {"name": "新能源汽车", "aliases": ["新能源车", "电动车"]},
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        catalog_path.write_text(
            "board_code,board_name\nBK0900,新能源车\n",
            encoding="utf-8",
        )

        resolver = EntityResolver.from_paths(self.master_path, alias_path, catalog_path)
        result = resolver.resolve("新能源车", expected_kind="sector")

        self.assertEqual(result.status, "resolved")
        self.assertEqual(result.selected.canonical_id, "新能源汽车")

    def test_bounded_fuzzy_typo_resolves_but_unknown_does_not(self) -> None:
        typo = self.resolver.resolve("天华新呢", expected_kind="stock")
        unknown = self.resolver.resolve("火星采矿", expected_kind="stock")

        self.assertEqual(typo.status, "resolved")
        self.assertEqual(typo.selected.canonical_id, "300390")
        self.assertGreaterEqual(typo.selected.confidence, 0.85)
        self.assertEqual(unknown.status, "unknown")

    def test_ambiguous_alias_returns_candidates_without_selection(self) -> None:
        result = self.resolver.resolve("动力", expected_kind="stock")

        self.assertEqual(result.status, "ambiguous")
        self.assertIsNone(result.selected)
        self.assertEqual({item.canonical_id for item in result.candidates}, {"600001", "000002"})

    def test_generic_last_two_characters_are_not_automatic_stock_aliases(self) -> None:
        result = self.resolver.resolve("医药", expected_kind="stock")

        self.assertEqual(result.status, "unknown")

    def test_temporal_words_and_sector_aliases_do_not_become_stock_mentions(self) -> None:
        today_mentions = self.resolver.find_mentions("今天医药为什么上涨")
        lithium_mentions = self.resolver.find_mentions("今天锂电怎么看")

        self.assertEqual(
            [(item.candidate.kind, item.candidate.canonical_id) for item in today_mentions],
            [("sector", "医药")],
        )
        self.assertEqual(
            [(item.candidate.kind, item.candidate.canonical_id) for item in lithium_mentions],
            [("sector", "锂电池")],
        )

    def test_full_names_suppress_nested_aliases_of_other_stocks(self) -> None:
        mentions = self.resolver.find_mentions("中科曙光和东方财富")

        self.assertEqual(
            [item.candidate.canonical_id for item in mentions if item.candidate.kind == "stock"],
            ["603019", "300059"],
        )

    def test_generic_research_roles_are_not_stock_aliases(self) -> None:
        for message in (
            "半导体板块龙头是谁",
            "机器人前排有哪些",
            "医药核心是谁",
            "军工代表股有哪些",
        ):
            with self.subTest(message=message):
                self.assertFalse(
                    [
                        item
                        for item in self.resolver.find_mentions(message)
                        if item.candidate.kind == "stock"
                        and item.candidate.match_type != "exact_name"
                    ]
                )

        exact = self.resolver.find_mentions("龙头股份怎么样")
        self.assertEqual(
            [item.candidate.canonical_id for item in exact if item.candidate.kind == "stock"],
            ["600630"],
        )


if __name__ == "__main__":
    unittest.main()
