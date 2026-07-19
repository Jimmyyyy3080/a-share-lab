from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from qq_bot.adjusted_prices import PriceBasisRouter, validate_adjusted_prices


def _rows(adjust_flag: str, *, latest: str = "2026-06-26") -> list[dict[str, object]]:
    return [
        {
            "stock_code": "300390",
            "date": "2026-06-25",
            "open": 10,
            "high": 11,
            "low": 9,
            "close": 10,
            "volume": 100,
            "amount": 1000,
            "adjust_flag": adjust_flag,
            "source": "baostock.query_history_k_data_plus",
            "updated_at": "2026-06-26 18:00:00",
        },
        {
            "stock_code": "300390",
            "date": latest,
            "open": 10,
            "high": 12,
            "low": 10,
            "close": 11,
            "volume": 110,
            "amount": 1200,
            "adjust_flag": adjust_flag,
            "source": "baostock.query_history_k_data_plus",
            "updated_at": "2026-06-26 18:00:00",
        },
    ]


class AdjustedPricesTest(unittest.TestCase):
    def test_validator_enforces_qfq_uniqueness_ohlc_and_basis_metadata(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "qfq.csv"
            pd.DataFrame(_rows("unadjusted")).to_csv(path, index=False)
            wrong_basis = validate_adjusted_prices(path, expected_latest_date="2026-06-26")
            self.assertEqual(wrong_basis["status"], "failed")
            self.assertIn("adjust_flag", wrong_basis["reason"])

            invalid = _rows("qfq")
            invalid.append(dict(invalid[-1]))
            invalid[-1]["high"] = 9
            pd.DataFrame(invalid).to_csv(path, index=False)
            invalid_result = validate_adjusted_prices(path, expected_latest_date="2026-06-26")
            self.assertEqual(invalid_result["status"], "failed")
            self.assertGreater(invalid_result["duplicate_count"], 0)
            self.assertGreater(invalid_result["invalid_ohlc_count"], 0)

    def test_validator_flags_extreme_returns_and_latest_date_mismatch(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "qfq.csv"
            rows = _rows("qfq", latest="2026-06-25")
            rows[1]["date"] = "2026-06-24"
            rows[1]["close"] = 40
            pd.DataFrame(rows).to_csv(path, index=False)

            result = validate_adjusted_prices(path, expected_latest_date="2026-06-26", extreme_return_pct=100)

            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["latest_date"], "2026-06-25")
            self.assertGreater(result["extreme_return_count"], 0)

    def test_router_uses_qfq_only_when_manifest_and_coverage_are_valid(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw.csv"
            qfq = root / "qfq.csv"
            status = root / "qfq_status.json"
            pd.DataFrame(_rows("unadjusted")).to_csv(raw, index=False)
            pd.DataFrame(_rows("qfq")).to_csv(qfq, index=False)
            status.write_text(
                json.dumps({"result": "success", "latest_date": "2026-06-26", "coverage_ratio": 1.0}),
                encoding="utf-8",
            )
            router = PriceBasisRouter(raw_path=raw, qfq_path=qfq, status_path=status, minimum_coverage_ratio=0.95)

            selected = router.for_calculation(expected_latest_date="2026-06-26")
            audit = router.for_audit()

            self.assertEqual(selected.basis, "qfq")
            self.assertEqual(selected.status, "ready")
            self.assertEqual(audit.basis, "unadjusted")
            status.write_text(
                json.dumps({"result": "degraded", "latest_date": "2026-06-25", "coverage_ratio": 0.5}),
                encoding="utf-8",
            )
            fallback = router.for_calculation(expected_latest_date="2026-06-26")
            self.assertEqual(fallback.basis, "unadjusted")
            self.assertEqual(fallback.status, "degraded")
            self.assertIn("qfq", fallback.reason.lower())


if __name__ == "__main__":
    unittest.main()
