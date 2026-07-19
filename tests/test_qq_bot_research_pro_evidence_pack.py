from qq_bot.evidence_contract import normalize_tool_results
from qq_bot.research_pro.evidence_pack import build_sector_evidence_pack, build_stock_evidence_pack, missing_value
from qq_bot.tools import ToolResult


def test_missing_value_does_not_treat_zero_as_missing():
    assert missing_value(None)
    assert missing_value("")
    assert missing_value("--")
    assert not missing_value(0)
    assert not missing_value(0.0)


def test_stock_evidence_pack_has_required_sections_without_zero_fabrication():
    evidence = {
        "target": "000977",
        "resolved_target": {"code": "000977", "name": "浪潮信息", "exchange": "SZSE"},
        "observations": [
            {
                "tool": "realtime_quote",
                "ok": True,
                "data": {
                    "records": [
                        {
                            "code": "000977",
                            "name": "浪潮信息",
                            "price": 70.68,
                            "change_pct": 1.39,
                            "amount": None,
                            "quote_time": "2026-07-07 12:05:51",
                            "source": "a-stock-data/tencent",
                            "stale": False,
                        }
                    ]
                },
            }
        ],
    }

    pack = build_stock_evidence_pack(evidence)

    assert pack["target"]["code"] == "000977"
    assert pack["target"]["name"] == "浪潮信息"
    assert pack["quote"]["price"] == 70.68
    assert pack["quote"]["amount"] is None
    assert "amount_missing" in pack["quality"]["missing_fields"]


def test_stock_evidence_pack_populates_research_domains():
    evidence = {
        "target": "002709",
        "resolved_target": {"code": "002709", "name": "天赐材料", "exchange": "SZSE"},
        "observations": [
            {"tool": "stock_deep_factors", "data": {"factors": {"ma": {"ma5": 21.2, "ma20": 19.8}, "returns": {"r5": 8.4}}}},
            {"tool": "stock_industry", "data": {"records": [{"industry": "电池", "concepts": ["锂电池", "新能源汽车"]}]}},
            {"tool": "sector_context", "data": {"records": [{"name": "锂电池", "change_pct": 2.6, "up_count": 81, "down_count": 24}]}},
            {"tool": "stock_capital_flow", "data": {"records": [{"period": "1d", "main_net_inflow": 120000000}, {"period": "5d", "main_net_inflow": 360000000}]}},
            {"tool": "stock_financials", "data": {"records": [{"report_period": "2026Q1", "revenue": 1000000000, "net_profit": 120000000}]}},
            {"tool": "stock_announcements", "data": {"records": [{"publish_date": "2026-07-06", "title": "关于回购股份的公告"}]}},
            {"tool": "stock_reports", "data": {"records": [{"publish_date": "2026-07-05", "institution": "示例证券", "rating": "增持"}]}},
        ],
    }

    pack = build_stock_evidence_pack(evidence)

    assert pack["daily_technical"]["ma5"] == 21.2
    assert pack["sector_membership"]["industry"] == "电池"
    assert pack["sector_context"]["primary"]["name"] == "锂电池"
    assert pack["capital_flow"]["periods"]["1d"] == 120000000
    assert pack["fundamentals"]["latest_period"] == "2026Q1"
    assert pack["announcements"][0]["title"] == "关于回购股份的公告"
    assert pack["reports"][0]["institution"] == "示例证券"


def test_stock_evidence_pack_adapts_current_capital_and_financial_schemas():
    pack = build_stock_evidence_pack(
        {
            "target": "000001",
            "resolved_target": {"code": "000001", "name": "示例股份"},
            "observations": [
                {
                    "tool_name": "stock_capital_flow",
                    "data": {
                        "records": [
                            {"record_type": "daily_fund_flow", "date": "2026-07-10", "main_net_yuan": 100.0},
                            {"record_type": "daily_fund_flow", "date": "2026-07-09", "main_net_yuan": -20.0},
                            {"record_type": "daily_fund_flow", "date": "2026-07-08", "main_net_yuan": 30.0},
                            {"record_type": "daily_fund_flow", "date": "2026-07-07", "main_net_yuan": 40.0},
                            {"record_type": "daily_fund_flow", "date": "2026-07-04", "main_net_yuan": 50.0},
                        ]
                    },
                },
                {
                    "tool_name": "stock_financials",
                    "data": {
                        "records": [
                            {
                                "record_type": "financial_snapshot",
                                "report_period": "2026-03-31",
                                "revenue_yuan": 900_000_000.0,
                                "net_profit_yuan": 120_000_000.0,
                                "roe_pct": 12.0,
                                "eps": 0.6,
                            }
                        ]
                    },
                },
            ],
        }
    )

    assert pack["capital_flow"]["periods"] == {
        "1d": 100.0,
        "3d": 110.0,
        "5d": 200.0,
    }
    assert pack["fundamentals"]["revenue"] == 900_000_000.0
    assert pack["fundamentals"]["net_profit"] == 120_000_000.0
    assert pack["fundamentals"]["roe_pct"] == 12.0
    assert pack["fundamentals"]["eps"] == 0.6


def test_stock_evidence_pack_uses_normalized_evidence_without_legacy_observations():
    normalized = normalize_tool_results(
        [
            ToolResult(
                "stock_capital_flow",
                "000001",
                "ok",
                data={
                    "records": [
                        {"record_type": "daily_fund_flow", "date": "2026-07-10", "main_net_yuan": 100.0},
                        {"record_type": "daily_fund_flow", "date": "2026-07-09", "main_net_yuan": -20.0},
                        {"record_type": "daily_fund_flow", "date": "2026-07-08", "main_net_yuan": 30.0},
                    ]
                },
                sources=["fixture/flow"],
                latest_trade_date="2026-07-10",
            ),
            ToolResult(
                "stock_financials",
                "000001",
                "ok",
                data={
                    "records": [
                        {
                            "record_type": "financial_snapshot",
                            "report_period": "2026-03-31",
                            "revenue_yuan": 900_000_000.0,
                            "net_profit_yuan": 120_000_000.0,
                            "roe_pct": 12.0,
                            "eps": 0.6,
                        }
                    ]
                },
                sources=["fixture/finance"],
                latest_trade_date="2026-03-31",
            ),
        ]
    )

    pack = build_stock_evidence_pack(
        {
            "target": "000001",
            "resolved_target": {"code": "000001", "name": "示例股份"},
            "normalized_evidence": normalized,
        }
    )

    assert pack["capital_flow"]["periods"] == {"1d": 100.0, "3d": 110.0}
    assert pack["capital_flow"]["as_of"] == "2026-07-10"
    assert pack["fundamentals"]["latest_period"] == "2026-03-31"
    assert pack["fundamentals"]["revenue"] == 900_000_000.0
    assert pack["fundamentals"]["net_profit"] == 120_000_000.0
    assert pack["fundamentals"]["roe_pct"] == 12.0
    assert pack["fundamentals"]["eps"] == 0.6
    assert pack["normalized_evidence"] == normalized


def test_stock_evidence_pack_derives_primary_sector_from_membership_when_snapshot_is_absent():
    pack = build_stock_evidence_pack(
        {
            "target": "000977",
            "resolved_target": {"code": "000977", "name": "浪潮信息"},
            "observations": [
                {
                    "tool": "stock_industry",
                    "data": {
                        "records": [
                            {
                                "record_type": "stock_membership",
                                "boards": [
                                    {"name": "计算机", "change_pct": -1.2, "lead_stock": "浪潮软件"},
                                    {"name": "数据中心", "change_pct": 2.1, "lead_stock": "甲"},
                                ],
                            }
                        ]
                    },
                }
            ],
        }
    )

    assert pack["sector_context"]["primary"]["name"] == "计算机"
    assert pack["sector_context"]["primary"]["change_pct"] == -1.2


def test_stock_evidence_pack_merges_market_status_and_sentiment_context():
    pack = build_stock_evidence_pack(
        {
            "target": "000977",
            "resolved_target": {"code": "000977", "name": "浪潮信息"},
            "observations": [
                {
                    "tool": "market_status",
                    "data": {
                        "regime": "risk_off",
                        "up_count": 1420,
                        "down_count": 3620,
                        "as_of": "2026-07-17",
                    },
                },
                {
                    "tool": "market_sentiment",
                    "data": {
                        "limit_up_count": 42,
                        "limit_down_count": 18,
                        "sentiment": "偏弱",
                    },
                },
            ],
        }
    )

    assert pack["market_context"]["regime"] == "risk_off"
    assert pack["market_context"]["up_count"] == 1420
    assert pack["market_context"]["down_count"] == 3620
    assert pack["market_context"]["limit_up_count"] == 42
    assert pack["market_context"]["limit_down_count"] == 18


def test_stock_evidence_pack_preserves_margin_balance_without_fabricating_main_flow():
    pack = build_stock_evidence_pack(
        {
            "target": "002192",
            "resolved_target": {"code": "002192", "name": "融捷股份"},
            "observations": [
                {
                    "tool": "stock_capital_flow",
                    "data": {
                        "records": [
                            {
                                "record_type": "margin_detail",
                                "date": "2026-07-14",
                                "margin_balance_yuan": 1_406_000_000,
                            },
                            {
                                "record_type": "margin_detail",
                                "date": "2026-07-13",
                                "margin_balance_yuan": 1_382_000_000,
                            },
                        ]
                    },
                }
            ],
        }
    )

    assert pack["capital_flow"]["periods"] == {}
    assert pack["capital_flow"]["margin"] == {
        "as_of": "2026-07-14",
        "latest_balance_yuan": 1_406_000_000.0,
        "previous_balance_yuan": 1_382_000_000.0,
        "change_yuan": 24_000_000.0,
    }


def test_sector_evidence_pack_populates_market_leaders_and_capital():
    evidence = {
        "target": "半导体",
        "matched_alias": "芯片",
        "observations": [
            {
                "tool": "sector_context",
                "data": {
                    "records": [
                        {
                            "name": "半导体",
                            "classification": "theme",
                            "change_pct": 3.2,
                            "up_count": 92,
                            "down_count": 18,
                            "leaders": [
                                {"name": "中芯国际", "code": "688981", "change_pct": 6.1, "amount": 5200000000}
                            ],
                        }
                    ]
                },
            },
            {"tool": "sector_capital_flow", "data": {"records": [{"period": "1d", "main_net_inflow": 1500000000}]}},
            {"tool": "sector_catalysts", "data": {"records": [{"date": "2026-07-07", "title": "产业链价格上涨"}]}},
        ],
    }

    pack = build_sector_evidence_pack(evidence)

    assert pack["sector"]["name"] == "半导体"
    assert pack["sector"]["classification"] == "theme"
    assert pack["market"]["change_pct"] == 3.2
    assert pack["leaders"][0]["name"] == "中芯国际"
    assert pack["capital_flow"]["periods"]["1d"] == 1500000000
    assert pack["catalysts"][0]["title"] == "产业链价格上涨"


def test_sector_evidence_pack_adapts_boards_array_without_fake_zero_values():
    pack = build_sector_evidence_pack(
        {
            "target": "半导体",
            "observations": [
                {
                    "tool": "sector_topic",
                    "data": {
                        "boards": [
                            {
                                "name": "半导体",
                                "change_pct": 3.2,
                                "up_count": None,
                                "down_count": 0,
                                "lead_stock": "中芯国际",
                                "quote_time": "2026-07-10 10:31:00",
                            }
                        ]
                    },
                }
            ],
        }
    )

    assert pack["sector"]["name"] == "半导体"
    assert pack["market"]["change_pct"] == 3.2
    assert pack["market"]["up_count"] is None
    assert pack["market"]["down_count"] == 0
    assert pack["leaders"][0]["name"] == "中芯国际"
