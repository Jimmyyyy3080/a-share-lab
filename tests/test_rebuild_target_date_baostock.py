from __future__ import annotations

import time
import unittest

from scripts import rebuild_target_date_baostock


class RebuildTargetDateBaostockTest(unittest.TestCase):
    def test_single_stock_fetch_timeout_returns_failed_result(self) -> None:
        def slow_fetch(*_args: object, **_kwargs: object) -> rebuild_target_date_baostock.FetchResult:
            time.sleep(3)
            return rebuild_target_date_baostock.FetchResult("000001", "success", [])

        result = rebuild_target_date_baostock.fetch_one_stock_with_timeout(
            fetch_func=slow_fetch,
            bs=object(),
            stock_code="000001",
            target_date="2026-06-24",
            prev_close=10.0,
            timeout=1,
        )

        self.assertEqual(result.stock_code, "000001")
        self.assertEqual(result.status, "failed")
        self.assertIn("超时", result.error_message)


if __name__ == "__main__":
    unittest.main()
