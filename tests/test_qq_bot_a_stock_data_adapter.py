from __future__ import annotations

from datetime import datetime
import importlib
import os
import unittest
from unittest.mock import patch


class AStockDataRealtimeAdapterTest(unittest.TestCase):
    def test_trading_time_helper_handles_session_breaks_and_weekends(self) -> None:
        from qq_bot.trading_time import is_a_share_trading_time, is_quote_stale

        self.assertTrue(is_a_share_trading_time(datetime(2026, 6, 25, 9, 31)))
        self.assertFalse(is_a_share_trading_time(datetime(2026, 6, 25, 12, 0)))
        self.assertFalse(is_a_share_trading_time(datetime(2026, 6, 25, 15, 10)))
        self.assertFalse(is_a_share_trading_time(datetime(2026, 6, 27, 10, 0)))
        self.assertFalse(
            is_quote_stale(
                "2026-06-25 15:00:00",
                now=datetime(2026, 6, 25, 15, 10),
                max_delay_seconds=180,
            )
        )
        self.assertTrue(
            is_quote_stale(
                "2026-06-25 09:30:00",
                now=datetime(2026, 6, 25, 9, 40),
                max_delay_seconds=180,
            )
        )

    def test_adapter_config_defaults_are_conservative(self) -> None:
        from qq_bot import config

        self.assertEqual(config.QQ_BOT_REALTIME_SOURCE, "local")
        self.assertEqual(config.A_STOCK_DATA_TIMEOUT_SECONDS, 3.0)
        self.assertEqual(config.A_STOCK_DATA_RETRY_ATTEMPTS, 2)
        self.assertEqual(config.A_STOCK_DATA_STALE_SECONDS, 180)

    def test_provider_exception_retries_and_returns_failed_payload(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class BrokenProvider:
            def __init__(self) -> None:
                self.calls = 0

            def quote(self, codes: list[str], timeout: float) -> list[dict]:
                self.calls += 1
                raise TimeoutError("source timeout")

        provider = BrokenProvider()
        adapter = AStockDataAdapter(provider=provider, retry_attempts=2, timeout_seconds=0.01)
        result = adapter.quote(["300390"])

        self.assertEqual(provider.calls, 2)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["source"], "a-stock-data")
        self.assertIn("source timeout", result["reason"])

    def test_hybrid_total_failure_remains_failed(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter, _ImportAStockDataProvider

        class Hybrid:
            def quotes(self, codes: list[str]) -> dict:
                return {
                    "status": "failed",
                    "quotes": {},
                    "source": "a-stock-data/hybrid",
                    "reason": "all providers offline",
                    "missing_codes": codes,
                }

        provider = _ImportAStockDataProvider.__new__(_ImportAStockDataProvider)
        provider.module = None
        provider.fallback = None
        provider.hybrid = Hybrid()

        result = AStockDataAdapter(provider=provider).quote(["300390"])

        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["source"], "a-stock-data/hybrid")
        self.assertEqual(result["missing_codes"], ["300390"])
        self.assertEqual(result["reason"], "all providers offline")

    def test_hybrid_partial_result_remains_degraded(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter, _ImportAStockDataProvider

        class Hybrid:
            def quotes(self, codes: list[str]) -> dict:
                return {
                    "status": "degraded",
                    "quotes": {
                        "300390": {
                            "code": "300390",
                            "price": 12.3,
                            "latest_quote_time": "2026-06-25 10:31:00",
                            "source": "a-stock-data/tencent",
                        }
                    },
                    "source": "a-stock-data/hybrid",
                    "reason": "缺少 1 只行情。",
                    "missing_codes": ["600519"],
                }

        provider = _ImportAStockDataProvider.__new__(_ImportAStockDataProvider)
        provider.module = None
        provider.fallback = None
        provider.hybrid = Hybrid()
        adapter = AStockDataAdapter(provider=provider, now_fn=lambda: datetime(2026, 6, 25, 10, 32))

        result = adapter.quote(["300390", "600519"])

        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["missing_codes"], ["600519"])
        self.assertEqual(result["reason"], "缺少 1 只行情。")
        self.assertIn("300390", result["quotes"])

    def test_quote_normalizes_success_empty_missing_and_stale_rows(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class Provider:
            def quote(self, codes: list[str], timeout: float) -> list[dict]:
                return [
                    {
                        "symbol": "SZ300390",
                        "name": "天华新能",
                        "last": "12.34",
                        "pct_chg": "3.21",
                        "amount": "123456789",
                        "volume": "123456",
                        "time": "2026-06-25 10:31:00",
                    },
                    {"code": "600519", "latest_quote_time": "2026-06-25 10:00:00"},
                ]

        adapter = AStockDataAdapter(provider=Provider(), now_fn=lambda: datetime(2026, 6, 25, 10, 32))
        result = adapter.quote(["300390", "600519"])

        self.assertEqual(result["status"], "ok")
        quote = result["quotes"]["300390"]
        self.assertEqual(quote["code"], "300390")
        self.assertEqual(quote["name"], "天华新能")
        self.assertEqual(quote["price"], 12.34)
        self.assertEqual(quote["change_pct"], 3.21)
        self.assertEqual(quote["source"], "a-stock-data")
        self.assertFalse(quote["stale"])
        self.assertTrue(result["quotes"]["600519"]["stale"])

        class EmptyProvider:
            def quote(self, codes: list[str], timeout: float) -> list[dict]:
                return []

        empty = AStockDataAdapter(provider=EmptyProvider()).quote(["300390"])
        self.assertEqual(empty["status"], "empty")

    def test_quote_normalizes_amount_to_yuan_and_yi_without_zero_fallback(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class Provider:
            def quote(self, codes: list[str], timeout: float) -> list[dict]:
                return [
                    {
                        "code": "688002",
                        "name": "睿创微纳",
                        "price": 154.75,
                        "change_pct": 3.86,
                        "amount": 1_142_810_000,
                        "latest_quote_time": "2026-07-02 10:54:25",
                        "source": "a-stock-data/tencent",
                    },
                    {
                        "code": "688103",
                        "name": "国力电子",
                        "price": 73.48,
                        "change_pct": 5.54,
                        "amount": None,
                        "latest_quote_time": "2026-07-02 10:54:25",
                        "source": "a-stock-data/tencent",
                    },
                ]

        adapter = AStockDataAdapter(provider=Provider(), now_fn=lambda: datetime(2026, 7, 2, 10, 55))
        result = adapter.quote(["688002", "688103"])

        self.assertEqual(result["quotes"]["688002"]["amount_yuan"], 1_142_810_000)
        self.assertAlmostEqual(result["quotes"]["688002"]["amount_yi"], 11.4281)
        self.assertIsNone(result["quotes"]["688103"]["amount_yuan"])
        self.assertIsNone(result["quotes"]["688103"]["amount_yi"])

    def test_quote_returns_top_level_stale_when_all_rows_stale_during_trading(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class Provider:
            def quote(self, codes: list[str], timeout: float) -> list[dict]:
                return [{"code": "300390", "price": 12.0, "latest_quote_time": "2026-06-25 09:30:00"}]

        adapter = AStockDataAdapter(provider=Provider(), now_fn=lambda: datetime(2026, 6, 25, 10, 0))
        result = adapter.quote(["300390"])

        self.assertEqual(result["status"], "stale")
        self.assertTrue(result["quotes"]["300390"]["stale"])

    def test_non_finite_numeric_values_are_missing_and_degraded(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class Provider:
            def quote(self, codes: list[str], timeout: float) -> list[dict]:
                return [
                    {
                        "code": "300390",
                        "price": float("nan"),
                        "change_pct": float("inf"),
                        "amount": float("-inf"),
                        "volume": float("inf"),
                        "latest_quote_time": "2026-06-25 10:31:00",
                    }
                ]

            def sectors(self, timeout: float) -> list[dict]:
                return [
                    {
                        "name": "医药",
                        "change_pct": float("inf"),
                        "up_count": float("nan"),
                        "down_count": float("inf"),
                        "flat_count": float("-inf"),
                        "breadth": float("inf"),
                        "leader_change_pct": float("-inf"),
                        "latest_quote_time": "2026-06-25 10:31:00",
                    }
                ]

        adapter = AStockDataAdapter(provider=Provider(), now_fn=lambda: datetime(2026, 6, 25, 10, 32))
        try:
            quote_result = adapter.quote(["300390"])
            sector_result = adapter.sectors()
        except OverflowError as exc:
            self.fail(f"non-finite value raised OverflowError: {exc}")

        quote = quote_result["quotes"]["300390"]
        self.assertEqual(quote_result["status"], "degraded")
        self.assertIsNone(quote["price"])
        self.assertIsNone(quote["change_pct"])
        self.assertIsNone(quote["amount"])
        self.assertIsNone(quote["volume"])
        self.assertIn("invalid_numeric", quote_result["quality_flags"])

        sector = sector_result["sectors"][0]
        self.assertEqual(sector_result["status"], "degraded")
        self.assertIsNone(sector["change_pct"])
        self.assertIsNone(sector["up_count"])
        self.assertIsNone(sector["down_count"])
        self.assertIsNone(sector["flat_count"])
        self.assertIsNone(sector["breadth"])
        self.assertIsNone(sector["leader_change_pct"])
        self.assertIn("invalid_numeric", sector_result["quality_flags"])

    def test_missing_quote_time_uses_fetch_time_without_claiming_quote_time(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class Provider:
            def quote(self, codes: list[str], timeout: float) -> list[dict]:
                return [{"code": "300390", "price": 12.3, "source": "tencent"}]

            def sectors(self, timeout: float) -> list[dict]:
                return [{"name": "医药", "change_pct": 1.2, "source": "eastmoney"}]

        adapter = AStockDataAdapter(provider=Provider(), now_fn=lambda: datetime(2026, 6, 25, 10, 32))
        quote_result = adapter.quote(["300390"])
        result = adapter.sectors()

        self.assertEqual(quote_result["status"], "stale")
        self.assertEqual(quote_result["quotes"]["300390"]["latest_quote_time"], "")
        self.assertEqual(quote_result["quotes"]["300390"]["fetch_time"], "2026-06-25 10:32:00")
        self.assertIn("missing_quote_time", quote_result["quality_flags"])
        self.assertEqual(result["status"], "stale")
        self.assertEqual(result["sectors"][0]["latest_quote_time"], "")
        self.assertIn("fetch_time", result["sectors"][0])
        self.assertEqual(result["sectors"][0]["fetch_time"], "2026-06-25 10:32:00")
        self.assertTrue(result["sectors"][0]["stale"])
        self.assertIn("missing_quote_time", result["quality_flags"])

    def test_sectors_normalize_success_empty_stale_and_failed_payloads(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class Provider:
            def sectors(self, timeout: float) -> list[dict]:
                return [
                    {
                        "sector_name": "锂电池",
                        "pct_chg": "3.4",
                        "breadth": "18",
                        "up_count": "12",
                        "down_count": "5",
                        "flat_count": "1",
                        "lead_names": "示例A,示例B",
                        "leader_change_pct": "6.7",
                        "time": "2026-06-25 10:31:00",
                    },
                    {"name": "机器人", "change_pct": "1.2", "latest_quote_time": "2026-06-25 09:30:00"},
                ]

        adapter = AStockDataAdapter(provider=Provider(), now_fn=lambda: datetime(2026, 6, 25, 10, 32))
        result = adapter.sectors()

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["sectors"][0]["name"], "锂电池")
        self.assertEqual(result["sectors"][0]["breadth"], 18)
        self.assertEqual(result["sectors"][0]["up_count"], 12)
        self.assertEqual(result["sectors"][0]["down_count"], 5)
        self.assertEqual(result["sectors"][0]["flat_count"], 1)
        self.assertEqual(result["sectors"][0]["lead_names"], ["示例A", "示例B"])
        self.assertEqual(result["sectors"][0]["leader_change_pct"], 6.7)
        self.assertFalse(result["sectors"][0]["stale"])
        self.assertTrue(result["sectors"][1]["stale"])
        self.assertIsNone(result["sectors"][1]["up_count"])
        self.assertIsNone(result["sectors"][1]["breadth"])

        class EmptyProvider:
            def sectors(self, timeout: float) -> list[dict]:
                return []

        self.assertEqual(AStockDataAdapter(provider=EmptyProvider()).sectors()["status"], "empty")

    def test_sectors_preserve_degraded_upstream_metadata(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class ProviderRows(list):
            status = "degraded"
            source = "a-stock-data/hybrid-sector"
            reason = "部分板块数据不可用。"

        class Provider:
            def sectors(self, timeout: float) -> list[dict]:
                return ProviderRows(
                    [
                        {
                            "name": "锂电池",
                            "change_pct": 2.1,
                            "latest_quote_time": "2026-06-25 10:31:00",
                        }
                    ]
                )

        adapter = AStockDataAdapter(provider=Provider(), now_fn=lambda: datetime(2026, 6, 25, 10, 32))

        result = adapter.sectors()

        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["source"], "a-stock-data/hybrid-sector")
        self.assertEqual(result["reason"], "部分板块数据不可用。")

    def test_sectors_fail_closed_for_unknown_upstream_status(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class ProviderRows(list):
            status = "partial"
            source = "a-stock-data/experimental-sector"
            reason = "上游返回未识别状态。"

        class Provider:
            def sectors(self, timeout: float) -> list[dict]:
                return ProviderRows(
                    [
                        {
                            "name": "机器人",
                            "change_pct": 1.3,
                            "latest_quote_time": "2026-06-25 10:31:00",
                        }
                    ]
                )

        adapter = AStockDataAdapter(provider=Provider(), now_fn=lambda: datetime(2026, 6, 25, 10, 32))

        result = adapter.sectors()

        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["source"], "a-stock-data/experimental-sector")
        self.assertEqual(result["reason"], "上游返回未识别状态。")

    def test_sectors_fail_closed_for_failed_or_disabled_upstream(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class ProviderRows(list):
            source = "a-stock-data/sector-provider"
            reason = "板块上游不可用。"

            def __init__(self, status: str) -> None:
                super().__init__([{"name": "锂电池", "latest_quote_time": "2026-06-25 10:31:00"}])
                self.status = status

        class Provider:
            def __init__(self, status: str) -> None:
                self.status = status

            def sectors(self, timeout: float) -> list[dict]:
                return ProviderRows(self.status)

        for upstream_status in ("failed", "disabled"):
            with self.subTest(upstream_status=upstream_status):
                result = AStockDataAdapter(provider=Provider(upstream_status)).sectors()

                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["sectors"], [])
                self.assertEqual(result["source"], "a-stock-data/sector-provider")
                self.assertEqual(result["reason"], "板块上游不可用。")

    def test_sectors_preserve_empty_upstream_reason(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class ProviderRows(list):
            status = "empty"
            source = "a-stock-data/sector-provider"
            reason = "当前无可用板块快照。"

        class Provider:
            def sectors(self, timeout: float) -> list[dict]:
                return ProviderRows()

        result = AStockDataAdapter(provider=Provider()).sectors()

        self.assertEqual(result["status"], "empty")
        self.assertEqual(result["source"], "a-stock-data/sector-provider")
        self.assertEqual(result["reason"], "当前无可用板块快照。")

    def test_sectors_preserve_upstream_metadata_when_rows_have_no_name(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class ProviderRows(list):
            status = "empty"
            source = "a-stock-data/sector-provider"
            reason = "板块行缺少名称。"

        class Provider:
            def sectors(self, timeout: float) -> list[dict]:
                return ProviderRows([{"change_pct": 1.2}])

        result = AStockDataAdapter(provider=Provider()).sectors()

        self.assertEqual(result["status"], "empty")
        self.assertEqual(result["source"], "a-stock-data/sector-provider")
        self.assertEqual(result["reason"], "板块行缺少名称。")

    def test_sectors_propagate_stale_upstream_status(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class ProviderRows(list):
            status = "stale"
            source = "a-stock-data/sector-cache"
            reason = "板块缓存尚未刷新。"

        class Provider:
            def sectors(self, timeout: float) -> list[dict]:
                return ProviderRows(
                    [
                        {
                            "name": "锂电池",
                            "change_pct": 2.1,
                            "latest_quote_time": "2026-06-25 10:31:00",
                        }
                    ]
                )

        adapter = AStockDataAdapter(provider=Provider(), now_fn=lambda: datetime(2026, 6, 25, 10, 32))

        result = adapter.sectors()

        self.assertEqual(result["status"], "stale")
        self.assertEqual(result["source"], "a-stock-data/sector-cache")
        self.assertEqual(result["reason"], "板块缓存尚未刷新。")

    def test_success_payload_exposes_actual_fallback_source(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter

        class Provider:
            def quote(self, codes: list[str], timeout: float) -> list[dict]:
                return [
                    {
                        "code": "300390",
                        "price": 12.3,
                        "latest_quote_time": "2026-06-25 10:31:00",
                        "source": "a-stock-data/tencent",
                    }
                ]

            def sectors(self, timeout: float) -> list[dict]:
                return [
                    {
                        "name": "锂电池",
                        "change_pct": 2.1,
                        "latest_quote_time": "2026-06-25 10:31:00",
                        "source": "a-stock-data/local-sector-cache",
                    }
                ]

        adapter = AStockDataAdapter(provider=Provider(), now_fn=lambda: datetime(2026, 6, 25, 10, 32))

        self.assertEqual(adapter.quote(["300390"])["source"], "a-stock-data/tencent")
        self.assertEqual(adapter.sectors()["source"], "a-stock-data/local-sector-cache")

    def test_factory_returns_a_stock_data_adapter_only_when_configured(self) -> None:
        import qq_bot.config as config
        import qq_bot.realtime_adapters as adapters

        with patch.dict(os.environ, {"QQ_BOT_REALTIME_SOURCE": "a-stock-data"}):
            importlib.reload(config)
            importlib.reload(adapters)
            self.assertIsInstance(adapters.create_realtime_adapter(), adapters.AStockDataAdapter)

        with patch.dict(os.environ, {"QQ_BOT_REALTIME_SOURCE": "local"}):
            importlib.reload(config)
            importlib.reload(adapters)
            self.assertIsInstance(adapters.create_realtime_adapter(), adapters.DisabledRealtimeAdapter)

    def test_tencent_fallback_provider_parses_quote_time_and_fields(self) -> None:
        from qq_bot.realtime_adapters import _TencentAStockDataProvider

        sample = (
            'v_sz300390="51~天华新能~300390~87.70~94.98~95.00~458610~189248~269258~'
            '87.68~2~87.67~136~87.66~9~87.65~18~87.64~9~87.70~46~87.71~77~'
            '87.72~32~87.74~3~87.75~13~~20260626112030~-7.28~-7.66~97.35~'
            '87.65~87.70/458610/4227612219~458610~422761~6.82~55.64~~97.35~'
            '87.65~10.21~589.58~728.57~5.90~113.98~75.98~1.45~3~92.18~18.80~181.15";'
        )
        calls: list[str] = []

        class Response:
            def read(self) -> bytes:
                return sample.encode("gbk")

        def fake_urlopen(request, timeout: float) -> Response:
            calls.append(request.full_url)
            return Response()

        provider = _TencentAStockDataProvider(urlopen=fake_urlopen)
        rows = provider.quote(["300390"], timeout=1)

        self.assertEqual(calls[0], "https://qt.gtimg.cn/q=sz300390")
        self.assertEqual(rows[0]["code"], "300390")
        self.assertEqual(rows[0]["name"], "天华新能")
        self.assertEqual(rows[0]["price"], 87.7)
        self.assertEqual(rows[0]["change_pct"], -7.66)
        self.assertEqual(rows[0]["latest_quote_time"], "2026-06-26 11:20:30")
        self.assertEqual(rows[0]["source"], "a-stock-data/tencent")

    def test_fallback_provider_preserves_invalid_numeric_quality(self) -> None:
        from qq_bot.realtime_adapters import AStockDataAdapter, _TencentAStockDataProvider

        values = [""] * 53
        values[1] = "天华新能"
        values[2] = "300390"
        values[3] = "Infinity"
        values[30] = "20260625103100"
        values[32] = "NaN"
        values[36] = "Infinity"
        values[37] = "-Infinity"
        sample = f'v_sz300390="{"~".join(values)}";'

        class Response:
            def read(self) -> bytes:
                return sample.encode("gbk")

        provider = _TencentAStockDataProvider(urlopen=lambda request, timeout: Response())
        rows = provider.quote(["300390"], timeout=1)

        self.assertIsNone(rows[0]["price"])
        self.assertIsNone(rows[0]["change_pct"])
        self.assertIsNone(rows[0]["amount"])
        self.assertIsNone(rows[0]["volume"])
        self.assertIn("invalid_numeric", rows[0]["quality_flags"])

        result = AStockDataAdapter(
            provider=provider,
            now_fn=lambda: datetime(2026, 6, 25, 10, 32),
        ).quote(["300390"])
        self.assertEqual(result["status"], "degraded")
        self.assertIn("invalid_numeric", result["quality_flags"])

    def test_eastmoney_provider_preserves_invalid_numeric_quality(self) -> None:
        from qq_bot.realtime_adapters import _TencentAStockDataProvider

        payload = {
            "data": {
                "diff": [
                    {
                        "f14": "医药",
                        "f3": float("inf"),
                        "f104": float("nan"),
                        "f105": float("inf"),
                        "f106": float("-inf"),
                        "f136": "Infinity",
                    }
                ]
            }
        }

        class Response:
            def read(self) -> bytes:
                import json

                return json.dumps(payload).encode("utf-8")

        provider = _TencentAStockDataProvider(urlopen=lambda request, timeout: Response())
        row = provider.sectors(timeout=1)[0]

        self.assertIsNone(row["change_pct"])
        self.assertIsNone(row["up_count"])
        self.assertIsNone(row["down_count"])
        self.assertIsNone(row["flat_count"])
        self.assertIsNone(row["breadth"])
        self.assertIsNone(row["leader_change_pct"])
        self.assertIn("quality_flags", row)
        self.assertIn("invalid_numeric", row["quality_flags"])

    def test_tencent_fallback_provider_reads_push2delay_sector_rows(self) -> None:
        from qq_bot.realtime_adapters import _TencentAStockDataProvider

        payload = {
            "rc": 0,
            "data": {
                "diff": [
                    {
                        "f14": "橡胶助剂",
                        "f3": 6.04,
                        "f104": 12,
                        "f105": 3,
                        "f106": 1,
                        "f128": "备用龙头",
                        "f140": "彤程新材",
                        "f136": 8.75,
                    },
                    {"f14": "机器人", "f3": 3.21, "f104": 8, "f105": 1, "f106": 2},
                ]
            },
        }
        calls: list[str] = []

        class Response:
            def read(self) -> bytes:
                import json

                return json.dumps(payload).encode("utf-8")

        def fake_urlopen(request, timeout: float) -> Response:
            calls.append(request.full_url)
            return Response()

        provider = _TencentAStockDataProvider(urlopen=fake_urlopen)
        rows = provider.sectors(timeout=1)

        self.assertIn("push2delay.eastmoney.com", calls[0])
        self.assertIn("f128", calls[0])
        self.assertIn("f136", calls[0])
        self.assertIn("f140", calls[0])
        self.assertEqual(rows[0]["name"], "橡胶助剂")
        self.assertEqual(rows[0]["change_pct"], 6.04)
        self.assertEqual(rows[0]["up_count"], 12)
        self.assertEqual(rows[0]["down_count"], 3)
        self.assertEqual(rows[0]["flat_count"], 1)
        self.assertEqual(rows[0]["breadth"], 16)
        self.assertEqual(rows[0]["lead_names"], ["彤程新材"])
        self.assertEqual(rows[0]["leader_change_pct"], 8.75)
        self.assertEqual(rows[0]["latest_quote_time"], "")
        self.assertTrue(rows[0]["fetch_time"])
        self.assertEqual(rows[0]["source"], "a-stock-data/eastmoney-sector")


if __name__ == "__main__":
    unittest.main()
