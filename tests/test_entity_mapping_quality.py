from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd


class EntityMappingQualityTest(unittest.TestCase):
    def test_stock_basic_universe_prefers_current_security_master(self) -> None:
        import scripts.stock_basic_cache as stock_basic

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = root / "security_master.csv"
            master.write_text(
                "security_id,code,name,exchange,listing_status,trading_status,list_date,delist_date,aliases,former_codes,source,source_updated_at,quality_flags\n"
                "XSHE:001001,001001,新上市样例,XSHE,listed,active,2026-07-10,,,fixture,2026-07-11T16:00:00,\n",
                encoding="utf-8",
            )
            with (
                patch.object(stock_basic, "SECURITY_MASTER_PATH", master),
                patch.object(stock_basic, "SEQUOIA_DB", root / "stale.db"),
                patch.object(stock_basic, "CACHE_PATH", root / "missing.csv"),
            ):
                symbols = stock_basic.read_local_symbols()

        self.assertEqual(symbols, ["001001"])

    def _write_valid_files(self, root: Path) -> tuple[Path, Path, Path]:
        root.mkdir(parents=True, exist_ok=True)
        stock_basic = root / "stock_basic.csv"
        membership = root / "membership.csv"
        board_members = root / "board_members.csv"
        stock_basic.write_text(
            "stock_code,stock_name,industry,sector,concept,source,updated_at\n"
            "000001,甲公司,银行,深交所主板,待人工补充,fixture,2026-07-11 16:00:00\n"
            "000002,乙公司,电子,深交所主板,待人工补充,fixture,2026-07-11 16:00:00\n",
            encoding="utf-8",
        )
        membership.write_text(
            "stock_code,stock_name,primary_theme,concept_tags,board_count,source,fetched_at\n"
            "000001,甲公司,金融科技,金融科技,1,eastmoney.slist,2026-07-11 16:00:00\n"
            "000002,乙公司,半导体,半导体,1,eastmoney.slist,2026-07-11 16:00:00\n",
            encoding="utf-8",
        )
        board_members.write_text(
            "stock_code,stock_name,board_code,board_name,board_type,fetched_at\n"
            "000001,甲公司,BK1,金融科技,concept,2026-07-11 16:00:00\n"
            "000002,乙公司,BK2,半导体,concept,2026-07-11 16:00:00\n",
            encoding="utf-8",
        )
        return stock_basic, membership, board_members

    def test_valid_mapping_reports_complete_join_coverage(self) -> None:
        from qq_bot.entity_mapping_quality import validate_entity_mapping

        with TemporaryDirectory() as tmp:
            paths = self._write_valid_files(Path(tmp))
            result = validate_entity_mapping(
                stock_basic=paths[0],
                membership=paths[1],
                board_members=paths[2],
                now=datetime(2026, 7, 12, 12, 0),
                max_age_days=3,
            )

        self.assertEqual(result["status"], "healthy")
        self.assertEqual(result["stock_count"], 2)
        self.assertEqual(result["industry_coverage_ratio"], 1.0)
        self.assertEqual(result["concept_join_coverage_ratio"], 1.0)
        self.assertEqual(result["orphan_member_count"], 0)

    def test_duplicate_codes_and_orphan_members_fail_validation(self) -> None:
        from qq_bot.entity_mapping_quality import validate_entity_mapping

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            stock_basic, membership, board_members = self._write_valid_files(root)
            with stock_basic.open("a", encoding="utf-8") as handle:
                handle.write("000001,重复公司,银行,深交所主板,待人工补充,fixture,2026-07-11 16:00:00\n")
            with board_members.open("a", encoding="utf-8") as handle:
                handle.write("999999,孤儿公司,BK9,孤儿概念,concept,2026-07-11 16:00:00\n")

            result = validate_entity_mapping(
                stock_basic=stock_basic,
                membership=membership,
                board_members=board_members,
                now=datetime(2026, 7, 12, 12, 0),
                max_age_days=3,
            )

        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["duplicate_stock_code_count"], 1)
        self.assertEqual(result["orphan_member_count"], 1)

    def test_stale_membership_ratio_cannot_be_hidden_by_one_fresh_row(self) -> None:
        from qq_bot.entity_mapping_quality import validate_entity_mapping

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            stock_basic, membership, board_members = self._write_valid_files(root)
            frame = pd.read_csv(membership, dtype={"stock_code": str})
            frame.loc[0, "fetched_at"] = "2026-06-01 16:00:00"
            frame.to_csv(membership, index=False)

            result = validate_entity_mapping(
                stock_basic=stock_basic,
                membership=membership,
                board_members=board_members,
                now=datetime(2026, 7, 12, 12, 0),
                max_age_days=3,
            )

        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["fresh_membership_ratio"], 0.5)
        self.assertIn("mapping_snapshot_stale", result["reasons"])

    def test_refresh_targets_include_oldest_stale_rows_in_bounded_batches(self) -> None:
        from scripts.import_eastmoney_concept_boards import select_refresh_targets

        selected = pd.DataFrame({"stock_code": ["000001", "000002", "000003"]})
        existing = pd.DataFrame(
            {
                "stock_code": ["000001", "000002"],
                "fetched_at": ["2026-07-11 12:00:00", "2026-06-01 12:00:00"],
            }
        )

        targets = select_refresh_targets(
            selected,
            existing,
            now=datetime(2026, 7, 12, 12, 0),
            max_age_days=3,
            refresh_limit=2,
            no_resume=False,
        )

        self.assertEqual(targets, ["000003", "000002"])

    def test_failed_publication_preserves_previous_trusted_files(self) -> None:
        from qq_bot.entity_mapping_quality import publish_mapping_snapshot

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            targets = self._write_valid_files(root / "targets")
            candidates = self._write_valid_files(root / "candidates")
            with candidates[2].open("a", encoding="utf-8") as handle:
                handle.write("999999,孤儿公司,BK9,孤儿概念,concept,2026-07-11 16:00:00\n")
            original = [path.read_bytes() for path in targets]
            status_path = root / "mapping_status.json"

            result = publish_mapping_snapshot(
                stock_basic_temp=candidates[0],
                membership_temp=candidates[1],
                board_members_temp=candidates[2],
                stock_basic_target=targets[0],
                membership_target=targets[1],
                board_members_target=targets[2],
                status_path=status_path,
                now=datetime(2026, 7, 12, 12, 0),
                max_age_days=3,
            )
            written_status = json.loads(status_path.read_text(encoding="utf-8"))
            preserved = [path.read_bytes() for path in targets]

        self.assertEqual(result["status"], "failed")
        self.assertEqual(written_status["status"], "failed")
        self.assertEqual(preserved, original)


if __name__ == "__main__":
    unittest.main()
