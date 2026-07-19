from __future__ import annotations

import unittest

from qq_bot.research_data.dragon_tiger import normalize_dragon_tiger
from qq_bot.research_data.northbound import normalize_northbound_minutes
from qq_bot.research_data.sector_flow import SectorFlowAdapter, normalize_sector_flow
from qq_bot.research_data.strong_stocks import normalize_strong_stocks


class MarketBriefingDomainsTest(unittest.TestCase):
    def test_sector_flow_fetches_industry_and_concept_boards(self) -> None:
        class Requester:
            def __init__(self) -> None:
                self.filters: list[str] = []

            def get_json(self, _url, params):
                self.filters.append(params["fs"])
                name = "机器人概念" if params["fs"] == "m:90+t:3" else "航空机场"
                code = "BK0999" if params["fs"] == "m:90+t:3" else "BK0420"
                return {"data": {"diff": [{"f12": code, "f14": name, "f62": 123}]}}

        requester = Requester()
        result = SectorFlowAdapter(requester).fetch("机器人")

        self.assertEqual(requester.filters, ["m:90+t:2", "m:90+t:3"])
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.records[0]["sector"], "机器人概念")
        self.assertEqual(result.records[0]["board_type"], "concept")

    def test_sector_flow_does_not_turn_missing_main_flow_into_zero(self) -> None:
        rows = normalize_sector_flow(
            {"data": {"diff": [{"f12": "BK1036", "f14": "半导体", "f62": None}]}}
        )

        self.assertIsNone(rows[0]["main_net_yuan"])

    def test_sector_flow_paginates_when_endpoint_reports_more_boards(self) -> None:
        class Requester:
            def __init__(self) -> None:
                self.pages: list[tuple[str, int]] = []

            def get_json(self, _url, params):
                board_filter = params["fs"]
                page = int(params["pn"])
                self.pages.append((board_filter, page))
                if board_filter == "m:90+t:2":
                    return {"data": {"total": 1, "diff": [{"f12": "BK0420", "f14": "航空机场"}]}}
                if page == 1:
                    return {"data": {"total": 2, "diff": [{"f12": "BK0001", "f14": "第一页概念"}]}}
                return {"data": {"total": 2, "diff": [{"f12": "BK0999", "f14": "机器人概念", "f62": 321}]}}

        requester = Requester()
        result = SectorFlowAdapter(requester).fetch("机器人")

        self.assertEqual(result.status, "ok")
        self.assertEqual(result.records[0]["board_code"], "BK0999")
        self.assertIn(("m:90+t:3", 2), requester.pages)

    def test_sector_flow_fails_over_to_alternate_eastmoney_host(self) -> None:
        class Requester:
            def __init__(self) -> None:
                self.urls: list[str] = []

            def get_json(self, url, params):
                self.urls.append(url)
                if "82.push2" not in url:
                    raise RuntimeError("primary unavailable")
                name = "机器人概念" if params["fs"] == "m:90+t:3" else "航空机场"
                return {"data": {"total": 1, "diff": [{"f12": params["fs"], "f14": name, "f62": 123}]}}

        requester = Requester()
        result = SectorFlowAdapter(requester).fetch("机器人")

        self.assertEqual(result.status, "ok")
        self.assertTrue(any("82.push2" in url for url in requester.urls))

    def test_sector_flow_normalizes_yuan_and_breadth(self) -> None:
        rows = normalize_sector_flow(
            {
                "data": {
                    "diff": [
                        {
                            "f12": "BK1036",
                            "f14": "半导体",
                            "f3": 2.5,
                            "f62": 1_230_000_000,
                            "f104": 80,
                            "f105": 20,
                        }
                    ]
                }
            }
        )

        self.assertEqual(rows[0]["sector"], "半导体")
        self.assertEqual(rows[0]["main_net_yuan"], 1_230_000_000.0)
        self.assertEqual(rows[0]["advancing_count"], 80)

    def test_northbound_keeps_time_and_converts_yi_to_yuan(self) -> None:
        rows = normalize_northbound_minutes(
            {"time": ["10:30"], "hgt": [12.5], "sgt": [13.0]},
            trade_date="2026-07-01",
        )

        self.assertEqual(rows[0]["time"], "2026-07-01 10:30")
        self.assertEqual(rows[0]["net_yuan"], 2_550_000_000.0)

    def test_dragon_tiger_keeps_reason_and_net_buy(self) -> None:
        rows = normalize_dragon_tiger(
            {
                "result": {
                    "data": [
                        {
                            "SECURITY_CODE": "000001",
                            "SECURITY_NAME_ABBR": "平安银行",
                            "TRADE_DATE": "2026-07-01",
                            "EXPLANATION": "日涨幅偏离",
                            "BILLBOARD_NET_AMT": 123_000_000,
                        }
                    ]
                }
            }
        )

        self.assertEqual(rows[0]["net_buy_yuan"], 123_000_000.0)
        self.assertEqual(rows[0]["reason"], "日涨幅偏离")

    def test_strong_stocks_keep_editorial_reason_and_theme(self) -> None:
        rows = normalize_strong_stocks(
            {
                "data": [
                    {
                        "code": "000001",
                        "name": "甲",
                        "zhangfu": "9.98",
                        "reason": "存储涨价+先进封装",
                    }
                ]
            }
        )

        self.assertEqual(rows[0]["reason"], "存储涨价+先进封装")
        self.assertEqual(rows[0]["theme"], "存储涨价")


if __name__ == "__main__":
    unittest.main()
