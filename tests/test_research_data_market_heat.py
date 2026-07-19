from __future__ import annotations

from unittest import TestCase

from qq_bot.research_data.concept_hit import ConceptHitAdapter
from qq_bot.research_data.investor_interaction import InvestorInteractionAdapter
from qq_bot.research_data.market_heat import MarketHeatAdapter


class _Response:
    status_code = 200

    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def json(self) -> dict:
        return self._payload


class _Session:
    def post(self, url: str, **kwargs) -> _Response:
        if url.endswith("getCurrentLatest"):
            return _Response(
                {
                    "data": {
                        "calcTime": "2026-07-10 14:30:00",
                        "marketAllCount": 5500,
                        "srcSecurityCode": "SZ000977",
                        "rank": 8,
                        "rankChange": 12,
                    }
                }
            )
        if url.endswith("getHotStockRankList"):
            return _Response(
                {
                    "data": [
                        {
                            "calcTime": "2026-07-10 14:30:00",
                            "srcSecurityCode": "SZ000977",
                            "conceptName": "算力概念",
                            "conceptId": "BK1134",
                            "hitCount": 2943,
                        }
                    ]
                }
            )
        if url.endswith("queryKeyboardInfo"):
            return _Response({"data": [{"stockCode": "000977", "shortName": "浪潮信息", "secid": "gssz0000977"}]})
        if url.endswith("company/question"):
            return _Response(
                {
                    "rows": [
                        {
                            "indexId": "123456",
                            "mainContent": "请问订单情况？联系 test@example.com",
                            "attachedContent": "公司订单正常，电话 13800138000 仅为示例。",
                            "pubDate": 1783650000000,
                            "attachedPubDate": 1783653600000,
                            "stockCode": "000977",
                            "companyShortName": "浪潮信息",
                            "authorName": "不应保存的用户昵称",
                        }
                    ]
                }
            )
        raise AssertionError(url)


class _Requester:
    def get_json(self, url: str, **_kwargs) -> dict:
        if url.endswith("ulist.np/get"):
            return {"data": {"diff": [{"f12": "000977", "f14": "浪潮信息", "f2": 89.52, "f3": 4.11}]}}
        if url.endswith("slist/get"):
            return {
                "data": {
                    "diff": [
                        {"f12": "BK1134", "f14": "算力概念", "f3": 2.8, "f128": "中科曙光"},
                        {"f12": "BK0736", "f14": "计算机设备", "f3": 1.2, "f128": "浪潮信息"},
                    ]
                }
            }
        raise AssertionError(url)


class _QuoteFailingRequester(_Requester):
    def get_json(self, url: str, **kwargs) -> dict:
        if url.endswith("ulist.np/get"):
            raise RuntimeError("proxy_disconnected")
        return super().get_json(url, **kwargs)


class MarketHeatResearchDataTest(TestCase):
    def test_market_heat_normalizes_rank_change_score_concepts_and_price(self) -> None:
        evidence = MarketHeatAdapter(_Requester(), _Session()).fetch("000977")

        self.assertEqual(evidence.status, "ok")
        row = evidence.records[0]
        self.assertEqual(row["code"], "000977")
        self.assertEqual(row["name"], "浪潮信息")
        self.assertEqual(row["rank"], 8)
        self.assertEqual(row["rank_change"], 12)
        self.assertGreater(row["popularity_score"], 99)
        self.assertEqual(row["price"], 89.52)
        self.assertEqual(row["concept_labels"], ["算力概念"])
        self.assertEqual(row["source_date"], "2026-07-10")
        self.assertIn("attention_not_causality", evidence.quality_flags)

    def test_market_heat_keeps_rank_when_optional_quote_enrichment_fails(self) -> None:
        evidence = MarketHeatAdapter(_QuoteFailingRequester(), _Session()).fetch("000977")

        self.assertEqual(evidence.status, "ok")
        row = evidence.records[0]
        self.assertEqual(row["code"], "000977")
        self.assertEqual(row["rank"], 8)
        self.assertEqual(row["concept_labels"], ["算力概念"])
        self.assertEqual(row["price"], 0.0)
        self.assertIn("quote_enrichment_unavailable", evidence.quality_flags)

    def test_investor_interaction_keeps_company_reply_and_redacts_identifiers(self) -> None:
        evidence = InvestorInteractionAdapter(_Session()).fetch("000977")

        self.assertEqual(evidence.status, "ok")
        row = evidence.records[0]
        self.assertEqual(row["code"], "000977")
        self.assertEqual(row["name"], "浪潮信息")
        self.assertIn("订单", row["question"])
        self.assertIn("公司订单正常", row["answer"])
        self.assertIn("[已脱敏]", row["question"])
        self.assertIn("[已脱敏]", row["answer"])
        self.assertTrue(row["source_link"].endswith("questionId=123456"))
        self.assertNotIn("author", row)
        self.assertNotIn("用户昵称", str(evidence.to_dict()))

    def test_concept_hit_combines_membership_and_popularity_heat(self) -> None:
        evidence = ConceptHitAdapter(_Requester(), _Session()).fetch("000977")

        self.assertEqual(evidence.status, "ok")
        self.assertEqual(evidence.metadata["confidence"], "high")
        concept = next(item for item in evidence.records if item["name"] == "算力概念")
        self.assertEqual(concept["board_code"], "BK1134")
        self.assertEqual(concept["heat"], 2943)
        self.assertEqual(concept["lead_stock"], "中科曙光")
        self.assertIn("算力", concept["aliases"])
