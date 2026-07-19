from qq_bot.research_pro.evidence_pack import build_stock_evidence_pack


def test_stock_evidence_pack_v2_exposes_coverage_and_missing_reasons():
    evidence = {
        "target": "000977",
        "resolved_target": {"code": "000977", "name": "浪潮信息"},
        "observations": [
            {
                "tool_name": "realtime_quote",
                "data": {
                    "records": [
                        {
                            "price": 70.68,
                            "change_pct": 1.39,
                            "amount": 5200000000,
                            "quote_time": "2026-07-07 12:05:51",
                            "source": "a-stock-data/tencent",
                        }
                    ]
                },
            },
            {
                "tool_name": "stock_announcements",
                "data": {
                    "records": [
                        {
                            "date": "2026-07-06",
                            "title": "中标重大算力服务器项目",
                        }
                    ]
                },
            },
        ],
    }

    pack = build_stock_evidence_pack(evidence)

    assert pack["coverage"]["quote"] == "available"
    assert pack["coverage"]["capital_flow"] == "missing"
    assert pack["source_dates"]["quote"] == "2026-07-07"
    assert pack["missing_reasons"]["capital_flow"] == "资金流证据未返回"
    assert pack["catalyst_attribution"][0]["type"] == "announcement"


def test_stock_evidence_pack_preserves_independent_domain_times():
    pack = build_stock_evidence_pack(
        {
            "target": "000977",
            "resolved_target": {"code": "000977", "name": "浪潮信息"},
            "observations": [
                {
                    "tool_name": "realtime_quote",
                    "data": {"records": [{"price": 70.68, "quote_time": "2026-07-10 14:30:00"}]},
                },
                {
                    "tool_name": "stock_announcements",
                    "data": {"records": [{"title": "项目公告", "publish_date": "2026-07-08 18:00:00"}]},
                },
                {
                    "tool_name": "stock_financials",
                    "data": {"records": [{"report_period": "2026Q1", "as_of": "2026-04-30"}]},
                },
            ],
        }
    )

    assert pack["source_times"]["quote"] == "2026-07-10 14:30:00"
    assert pack["source_times"]["announcements"] == "2026-07-08 18:00:00"
    assert pack["source_times"]["fundamentals"] == "2026-04-30"
    assert len(set(pack["source_times"].values()) - {""}) == 3
