from __future__ import annotations

from pathlib import Path
import sys
import unittest

from qq_bot.adjusted_prices import PriceBasisSelection


class _Router:
    def __init__(self) -> None:
        self.expected = None

    def for_calculation(self, *, expected_latest_date: str = "") -> PriceBasisSelection:
        self.expected = expected_latest_date
        return PriceBasisSelection(
            path=Path("/tmp/qfq.csv"),
            basis="qfq",
            status="ready",
            source="baostock.adjustflag=2",
            reason="validated",
        )


class PriceBasisIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        scripts_dir = str(Path(__file__).resolve().parents[1] / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)

    def test_professional_engine_requests_calculation_basis(self) -> None:
        from scripts.professional_signal_engine import select_calculation_price_basis

        router = _Router()
        selected = select_calculation_price_basis(router=router, expected_latest_date="2026-06-26")

        self.assertEqual(selected.path, Path("/tmp/qfq.csv"))
        self.assertEqual(selected.basis, "qfq")
        self.assertEqual(router.expected, "2026-06-26")

    def test_candidate_scanner_requests_calculation_basis(self) -> None:
        from scripts.cache_based_candidate_scanner import select_calculation_price_basis

        router = _Router()
        selected = select_calculation_price_basis(router=router, expected_latest_date="2026-06-26")

        self.assertEqual(selected.path, Path("/tmp/qfq.csv"))
        self.assertEqual(router.expected, "2026-06-26")

    def test_stock_payload_exposes_adjustment_evidence(self) -> None:
        from unittest.mock import patch

        from qq_bot.adjusted_prices import PriceBasisSelection
        from qq_bot.data_service import query_stock

        selection = PriceBasisSelection(
            path=Path("/tmp/qfq.csv"),
            basis="qfq",
            status="ready",
            source="baostock.adjustflag=2",
            reason="validated",
        )
        with patch("qq_bot.data_service._calculation_price_basis", return_value=selection):
            stock = query_stock("300390")

        self.assertIsNotNone(stock)
        assert stock is not None
        self.assertEqual(stock["price_basis"], "qfq")
        self.assertEqual(stock["adjust_status"], "ready")
        self.assertEqual(stock["adjustment_source"], "baostock.adjustflag=2")


if __name__ == "__main__":
    unittest.main()
