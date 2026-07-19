from __future__ import annotations

from datetime import datetime
import unittest

import pandas as pd


TENCENT_ROW = (
    'v_sz300390="51~天华新能~300390~87.70~94.98~95.00~458610~189248~269258~'
    '87.68~2~87.67~136~87.66~9~87.65~18~87.64~9~87.70~46~87.71~77~'
    '87.72~32~87.74~3~87.75~13~~20260626112030~-7.28~-7.66~97.35~'
    '87.65~87.70/458610/4227612219~458610~422761~6.82~55.64~~97.35~'
    '87.65~10.21~589.58~728.57~5.90~113.98~75.98~1.45~3~92.18~18.80~181.15";'
)


class TencentQuoteClientTest(unittest.TestCase):
    def test_batches_and_parses_rich_quote_fields(self) -> None:
        from qq_bot.market_data_clients import TencentQuoteClient

        calls: list[str] = []

        class Response:
            def read(self) -> bytes:
                return TENCENT_ROW.encode("gbk")

        def fake_urlopen(request, timeout: float):
            calls.append(request.full_url)
            return Response()

        client = TencentQuoteClient(
            urlopen=fake_urlopen,
            batch_size=1,
            retries=1,
            now_fn=lambda: datetime(2026, 6, 26, 11, 20, 31),
        )
        rows = client.quote(["300390", "bad"])

        self.assertEqual(calls, ["https://qt.gtimg.cn/q=sz300390"])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["code"], "300390")
        self.assertEqual(row["last_close"], 94.98)
        self.assertEqual(row["open"], 95.0)
        self.assertEqual(row["high"], 97.35)
        self.assertEqual(row["low"], 87.65)
        self.assertEqual(row["turnover_pct"], 6.82)
        self.assertEqual(row["pe_ttm"], 55.64)
        self.assertEqual(row["market_cap"], 589.58 * 100_000_000)
        self.assertEqual(row["pb"], 5.90)
        self.assertEqual(row["volume_ratio"], 1.45)
        self.assertEqual(row["latest_quote_time"], "2026-06-26 11:20:30")
        self.assertEqual(row["fetched_at"], "2026-06-26 11:20:31")
        self.assertEqual(row["source"], "a-stock-data/tencent")

    def test_retries_transient_failure_and_ignores_malformed_rows(self) -> None:
        from qq_bot.market_data_clients import TencentQuoteClient

        attempts = 0

        class Response:
            def read(self) -> bytes:
                return b'v_bad="too~short";'

        def flaky_urlopen(request, timeout: float):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise TimeoutError("temporary")
            return Response()

        client = TencentQuoteClient(urlopen=flaky_urlopen, retries=2)
        self.assertEqual(client.quote(["300390"]), [])
        self.assertEqual(attempts, 2)


class MootdxMarketClientTest(unittest.TestCase):
    def test_falls_back_to_dynamic_server_when_static_server_rejects_bars(self) -> None:
        from qq_bot.market_data_clients import MootdxMarketClient

        class SocketContext:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class BrokenQuotes:
            def bars(self, **kwargs):
                raise RuntimeError("calling function error")

        class WorkingQuotes:
            calls = 0

            def bars(self, **kwargs):
                self.calls += 1
                return pd.DataFrame(
                    [
                        {
                            "open": 10.0,
                            "close": 10.5,
                            "high": 10.8,
                            "low": 9.9,
                            "vol": 1000,
                            "amount": 10500,
                            "datetime": "2026-07-10 15:00",
                        }
                    ]
                )

        working = WorkingQuotes()
        factory_calls: list[dict[str, object]] = []

        def fake_factory(**kwargs):
            factory_calls.append(dict(kwargs))
            return BrokenQuotes() if "server" in kwargs else working

        client = MootdxMarketClient(
            servers=[("reachable-but-broken", 7709)],
            socket_create_connection=lambda *args, **kwargs: SocketContext(),
            quotes_factory=fake_factory,
        )

        first = client.daily_bars(["000001"], offset=30)
        second = client.daily_bars(["000001"], offset=30)

        self.assertEqual(first["000001"][0]["date"], "2026-07-10")
        self.assertEqual(second, first)
        self.assertEqual(working.calls, 1)
        self.assertIn("server", factory_calls[0])
        self.assertNotIn("server", factory_calls[1])

    def test_health_checks_a_real_bar_instead_of_only_an_open_port(self) -> None:
        from qq_bot.market_data_clients import MootdxMarketClient

        class SocketContext:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class BrokenQuotes:
            def bars(self, **kwargs):
                raise RuntimeError("calling function error")

        class WorkingQuotes:
            def bars(self, **kwargs):
                return pd.DataFrame([{"datetime": "2026-07-10 15:00", "open": 1, "high": 1, "low": 1, "close": 1}])

        client = MootdxMarketClient(
            servers=[("reachable-but-broken", 7709)],
            socket_create_connection=lambda *args, **kwargs: SocketContext(),
            quotes_factory=lambda **kwargs: BrokenQuotes() if "server" in kwargs else WorkingQuotes(),
        )

        result = client.health()

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["connection_mode"], "dynamic")

    def test_probes_servers_in_order_and_normalizes_bars_and_depth(self) -> None:
        from qq_bot.market_data_clients import MootdxMarketClient

        probes: list[tuple[str, int]] = []

        class SocketContext:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_socket(address, timeout: float):
            probes.append(address)
            if address[0] == "bad":
                raise OSError("offline")
            return SocketContext()

        class Quotes:
            def bars(self, *, symbol: str, category: int, offset: int):
                return pd.DataFrame(
                    [
                        {
                            "open": 10.0,
                            "close": 10.5,
                            "high": 10.8,
                            "low": 9.9,
                            "vol": 1000,
                            "amount": 10500,
                            "datetime": "2026-06-26 15:00",
                        }
                    ]
                )

            def quotes(self, *, symbol: list[str]):
                return pd.DataFrame(
                    [
                        {
                            "code": "300390",
                            "name": "天华新能",
                            "price": 10.5,
                            "servertime": "2026-06-26 14:59:58",
                            "bid1": 10.49,
                            "ask1": 10.51,
                            "bid_vol1": 12,
                            "ask_vol1": 18,
                        }
                    ]
                )

        factories: list[dict[str, object]] = []

        def fake_factory(**kwargs):
            factories.append(dict(kwargs))
            return Quotes()

        client = MootdxMarketClient(
            servers=[("bad", 7709), ("good", 7709)],
            socket_create_connection=fake_socket,
            quotes_factory=fake_factory,
            now_fn=lambda: datetime(2026, 6, 26, 15, 0, 1),
        )

        bars = client.daily_bars(["300390"], offset=2)
        depth = client.order_book("300390")

        self.assertEqual(probes[:2], [("bad", 7709), ("good", 7709)])
        self.assertEqual(
            factories,
            [
                {
                    "market": "std",
                    "server": ("good", 7709),
                    "timeout": 2.0,
                    "auto_retry": False,
                    "raise_exception": True,
                }
            ],
        )
        self.assertEqual(bars["300390"][0]["date"], "2026-06-26")
        self.assertEqual(bars["300390"][0]["source"], "a-stock-data/mootdx")
        self.assertEqual(depth["bid_levels"][0], {"price": 10.49, "volume": 12})
        self.assertEqual(depth["ask_levels"][0], {"price": 10.51, "volume": 18})

    def test_missing_dependency_is_reported_without_import_crash(self) -> None:
        from qq_bot.market_data_clients import MootdxMarketClient

        class SocketContext:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        client = MootdxMarketClient(
            servers=[("good", 7709)],
            socket_create_connection=lambda *args, **kwargs: SocketContext(),
            quotes_factory=lambda **_: (_ for _ in ()).throw(ModuleNotFoundError("mootdx")),
        )
        result = client.health()

        self.assertEqual(result["status"], "failed")
        self.assertIn("mootdx", result["reason"])


class HybridMarketDataServiceTest(unittest.TestCase):
    def test_legacy_astock_adapter_provider_uses_hybrid_fallback(self) -> None:
        from unittest.mock import patch
        import qq_bot.realtime_adapters as adapters
        import qq_bot.hybrid_market_data as hybrid_module

        class Hybrid:
            def quotes(self, codes: list[str]) -> dict:
                return {"status": "ok", "quotes": {"300390": {"code": "300390", "price": 10.5}}}

        with patch.object(hybrid_module, "create_hybrid_market_data_service", return_value=Hybrid()), patch.object(
            adapters._TencentAStockDataProvider,
            "quote",
            return_value=[],
        ):
            with patch.object(adapters.importlib, "import_module", side_effect=ModuleNotFoundError("a_stock_data")):
                provider = adapters._ImportAStockDataProvider()
            rows = provider.quote(["300390"], timeout=1)

        self.assertEqual(rows[0]["code"], "300390")
        self.assertEqual(rows[0]["price"], 10.5)

    def test_tencent_is_primary_and_mootdx_fills_only_missing_codes(self) -> None:
        from qq_bot.hybrid_market_data import HybridMarketDataService

        class Tencent:
            def quote(self, codes: list[str]) -> list[dict]:
                return [{"code": "300390", "price": 10.5, "source": "a-stock-data/tencent"}]

            def health(self) -> dict:
                return {"status": "ok", "source": "a-stock-data/tencent"}

        class Mootdx:
            requested: list[str] = []

            def quote(self, codes: list[str]) -> list[dict]:
                self.requested = codes
                return [{"code": "600519", "price": 1500.0, "source": "a-stock-data/mootdx"}]

            def daily_bars(self, codes: list[str], offset: int = 10) -> dict:
                return {}

            def order_book(self, code: str) -> dict:
                return {"code": code, "status": "ok"}

            def health(self) -> dict:
                return {"status": "ok", "source": "a-stock-data/mootdx"}

        mootdx = Mootdx()
        service = HybridMarketDataService(
            tencent=Tencent(),
            mootdx=mootdx,
            now_fn=lambda: datetime(2026, 6, 26, 15, 0, 1),
        )
        result = service.quotes(["300390", "600519"])

        self.assertEqual(result["status"], "ok")
        self.assertEqual(mootdx.requested, ["600519"])
        self.assertEqual(result["quotes"]["300390"]["source"], "a-stock-data/tencent")
        self.assertEqual(result["quotes"]["600519"]["source"], "a-stock-data/mootdx")
        self.assertTrue(result["quotes"]["600519"]["fallback_used"])

    def test_total_failure_returns_structured_result(self) -> None:
        from qq_bot.hybrid_market_data import HybridMarketDataService

        class Broken:
            def quote(self, codes: list[str]) -> list[dict]:
                raise TimeoutError("offline")

            def health(self) -> dict:
                return {"status": "failed", "reason": "offline"}

        result = HybridMarketDataService(tencent=Broken(), mootdx=Broken()).quotes(["300390"])

        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["quotes"], {})
        self.assertIn("offline", result["reason"])


if __name__ == "__main__":
    unittest.main()
