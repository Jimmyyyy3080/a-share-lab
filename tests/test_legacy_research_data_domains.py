from __future__ import annotations

import unittest
import pandas as pd

from qq_bot.research_data.announcements import normalize_announcements, normalize_org_map
from qq_bot.research_data.capital_flow import normalize_fund_flow, normalize_margin
from qq_bot.research_data.corporate_events import (
    normalize_block_trades,
    normalize_dividends,
    normalize_shareholders,
    normalize_unlocks,
)
from qq_bot.research_data.dragon_tiger_detail import normalize_dragon_tiger_seats
from qq_bot.research_data.financials import normalize_mootdx_finance, normalize_sina_statements
from qq_bot.research_data.industry import IndustryAdapter, normalize_industry_membership, normalize_industry_ranking
from qq_bot.research_data.news import normalize_global_news, normalize_stock_news_jsonp
from qq_bot.research_data.reports import normalize_reports


class ResearchDataDomainsTest(unittest.TestCase):
    def test_cninfo_org_map_and_announcement_metadata(self) -> None:
        mapping = normalize_org_map(
            {"stockList": [{"code": "601318", "orgId": "9900002221"}, {"code": "300390", "orgId": "gssz0300390"}]}
        )
        rows = normalize_announcements(
            {
                "announcements": [
                    {
                        "announcementId": "123",
                        "announcementTitle": "2025 年年度报告",
                        "announcementTypeName": "年度报告",
                        "announcementTime": 1782432000000,
                    }
                ]
            }
        )

        self.assertEqual(mapping["601318"], "9900002221")
        self.assertEqual(rows[0]["date"], "2026-06-26")
        self.assertIn("annoId=123", rows[0]["url"])

    def test_financials_keep_explicit_periods_for_mootdx_and_sina(self) -> None:
        mootdx = normalize_mootdx_finance(
            {"report_date": "20260331", "eps": "0.52", "roe": "8.1", "profit": "120000000", "income": "900000000"}
        )
        sina = normalize_sina_statements(
            {
                "result": {
                    "data": {
                        "report_list": {
                            "20260331": {
                                "data": [
                                    {"item_title": "净利润", "item_value": "120000000", "item_tongbi": "5.2"}
                                ]
                            }
                        }
                    }
                }
            },
            statement_type="income",
        )

        self.assertEqual(mootdx[0]["report_period"], "2026-03-31")
        self.assertEqual(mootdx[0]["eps"], 0.52)
        self.assertEqual(sina[0]["report_period"], "2026-03-31")
        self.assertEqual(sina[0]["items"]["净利润_yoy"], 5.2)

    def test_mootdx_dataframe_uses_native_field_names_and_computed_ratios(self) -> None:
        rows = normalize_mootdx_finance(
            pd.DataFrame(
                [
                    {
                        "updated_date": 20260424,
                        "jinglirun": 120000000,
                        "zhuyingshouru": 900000000,
                        "zongguben": 200000000,
                        "jingzichan": 1000000000,
                        "meigujingzichan": 5.0,
                    }
                ]
            )
        )

        self.assertEqual(rows[0]["report_period"], "2026-03-31")
        self.assertEqual(rows[0]["report_period_basis"], "inferred_from_updated_date")
        self.assertEqual(rows[0]["eps"], 0.6)
        self.assertEqual(rows[0]["roe_pct"], 12.0)
        self.assertEqual(rows[0]["revenue_yuan"], 900000000.0)

    def test_capital_flow_normalizes_yuan_and_dates(self) -> None:
        flow = normalize_fund_flow({"data": {"klines": ["2026-06-26,100,20,30,40,10,0"]}})
        margin = normalize_margin(
            {
                "result": {
                    "data": [
                        {
                            "DATE": "2026-06-26 00:00:00",
                            "RZYE": "100000000",
                            "RZMRE": "20000000",
                            "RZCHE": "18000000",
                            "RQYE": "3000000",
                            "RQMCL": "1000",
                            "RQCHL": "900",
                            "RZRQYE": "103000000",
                        }
                    ]
                }
            }
        )

        self.assertEqual(flow[0]["main_net_yuan"], 100.0)
        self.assertEqual(flow[0]["date"], "2026-06-26")
        self.assertEqual(margin[0]["margin_balance_yuan"], 100000000.0)
        self.assertEqual(margin[0]["date"], "2026-06-26")

    def test_industry_ranking_and_membership_include_breadth_and_aliases(self) -> None:
        ranking = normalize_industry_ranking(
            {
                "data": {
                    "diff": [
                        {"f14": "电池", "f12": "BK1033", "f3": 2.5, "f104": 60, "f105": 20, "f140": "天华新能", "f136": 6.2}
                    ]
                }
            }
        )
        membership = normalize_industry_membership(
            {
                "data": {
                    "diff": {
                        "0": {"f14": "电池", "f12": "BK1033", "f3": 2.5, "f128": "天华新能"},
                        "1": {"f14": "锂电池", "f12": "BK0574", "f3": 1.8, "f128": "宁德时代"},
                    }
                }
            }
        )

        self.assertEqual(ranking[0]["breadth"], {"up_count": 60, "down_count": 20})
        self.assertEqual(membership["aliases"], ["电池", "锂电池"])
        self.assertEqual(membership["boards"][0]["board_code"], "BK1033")

    def test_reports_are_metadata_only_with_rating_and_eps_fields(self) -> None:
        rows = normalize_reports(
            {
                "data": [
                    {
                        "title": "盈利能力改善",
                        "publishDate": "2026-06-26 00:00:00",
                        "orgSName": "示例证券",
                        "infoCode": "AP20260626",
                        "emRatingName": "增持",
                        "predictThisYearEps": "1.2",
                        "predictNextYearEps": "1.5",
                        "predictNextTwoYearEps": "1.8",
                        "indvInduName": "电池",
                    }
                ]
            }
        )

        self.assertEqual(rows[0]["organization"], "示例证券")
        self.assertEqual(rows[0]["rating"], "增持")
        self.assertEqual(rows[0]["eps_forecast"]["next_year"], 1.5)
        self.assertTrue(rows[0]["metadata_only"])
        self.assertNotIn("pdf", rows[0])

    def test_corporate_events_normalize_block_holder_dividend_and_unlock(self) -> None:
        block = normalize_block_trades(
            {
                "result": {
                    "data": [
                        {
                            "TRADE_DATE": "2026-07-03 00:00:00",
                            "CLOSE_PRICE": "10",
                            "DEAL_PRICE": "9.5",
                            "DEAL_VOLUME": "100000",
                            "DEAL_AMT": "950000",
                            "BUYER_NAME": "机构专用",
                            "SELLER_NAME": "示例营业部",
                        }
                    ]
                }
            }
        )
        holders = normalize_shareholders(
            {
                "result": {
                    "data": [
                        {
                            "END_DATE": "2026-03-31 00:00:00",
                            "HOLDER_NUM": "12000",
                            "HOLDER_NUM_CHANGE": "-800",
                            "HOLDER_NUM_RATIO": "-6.25",
                            "AVG_FREE_SHARES": "5000",
                        }
                    ]
                }
            }
        )
        dividends = normalize_dividends(
            {
                "result": {
                    "data": [
                        {
                            "EX_DIVIDEND_DATE": "2026-06-20 00:00:00",
                            "PRETAX_BONUS_RMB": "0.25",
                            "TRANSFER_RATIO": "0.2",
                            "BONUS_RATIO": "0",
                            "ASSIGN_PROGRESS": "实施",
                        }
                    ]
                }
            }
        )
        unlocks = normalize_unlocks(
            {
                "result": {
                    "data": [
                        {
                            "FREE_DATE": "2026-08-01 00:00:00",
                            "FREE_TYPE": "首发限售",
                            "FREE_SHARES": "1000000",
                            "FREE_RATIO": "2.5",
                        }
                    ]
                }
            },
            upcoming=True,
        )

        self.assertEqual(block[0]["record_type"], "block_trade")
        self.assertEqual(block[0]["premium_pct"], -5.0)
        self.assertEqual(holders[0]["holder_num_change_pct"], -6.25)
        self.assertEqual(dividends[0]["progress"], "实施")
        self.assertTrue(unlocks[0]["is_upcoming"])

    def test_news_and_global_fast_news_strip_html_and_dates(self) -> None:
        stock_news = normalize_stock_news_jsonp(
            'jQuery_news({"result":{"cmsArticleWebOld":[{"title":"<em>AI</em>订单落地",'
            '"content":"<p>服务器业务增长</p>","date":"2026-07-03 09:30:00","mediaName":"示例财经",'
            '"url":"https://example.test/news"}]}});'
        )
        global_news = normalize_global_news(
            {
                "data": {
                    "fastNewsList": [
                        {
                            "title": "美股科技股走强",
                            "summary": "<b>半导体链条活跃</b>",
                            "showTime": "2026-07-03 08:00:00",
                        }
                    ]
                }
            }
        )

        self.assertEqual(stock_news[0]["title"], "AI订单落地")
        self.assertEqual(stock_news[0]["summary"], "服务器业务增长")
        self.assertEqual(global_news[0]["record_type"], "global_fast_news")
        self.assertEqual(global_news[0]["summary"], "半导体链条活跃")

    def test_dragon_tiger_seats_keep_side_amounts_and_institution_flag(self) -> None:
        rows = normalize_dragon_tiger_seats(
            {
                "result": {
                    "data": [
                        {
                            "TRADE_DATE": "2026-07-03 00:00:00",
                            "SECURITY_CODE": "000977",
                            "SECURITY_NAME_ABBR": "浪潮信息",
                            "OPERATEDEPT_NAME": "机构专用",
                            "OPERATEDEPT_CODE": "0",
                            "BUY": "120000000",
                            "SELL": "20000000",
                            "NET": "100000000",
                        }
                    ]
                }
            },
            side="buy",
        )

        self.assertEqual(rows[0]["seat_side"], "buy")
        self.assertTrue(rows[0]["is_institution"])
        self.assertEqual(rows[0]["net_yuan"], 100000000.0)

    def test_industry_snapshot_uses_fetch_date_when_source_has_no_date(self) -> None:
        class Requester:
            def get_json(self, url, **_kwargs):
                if "clist" in url:
                    return {"data": {"diff": [{"f14": "电池", "f12": "BK1033", "f3": 2.5}]}}
                return {"data": {"diff": []}}

        result = IndustryAdapter(Requester()).fetch("300390")

        self.assertRegex(result.as_of, r"^\d{4}-\d{2}-\d{2}$")
        self.assertIn("as_of_fetch_date", result.quality_flags)

    def test_empty_payloads_normalize_to_empty_records(self) -> None:
        self.assertEqual(normalize_announcements({}), [])
        self.assertEqual(normalize_fund_flow({}), [])
        self.assertEqual(normalize_margin({}), [])
        self.assertEqual(normalize_industry_ranking({}), [])
        self.assertEqual(normalize_reports({}), [])


if __name__ == "__main__":
    unittest.main()
