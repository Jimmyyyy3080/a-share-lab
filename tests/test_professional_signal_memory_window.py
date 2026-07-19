from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest


class ProfessionalSignalMemoryWindowTest(unittest.TestCase):
    def test_price_cache_loader_keeps_only_latest_configured_trade_dates(self) -> None:
        scripts_dir = str(Path(__file__).resolve().parents[1] / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from scripts.professional_signal_engine import load_price_cache

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache.csv"
            rows = ["stock_code,date,open,high,low,close,volume,amount"]
            for code in ("000001", "300390"):
                for day, close in zip(
                    ["2026-06-22", "2026-06-23", "2026-06-24", "2026-06-25", "2026-06-26"],
                    [10, 11, 12, 13, 14],
                ):
                    rows.append(f"{code},{day},{close},{close},{close},{close},100,1000")
            path.write_text("\n".join(rows) + "\n", encoding="utf-8")

            frame = load_price_cache(path, max_trade_dates=3, chunksize=3)

        self.assertEqual(sorted(frame["date"].unique().tolist()), ["2026-06-24", "2026-06-25", "2026-06-26"])
        self.assertEqual(len(frame), 6)
        self.assertEqual(frame.attrs["loaded_trade_date_count"], 3)

    def test_candidate_scanner_uses_same_bounded_trade_date_window(self) -> None:
        scripts_dir = str(Path(__file__).resolve().parents[1] / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from scripts.cache_based_candidate_scanner import load_cache

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache.csv"
            rows = ["stock_code,date,open,high,low,close,volume,amount"]
            for day, close in zip(
                ["2026-06-22", "2026-06-23", "2026-06-24", "2026-06-25", "2026-06-26"],
                [10, 11, 12, 13, 14],
            ):
                rows.append(f"000001,{day},{close},{close},{close},{close},100,1000")
            path.write_text("\n".join(rows) + "\n", encoding="utf-8")

            frame = load_cache(path, max_trade_dates=3, chunksize=2)

        self.assertEqual(frame["date"].tolist(), ["2026-06-24", "2026-06-25", "2026-06-26"])


if __name__ == "__main__":
    unittest.main()
