from __future__ import annotations

from unittest import TestCase

from qq_bot.research_data.limit_up_sentiment import LimitUpSentimentAdapter


class _Response:
    status_code = 200

    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def json(self) -> dict:
        return self._payload


class _Session:
    def get(self, _url: str, **_kwargs) -> _Response:
        return _Response(
            {
                "errocode": 0,
                "data": [
                    {
                        "code": "000001",
                        "name": "平安银行",
                        "reason": "银行+业绩预增",
                        "close": "12.50",
                        "zhangfu": "10.03",
                        "huanshou": "5.2",
                        "chengjiaoe": "3200000000",
                    }
                ],
            }
        )


class _Requester:
    def get_json(self, url: str, **_kwargs) -> dict:
        if url.endswith("getTopicZTPool"):
            return {
                "data": {
                    "pool": [
                        {
                            "c": "000001",
                            "n": "平安银行",
                            "p": 12500,
                            "zdp": 10.03,
                            "amount": 3200000000,
                            "fund": 260000000,
                            "lbc": 2,
                            "zbc": 1,
                            "hybk": "银行",
                        },
                        {
                            "c": "000002",
                            "n": "万科A",
                            "p": 8500,
                            "zdp": 9.98,
                            "amount": 1800000000,
                            "fund": 90000000,
                            "lbc": 1,
                            "zbc": 0,
                            "hybk": "房地产",
                        },
                    ]
                }
            }
        if url.endswith("getTopicZBPool"):
            return {
                "data": {
                    "pool": [
                        {
                            "c": "000003",
                            "n": "测试炸板",
                            "p": 10300,
                            "zdp": 4.1,
                            "amount": 900000000,
                            "zbc": 3,
                            "hybk": "银行",
                        }
                    ]
                }
            }
        if url.endswith("getTopicDTPool"):
            return {
                "data": {
                    "pool": [
                        {
                            "c": "000004",
                            "n": "测试跌停",
                            "p": 6300,
                            "zdp": -9.99,
                            "amount": 300000000,
                            "hybk": "房地产",
                        }
                    ]
                }
            }
        if url.endswith("getYesterdayZTPool"):
            return {
                "data": {
                    "pool": [
                        {"c": "000001", "n": "平安银行", "zdp": 10.03, "ylbc": 1, "hybk": "银行"},
                        {"c": "000005", "n": "昨日涨停", "zdp": -1.2, "ylbc": 1, "hybk": "银行"},
                    ]
                }
            }
        raise AssertionError(url)


class LimitUpSentimentAdapterTest(TestCase):
    def test_uses_endpoint_specific_sort_and_page_size(self) -> None:
        class CapturingRequester(_Requester):
            calls: dict[str, dict] = {}

            def get_json(self, url: str, **kwargs) -> dict:
                self.calls[url.rsplit("/", 1)[-1]] = dict(kwargs.get("params") or {})
                return super().get_json(url, **kwargs)

        requester = CapturingRequester()
        LimitUpSentimentAdapter(requester, _Session()).fetch("2026-07-10")

        self.assertEqual(requester.calls["getTopicZTPool"]["sort"], "fbt:asc")
        self.assertEqual(requester.calls["getTopicZBPool"]["pagesize"], "5000")
        self.assertEqual(requester.calls["getTopicDTPool"]["sort"], "fund:asc")
        self.assertEqual(requester.calls["getYesterdayZTPool"]["sort"], "zs:desc")
        self.assertEqual(requester.calls["getYesterdayZTPool"]["pagesize"], "5000")

    def test_normalizes_five_pools_and_computes_market_sentiment(self) -> None:
        evidence = LimitUpSentimentAdapter(_Requester(), _Session()).fetch("2026-07-10")

        self.assertEqual(evidence.status, "ok")
        self.assertEqual(evidence.as_of, "2026-07-10")
        self.assertEqual(len(evidence.records), 6)
        limit_up = next(item for item in evidence.records if item["pool_type"] == "limit_up")
        self.assertEqual(limit_up["code"], "000001")
        self.assertEqual(limit_up["price"], 12.5)
        self.assertEqual(limit_up["amount_yuan"], 3200000000.0)
        self.assertEqual(limit_up["seal_amount_yuan"], 260000000.0)
        self.assertEqual(limit_up["board_count"], 2)
        self.assertEqual(limit_up["open_board_count"], 1)
        self.assertEqual(limit_up["reason"], "银行+业绩预增")
        self.assertEqual(limit_up["concepts"], ["银行", "业绩预增"])

        metrics = evidence.metadata["metrics"]
        self.assertEqual(metrics["limit_up_count"], 2)
        self.assertEqual(metrics["open_board_count"], 1)
        self.assertAlmostEqual(metrics["open_board_rate_pct"], 33.33, places=2)
        self.assertEqual(metrics["limit_down_count"], 1)
        self.assertEqual(metrics["previous_limit_up_count"], 2)
        self.assertAlmostEqual(metrics["previous_promotion_rate_pct"], 50.0)
        self.assertEqual(metrics["leading_stocks"][0]["code"], "000001")
        self.assertEqual(metrics["leading_themes"][0]["theme"], "银行")
        self.assertEqual(metrics["confidence"], "high")

    def test_schema_drift_degrades_only_sentiment_layer(self) -> None:
        class BrokenRequester(_Requester):
            def get_json(self, url: str, **_kwargs) -> dict:
                if url.endswith("getTopicZBPool"):
                    return {"data": {"unexpected": []}}
                return super().get_json(url, **_kwargs)

        evidence = LimitUpSentimentAdapter(BrokenRequester(), _Session()).fetch("2026-07-10")

        self.assertEqual(evidence.status, "degraded")
        self.assertIn("open_board_schema_drift", evidence.quality_flags)
        self.assertEqual(evidence.metadata["metrics"]["confidence"], "low")
        self.assertGreater(len(evidence.records), 0)
