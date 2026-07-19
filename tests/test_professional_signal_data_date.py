from __future__ import annotations

import unittest
from pathlib import Path
import sys

import pandas as pd


class ProfessionalSignalDataDateTest(unittest.TestCase):
    def test_attach_data_date_uses_latest_price_date(self) -> None:
        scripts_dir = str(Path("scripts").resolve())
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from scripts.professional_signal_engine import attach_data_date

        signals = pd.DataFrame([{"stock_code": "300390", "professional_score": 88}])
        prices = pd.DataFrame(
            [
                {"stock_code": "300390", "date": "2026-06-25"},
                {"stock_code": "300390", "date": "2026-06-26"},
            ]
        )

        result = attach_data_date(signals, prices)

        self.assertEqual(result.loc[0, "data_date"], "2026-06-26")
        self.assertNotIn("data_date", signals.columns)


if __name__ == "__main__":
    unittest.main()
