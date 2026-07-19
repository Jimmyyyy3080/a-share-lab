from qq_bot.research_pro.dragon_tiger import classify_dragon_tiger, normalize_dragon_tiger
from qq_bot.research_pro.evidence_pack import build_stock_evidence_pack
from qq_bot.research_pro.writer import render_stock_research_pro


def test_normalize_dragon_tiger_amounts_reason_date_and_quality_flags():
    detail = normalize_dragon_tiger(
        [
            {
                "date": "2026-07-08",
                "reason": "日涨幅偏离值达到7%",
                "net_buy_wan": 25000,
                "buy_yuan": 600_000_000,
                "sell_yuan": 350_000_000,
                "institution_net_yuan": 80_000_000,
                "seats": [{"name": "机构专用", "category": "institution"}],
                "raw_payload": {"should_not": "leak"},
            }
        ]
    )

    assert detail["records"][0]["date"] == "2026-07-08"
    assert detail["records"][0]["net_yuan"] == 250_000_000
    assert detail["records"][0]["reason"] == "日涨幅偏离值达到7%"
    assert detail["totals"]["institution_net_yuan"] == 80_000_000
    assert detail["records"][0]["seats"][0]["category"] == "institution"
    assert "raw_payload" not in detail["records"][0]


def test_normalize_dragon_tiger_keeps_missing_totals_distinct_from_true_zero():
    missing = normalize_dragon_tiger(
        [
            {
                "date": "2026-07-08",
                "buy_yuan": 120_000_000,
            }
        ]
    )
    true_zero = normalize_dragon_tiger(
        [
            {
                "date": "2026-07-08",
                "net_yuan": 0,
                "buy_yuan": 0,
                "sell_yuan": 0,
                "institution_net_yuan": 0,
            }
        ]
    )

    assert missing["totals"]["buy_yuan"] == 120_000_000
    assert missing["totals"]["sell_yuan"] is None
    assert missing["totals"]["net_yuan"] is None
    assert missing["totals"]["institution_net_yuan"] is None
    assert true_zero["totals"] == {
        "net_yuan": 0,
        "buy_yuan": 0,
        "sell_yuan": 0,
        "institution_net_yuan": 0,
    }


def test_classify_dragon_tiger_does_not_infer_distribution_from_missing_buy_amount():
    result = classify_dragon_tiger(
        normalize_dragon_tiger(
            [
                {
                    "date": "2026-07-08",
                    "sell_yuan": 500_000_000,
                }
            ]
        )
    )

    assert result["interpretation_label"] == "insufficient_detail"
    assert result["confidence"] == "low"


def test_classify_dragon_tiger_support_distribution_mixed_and_insufficient():
    support = classify_dragon_tiger(
        normalize_dragon_tiger(
            [{"date": "2026-07-08", "net_buy_yuan": 260_000_000, "buy_yuan": 620_000_000, "sell_yuan": 360_000_000, "institution_net_yuan": 90_000_000}]
        )
    )
    distribution = classify_dragon_tiger(
        normalize_dragon_tiger(
            [{"date": "2026-07-08", "net_buy_yuan": -210_000_000, "buy_yuan": 320_000_000, "sell_yuan": 530_000_000}]
        )
    )
    mixed = classify_dragon_tiger(
        normalize_dragon_tiger(
            [{"date": "2026-07-08", "net_buy_yuan": 20_000_000, "buy_yuan": 520_000_000, "sell_yuan": 500_000_000}]
        )
    )
    insufficient = classify_dragon_tiger(normalize_dragon_tiger([]))

    assert support["interpretation_label"] == "institutional_support"
    assert "机构席位" in support["summary"]
    assert distribution["interpretation_label"] == "distribution_pressure"
    assert "抛压" in distribution["summary"]
    assert mixed["interpretation_label"] == "mixed_participation"
    assert "分歧" in mixed["summary"]
    assert insufficient["interpretation_label"] == "insufficient_detail"


def test_stock_evidence_pack_attaches_dragon_tiger_detail_but_keeps_raw_field():
    pack = build_stock_evidence_pack(
        {
            "target": "000977",
            "resolved_target": {"code": "000977", "name": "浪潮信息"},
            "observations": [
                {
                    "tool": "dragon_tiger",
                    "data": {
                        "records": [
                            {
                                "date": "2026-07-08",
                                "reason": "日涨幅偏离值达到7%",
                                "net_buy_yuan": 260_000_000,
                                "buy_yuan": 620_000_000,
                                "sell_yuan": 360_000_000,
                                "institution_net_yuan": 90_000_000,
                            }
                        ]
                    },
                }
            ],
        }
    )

    assert pack["dragon_tiger"]["records"][0]["net_buy_yuan"] == 260_000_000
    assert pack["dragon_tiger_detail"]["classification"]["interpretation_label"] == "institutional_support"


def test_writer_renders_dragon_tiger_detail_as_supporting_evidence():
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                "target": {"code": "000977", "name": "浪潮信息"},
                "quote": {"price": 70.68, "change_pct": 4.2, "amount": 5200000000},
                "sector_context": {"primary": {"name": "算力", "change_pct": 2.3}},
                "capital_flow": {"periods": {"1d": 180_000_000, "5d": 620_000_000}},
                "dragon_tiger_detail": {
                    "latest_date": "2026-07-08",
                    "reason": "日涨幅偏离值达到7%",
                    "totals": {
                        "net_yuan": 260_000_000,
                        "buy_yuan": 620_000_000,
                        "sell_yuan": 360_000_000,
                        "institution_net_yuan": 90_000_000,
                    },
                    "classification": {
                        "interpretation_label": "institutional_support",
                        "summary": "龙虎榜净额为正，且机构席位偏承接。",
                        "confidence": "high",
                    },
                },
            },
            "research_pro_score_v2": {"show_score": True, "total": 72, "rating": "值得跟踪"},
        }
    )

    assert "【龙虎榜】" in text
    assert "净额 2.60 亿" in text
    assert "机构席位 0.90 亿" in text
    assert "日涨幅偏离值达到7%" in text
    assert "跟随席位" not in text
