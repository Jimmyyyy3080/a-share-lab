from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import pandas as pd

from qq_bot.research_data.announcements import normalize_announcements, normalize_org_map
from qq_bot.research_data.capital_flow import CapitalFlowAdapter, normalize_fund_flow, normalize_margin
from qq_bot.research_data.financials import normalize_mootdx_finance, normalize_sina_statements
from qq_bot.research_data.industry import IndustryAdapter, normalize_industry_membership, normalize_industry_ranking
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

    def test_capital_flow_preserves_missing_values_and_real_zero(self) -> None:
        flow = normalize_fund_flow(
            {"data": {"klines": ["2026-06-26,-,0,,40,10,0"]}}
        )
        margin = normalize_margin(
            {"result": {"data": [{"DATE": "2026-06-26", "RZYE": None, "RZMRE": "0"}]}}
        )

        self.assertIsNone(flow[0]["main_net_yuan"])
        self.assertEqual(flow[0]["small_net_yuan"], 0.0)
        self.assertIsNone(flow[0]["mid_net_yuan"])
        self.assertIsNone(margin[0]["margin_balance_yuan"])
        self.assertEqual(margin[0]["margin_buy_yuan"], 0.0)

    def test_capital_flow_fails_over_and_requests_daily_frequency(self) -> None:
        class Requester:
            def __init__(self) -> None:
                self.urls: list[str] = []

            def get_json(self, url, params, headers=None):
                self.urls.append(url)
                if "fflow" in url:
                    if "push2his" in url:
                        raise RuntimeError("historical host unavailable")
                    self.assert_daily(params)
                    return {"data": {"klines": ["2026-07-15,100,20,30,40,10"]}}
                return {"result": {"data": []}}

            @staticmethod
            def assert_daily(params):
                if params.get("klt") != "101":
                    raise AssertionError("daily fund-flow frequency missing")

        requester = Requester()
        result = CapitalFlowAdapter(requester).fetch("000977")

        self.assertEqual(result.status, "ok")
        self.assertEqual(result.records[0]["main_net_yuan"], 100.0)
        self.assertTrue(any("push2.eastmoney.com" in url for url in requester.urls))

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

    def test_industry_snapshot_uses_fetch_date_when_source_has_no_date(self) -> None:
        class Requester:
            def get_json(self, url, **_kwargs):
                if "clist" in url:
                    return {"data": {"diff": [{"f14": "电池", "f12": "BK1033", "f3": 2.5}]}}
                return {"data": {"diff": []}}

        result = IndustryAdapter(Requester()).fetch("300390")

        self.assertRegex(result.as_of, r"^\d{4}-\d{2}-\d{2}$")
        self.assertIn("as_of_fetch_date", result.quality_flags)

    def test_industry_uses_existing_local_stock_membership_when_remote_source_fails(self) -> None:
        class Requester:
            def get_json(self, *_args, **_kwargs):
                raise RuntimeError("remote unavailable")

        with TemporaryDirectory() as tmp:
            membership = Path(tmp) / "membership.csv"
            membership.write_text(
                "stock_code,stock_name,primary_theme,concept_tags,industry_boards,"
                "region_boards,index_boards,all_boards,board_codes,source,fetched_at\n"
                "002192,融捷股份,锂电池,锂|储能概念,有色金属,广东板块,,"
                "锂电池|能源金属|有色金属,BK0574|BK1015|BK0478,eastmoney.slist,"
                "2026-07-16 21:19:17\n",
                encoding="utf-8",
            )

            result = IndustryAdapter(
                Requester(),
                local_membership_path=membership,
            ).fetch("002192")

        stock_membership = next(
            row for row in result.records if row.get("record_type") == "stock_membership"
        )
        self.assertEqual(result.status, "degraded")
        self.assertEqual(
            [board["name"] for board in stock_membership["boards"]],
            ["锂电池", "能源金属", "有色金属"],
        )
        self.assertEqual(stock_membership["boards"][0]["board_code"], "BK0574")
        self.assertIn("local_membership_fallback", result.quality_flags)

    def test_empty_payloads_normalize_to_empty_records(self) -> None:
        self.assertEqual(normalize_announcements({}), [])
        self.assertEqual(normalize_fund_flow({}), [])
        self.assertEqual(normalize_margin({}), [])
        self.assertEqual(normalize_industry_ranking({}), [])
        self.assertEqual(normalize_reports({}), [])


if __name__ == "__main__":
    unittest.main()
