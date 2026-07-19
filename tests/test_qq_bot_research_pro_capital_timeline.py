from qq_bot.research_pro.capital_timeline import build_capital_timeline, classify_capital_timeline
from qq_bot.research_pro.evidence_pack import build_stock_evidence_pack
from qq_bot.research_pro.writer import render_stock_research_pro


def test_build_capital_timeline_normalizes_dates_units_and_duplicates():
    timeline = build_capital_timeline(
        [
            {
                "trade_date": "2026-07-01",
                "main_net_yuan": 100_000_000,
                "source": "eastmoney",
                "raw_payload": {"should_not": "leak"},
            },
            {
                "date": "2026-07-02",
                "main_net_inflow_yi": 2.5,
                "source": "eastmoney",
            },
            {
                "date": "2026-07-02",
                "main_net_inflow_wan": 36000,
                "source": "eastmoney",
            },
            {
                "date": "2026-07-03",
                "main_net_inflow": -50_000_000,
                "source": "eastmoney",
            },
        ]
    )

    assert [point["date"] for point in timeline["points"]] == [
        "2026-07-01",
        "2026-07-02",
        "2026-07-03",
    ]
    assert timeline["points"][1]["main_net_yuan"] == 360_000_000
    assert timeline["latest"]["main_net_yuan"] == -50_000_000
    assert timeline["window_totals"]["3d"] == 410_000_000
    assert timeline["confidence"] == "medium"
    assert "raw_payload" not in timeline["points"][0]


def test_build_capital_timeline_degrades_on_empty_input():
    timeline = build_capital_timeline([])

    assert timeline["points"] == []
    assert timeline["latest"] == {}
    assert timeline["window_totals"] == {}
    assert timeline["confidence"] == "low"
    assert "no_capital_timeline_rows" in timeline["quality_flags"]


def test_classify_capital_timeline_continuous_inflow():
    result = classify_capital_timeline(
        [
            {"date": "2026-07-01", "main_net_yuan": 80_000_000},
            {"date": "2026-07-02", "main_net_yuan": 120_000_000},
            {"date": "2026-07-03", "main_net_yuan": 160_000_000},
            {"date": "2026-07-06", "main_net_yuan": 90_000_000},
        ]
    )

    assert result["label"] == "continuous_inflow"
    assert "4 天里 4 天净流入" in result["explanation"]


def test_classify_capital_timeline_rebound_and_cliff_outflow_and_mixed():
    rebound = classify_capital_timeline(
        [
            {"date": "2026-07-01", "main_net_yuan": -110_000_000},
            {"date": "2026-07-02", "main_net_yuan": -70_000_000},
            {"date": "2026-07-03", "main_net_yuan": 130_000_000},
        ]
    )
    cliff = classify_capital_timeline(
        [
            {"date": "2026-07-01", "main_net_yuan": 120_000_000},
            {"date": "2026-07-02", "main_net_yuan": 160_000_000},
            {"date": "2026-07-03", "main_net_yuan": -420_000_000},
        ]
    )
    mixed = classify_capital_timeline(
        [
            {"date": "2026-07-01", "main_net_yuan": 120_000_000},
            {"date": "2026-07-02", "main_net_yuan": -70_000_000},
            {"date": "2026-07-03", "main_net_yuan": 40_000_000},
            {"date": "2026-07-06", "main_net_yuan": -30_000_000},
        ]
    )

    assert rebound["label"] == "rebound"
    assert "最后一日转为净流入" in rebound["explanation"]
    assert cliff["label"] == "cliff_outflow"
    assert "断崖流出" in cliff["explanation"]
    assert mixed["label"] == "mixed"


def test_classify_capital_timeline_insufficient_evidence():
    result = classify_capital_timeline([{"date": "2026-07-01", "main_net_yuan": 80_000_000}])

    assert result["label"] == "insufficient"
    assert "至少需要 2 个交易日" in result["explanation"]


def test_stock_evidence_pack_attaches_capital_timeline_from_daily_rows():
    pack = build_stock_evidence_pack(
        {
            "target": "000977",
            "resolved_target": {"code": "000977", "name": "浪潮信息"},
            "observations": [
                {
                    "tool": "stock_capital_flow",
                    "data": {
                        "records": [
                            {"date": "2026-07-01", "main_net_yuan": 100_000_000},
                            {"date": "2026-07-02", "main_net_yuan": 120_000_000},
                            {"date": "2026-07-03", "main_net_yuan": 160_000_000},
                        ]
                    },
                }
            ],
        }
    )

    assert pack["capital_timeline"]["latest"]["date"] == "2026-07-03"
    assert pack["capital_timeline"]["continuity"]["label"] == "continuous_inflow"


def test_stock_evidence_pack_does_not_fabricate_timeline_from_period_rows():
    pack = build_stock_evidence_pack(
        {
            "target": "000977",
            "observations": [
                {
                    "tool": "stock_capital_flow",
                    "data": {
                        "records": [
                            {"period": "1d", "main_net_inflow": 100_000_000},
                            {"period": "5d", "main_net_inflow": 300_000_000},
                        ]
                    },
                }
            ],
        }
    )

    assert "capital_timeline" not in pack
    assert pack["capital_flow"]["periods"]["1d"] == 100_000_000


def test_writer_renders_capital_timeline_before_capital_chip_section():
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                "target": {"code": "000977", "name": "浪潮信息"},
                "quote": {"price": 70.68, "change_pct": 2.3, "amount": 5200000000},
                "sector_context": {"primary": {"name": "算力", "change_pct": 2.1}},
                "capital_flow": {"periods": {"1d": 160_000_000, "5d": 380_000_000}},
                "capital_timeline": {
                    "points": [
                        {"date": "2026-07-01", "main_net_yuan": 100_000_000},
                        {"date": "2026-07-02", "main_net_yuan": 120_000_000},
                        {"date": "2026-07-03", "main_net_yuan": 160_000_000},
                    ],
                    "continuity": {
                        "label": "continuous_inflow",
                        "explanation": "3 天里 3 天净流入，资金连续性较好。",
                    },
                },
            },
            "research_pro_score_v2": {
                "show_score": True,
                "total": 72,
                "rating": "值得跟踪",
                "dimensions": {},
                "follow_up_signals": ["观察资金是否继续净流入"],
            },
        }
    )

    assert "【资金时间线】" in text
    assert "2026-07-01：净流入 1.00 亿" in text
    assert "2026-07-03：净流入 1.60 亿" in text
    assert "3 天里 3 天净流入" in text
    assert text.index("【资金流向】") < text.index("【资金时间线】")
    for forbidden in ("cache", "fresh", "artifact", "market_sync_status", "买入", "卖出", "荐股"):
        assert forbidden not in text
