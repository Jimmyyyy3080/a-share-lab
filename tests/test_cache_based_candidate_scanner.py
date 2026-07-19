from __future__ import annotations

import unittest
from pathlib import Path
import sys

import pandas as pd


class CacheBasedCandidateScannerTest(unittest.TestCase):
    def test_rsi_handles_flat_rising_and_falling_windows(self) -> None:
        scripts_dir = str(Path(__file__).resolve().parents[1] / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from scripts.cache_based_candidate_scanner import rsi

        flat = pd.Series([10.0] * 20)
        rising = pd.Series([float(value) for value in range(1, 21)])
        falling = pd.Series([float(value) for value in range(20, 0, -1)])

        self.assertEqual(float(rsi(flat, 14).iloc[-1]), 50.0)
        self.assertEqual(float(rsi(rising, 14).iloc[-1]), 100.0)
        self.assertEqual(float(rsi(falling, 14).iloc[-1]), 0.0)


if __name__ == "__main__":
    unittest.main()
