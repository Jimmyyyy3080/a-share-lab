from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qq_bot.security_master import (
    SecurityMaster,
    SecurityRecord,
    build_security_master,
    load_code_change_overrides,
    normalize_baostock_rows,
)


class SecurityMasterTest(unittest.TestCase):
    def test_resolves_current_identity_and_normalized_st_alias(self) -> None:
        master = SecurityMaster(
            [
                SecurityRecord(
                    security_id="XSHG:600001",
                    code="600001",
                    name="示例股份",
                    exchange="XSHG",
                    listing_status="listed",
                    trading_status="suspended",
                    list_date="2000-01-01",
                    delist_date="",
                    aliases=("*ST示例", "ST示例", "示例股份"),
                    former_codes=(),
                    source="baostock",
                    source_updated_at="2026-06-26T18:00:00+08:00",
                    quality_flags=(),
                )
            ]
        )

        resolved = master.resolve("st 示例")

        self.assertEqual(resolved.status, "resolved")
        self.assertEqual(resolved.record.security_id, "XSHG:600001")
        self.assertEqual(resolved.record.trading_status, "suspended")

    def test_classifies_prelisting_delisted_and_former_code(self) -> None:
        master = SecurityMaster(
            [
                SecurityRecord(
                    security_id="XSHE:000777",
                    code="001777",
                    name="新示例",
                    exchange="XSHE",
                    listing_status="pre_listing",
                    trading_status="not_trading",
                    list_date="2026-07-01",
                    delist_date="",
                    aliases=("旧示例",),
                    former_codes=("000777",),
                    source="merged",
                    source_updated_at="2026-06-26T18:00:00+08:00",
                    quality_flags=("code_changed",),
                ),
                SecurityRecord(
                    security_id="XSHG:600888",
                    code="600888",
                    name="退市示例",
                    exchange="XSHG",
                    listing_status="delisted",
                    trading_status="not_trading",
                    list_date="2001-01-01",
                    delist_date="2024-12-31",
                    aliases=(),
                    former_codes=(),
                    source="baostock",
                    source_updated_at="2026-06-26T18:00:00+08:00",
                    quality_flags=(),
                ),
            ]
        )

        self.assertEqual(master.resolve("000777").record.code, "001777")
        self.assertEqual(master.resolve("001777").record.listing_status, "pre_listing")
        self.assertEqual(master.resolve("600888").record.listing_status, "delisted")

    def test_ambiguous_alias_never_resolves_silently(self) -> None:
        rows = []
        for code, exchange in (("600001", "XSHG"), ("000001", "XSHE")):
            rows.append(
                SecurityRecord(
                    security_id=f"{exchange}:{code}",
                    code=code,
                    name=f"示例{code}",
                    exchange=exchange,
                    listing_status="listed",
                    trading_status="active",
                    list_date="2000-01-01",
                    delist_date="",
                    aliases=("同名",),
                    former_codes=(),
                    source="fixture",
                    source_updated_at="2026-06-26T18:00:00+08:00",
                    quality_flags=(),
                )
            )

        resolved = SecurityMaster(rows).resolve("同名")

        self.assertEqual(resolved.status, "ambiguous")
        self.assertEqual({item.code for item in resolved.candidates}, {"600001", "000001"})

    def test_override_schema_rejects_cycles_and_invalid_codes(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "changes.json"
            path.write_text(
                json.dumps(
                    {
                        "changes": [
                            {"old_code": "600001", "new_code": "000001", "effective_date": "2026-01-01"},
                            {"old_code": "000001", "new_code": "600001", "effective_date": "2026-02-01"},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "cycle"):
                load_code_change_overrides(path)

            path.write_text(
                json.dumps({"changes": [{"old_code": "ABC", "new_code": "000001", "effective_date": "2026-01-01"}]}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "six digits"):
                load_code_change_overrides(path)

    def test_atomic_round_trip_preserves_aliases_and_quality_flags(self) -> None:
        record = SecurityRecord(
            security_id="XSHE:300390",
            code="300390",
            name="天华新能",
            exchange="XSHE",
            listing_status="listed",
            trading_status="active",
            list_date="2014-07-31",
            delist_date="",
            aliases=("天华超净",),
            former_codes=(),
            source="baostock",
            source_updated_at="2026-06-26T18:00:00+08:00",
            quality_flags=("name_changed",),
        )
        with TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "security_master.csv"
            metadata_path = Path(tmp) / "security_master_status.json"

            SecurityMaster([record]).save(csv_path, metadata_path)
            loaded = SecurityMaster.load(csv_path)

            self.assertEqual(loaded.resolve("天华超净").record.code, "300390")
            status = json.loads(metadata_path.read_text(encoding="utf-8"))
            self.assertEqual(status["record_count"], 1)
            self.assertEqual(status["ambiguous_alias_count"], 0)

    def test_normalizes_baostock_fields_and_listing_dates(self) -> None:
        rows = normalize_baostock_rows(
            [
                {
                    "code": "sh.600001",
                    "code_name": "示例股份",
                    "ipoDate": "2000-01-01",
                    "outDate": "",
                    "type": "1",
                    "status": "1",
                },
                {
                    "code": "sz.000002",
                    "code_name": "退市示例",
                    "ipoDate": "1991-01-29",
                    "outDate": "2025-01-01",
                    "type": "1",
                    "status": "0",
                },
            ],
            as_of="2026-06-26",
            source_updated_at="2026-06-26T18:00:00+08:00",
        )

        self.assertEqual(rows[0].listing_status, "listed")
        self.assertEqual(rows[0].trading_status, "active")
        self.assertEqual(rows[1].listing_status, "delisted")
        self.assertEqual(rows[1].trading_status, "not_trading")

    def test_first_build_reports_complete_source_coverage(self) -> None:
        current = normalize_baostock_rows(
            [
                {
                    "code": "sz.300390",
                    "code_name": "天华新能",
                    "ipoDate": "2014-07-31",
                    "outDate": "",
                    "type": "1",
                    "status": "1",
                },
                {
                    "code": "sh.600519",
                    "code_name": "贵州茅台",
                    "ipoDate": "2001-08-27",
                    "outDate": "",
                    "type": "1",
                    "status": "1",
                },
            ],
            as_of="2026-06-26",
            source_updated_at="2026-06-26T18:00:00+08:00",
        )

        _, metadata = build_security_master(current)

        self.assertEqual(metadata["source_coverage_ratio"], 1.0)

    def test_build_preserves_previous_name_and_rejects_coverage_collapse(self) -> None:
        previous = SecurityMaster(
            [
                SecurityRecord(
                    security_id="XSHE:300390",
                    code="300390",
                    name="天华超净",
                    exchange="XSHE",
                    listing_status="listed",
                    trading_status="active",
                    list_date="2014-07-31",
                    delist_date="",
                    aliases=(),
                    former_codes=(),
                    source="baostock",
                    source_updated_at="2026-06-25T18:00:00+08:00",
                    quality_flags=(),
                ),
                SecurityRecord(
                    security_id="XSHG:600519",
                    code="600519",
                    name="贵州茅台",
                    exchange="XSHG",
                    listing_status="listed",
                    trading_status="active",
                    list_date="2001-08-27",
                    delist_date="",
                    aliases=(),
                    former_codes=(),
                    source="baostock",
                    source_updated_at="2026-06-25T18:00:00+08:00",
                    quality_flags=(),
                ),
            ]
        )
        current = normalize_baostock_rows(
            [
                {
                    "code": "sz.300390",
                    "code_name": "天华新能",
                    "ipoDate": "2014-07-31",
                    "outDate": "",
                    "type": "1",
                    "status": "1",
                },
                {
                    "code": "sh.600519",
                    "code_name": "贵州茅台",
                    "ipoDate": "2001-08-27",
                    "outDate": "",
                    "type": "1",
                    "status": "1",
                },
            ],
            as_of="2026-06-26",
            source_updated_at="2026-06-26T18:00:00+08:00",
        )

        merged, metadata = build_security_master(current, previous=previous, minimum_coverage_ratio=0.8)
        renamed = merged.resolve("天华超净").record
        self.assertEqual(renamed.name, "天华新能")
        self.assertIn("name_changed", renamed.quality_flags)
        self.assertEqual(metadata["changed_identity_count"], 1)

        with self.assertRaisesRegex(ValueError, "coverage collapse"):
            build_security_master(current[:1], previous=previous, minimum_coverage_ratio=0.8)


if __name__ == "__main__":
    unittest.main()
