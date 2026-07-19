from qq_bot.research_pro.scorecard import build_formal_scorecard
from qq_bot.research_pro.scoring import score_stock_pack_v2
from qq_bot.research_pro.writer import render_stock_research_pro


def _pack() -> dict:
    return {
        "market_context": {"regime": "risk_on"},
        "sector_context": {"primary": {"name": "算力", "change_pct": 3.2, "up_count": 72, "down_count": 18}},
        "quote": {"price": 70.68, "change_pct": 4.2, "amount": 5200000000, "quote_time": "2026-07-08 10:30:00"},
        "capital_flow": {"periods": {"1d": 180000000, "5d": 620000000}},
        "capital_timeline": {
            "continuity": {"label": "continuous_inflow", "explanation": "4 天里 3 天净流入，资金连续性较好。"},
            "confidence": "high",
        },
        "catalyst_pack": {
            "items": [
                {
                    "type": "company_announcement",
                    "label": "公司公告",
                    "summary": "中标重大算力服务器项目",
                    "confidence": "high",
                    "evidence_status": "verified",
                }
            ]
        },
        "fundamentals": {"latest_period": "2026Q1", "revenue": 18_000_000_000, "net_profit": 1_200_000_000},
        "announcements": [{"title": "中标重大算力服务器项目"}],
        "reports": [{"rating": "增持"}],
        "daily_technical": {"ma5": 68, "ma20": 61, "r5": 7.8},
        "quality": {"missing_domains": []},
    }


def test_build_formal_scorecard_has_required_dimensions_and_fields():
    pack = _pack()
    score_v2 = score_stock_pack_v2(pack)
    scorecard = build_formal_scorecard(pack, score_v2)

    assert set(scorecard["dimensions"]) == {
        "market",
        "theme",
        "price_volume",
        "capital_continuity",
        "fundamentals_events",
        "technical",
        "risk",
    }
    for item in scorecard["dimensions"].values():
        assert {"weight", "score", "status", "positive", "negative", "missing", "confidence", "explanation"} <= set(item)
        assert isinstance(item["positive"], list)
        assert isinstance(item["negative"], list)
        assert isinstance(item["missing"], list)
    assert scorecard["total"] > 0
    assert scorecard["grade"] in {"strong_tracking", "mainline_watch", "neutral_watch", "weak_evidence", "insufficient"}


def test_scorecard_uses_capital_timeline_and_catalyst_library_in_explanations():
    pack = _pack()
    scorecard = build_formal_scorecard(pack, score_stock_pack_v2(pack))

    capital = scorecard["dimensions"]["capital_continuity"]
    theme = scorecard["dimensions"]["theme"]

    assert "4 天里 3 天净流入" in capital["explanation"]
    assert capital["confidence"] == "high"
    assert "中标重大算力服务器项目" in theme["explanation"]
    assert theme["confidence"] == "high"


def test_scorecard_prefers_catalyst_conviction_summary_when_available():
    pack = _pack()
    pack["catalyst_conviction"] = {
        "score": 82,
        "level": "strong",
        "summary": "政策催化、业绩预期已有可核验证据，核心线索是国家级算力政策落地，催化强度为strong。",
        "confidence": "high",
        "verified_drivers": [{"label": "政策催化", "summary": "国家级算力政策落地"}],
    }

    scorecard = build_formal_scorecard(pack, score_stock_pack_v2(pack))

    theme = scorecard["dimensions"]["theme"]
    assert "国家级算力政策落地" in theme["explanation"]
    assert theme["confidence"] == "high"


def test_scorecard_summary_contains_drivers_risks_and_missing_domains():
    pack = _pack()
    pack["quality"] = {"missing_domains": ["dragon_tiger"]}
    scorecard = build_formal_scorecard(pack, score_stock_pack_v2(pack))

    assert scorecard["major_drivers"]
    assert "dragon_tiger" in scorecard["missing_domains"]
    assert isinstance(scorecard["major_risks"], list)
    assert scorecard["grade_label"]


def test_writer_renders_formal_scorecard_when_available():
    pack = _pack()
    score_v2 = score_stock_pack_v2(pack)
    scorecard = build_formal_scorecard(pack, score_v2)
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                **pack,
                "target": {"code": "000977", "name": "浪潮信息"},
            },
            "research_pro_score_v2": score_v2,
            "research_pro_scorecard": scorecard,
        }
    )

    assert "【完整评分表】" in text
    assert "市场 " in text
    assert "资金连续性" in text
    assert "【多维评分】" not in text
    for forbidden in ("cache", "fresh", "artifact", "#", "**"):
        assert forbidden not in text


def test_missing_scorecard_dimension_is_unscored_instead_of_fake_zero():
    pack = {"quality": {"missing_domains": ["capital_flow"]}}

    scorecard = build_formal_scorecard(pack, {"dimensions": {}})
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                **pack,
                "target": {"code": "000977", "name": "浪潮信息"},
            },
            "research_pro_scorecard": scorecard,
        }
    )

    assert scorecard["dimensions"]["capital_continuity"]["score"] is None
    assert "资金连续性 未覆盖/20" in text
    assert "资金连续性 0/20" not in text


def test_margin_only_capital_dimension_names_the_exact_missing_series():
    pack = {
        "capital_flow": {
            "periods": {},
            "margin": {
                "as_of": "2026-07-14",
                "latest_balance_yuan": 1_405_996_775,
                "change_yuan": 253_039,
            },
        },
        "quality": {"missing_domains": ["capital_flow"]},
    }

    scorecard = build_formal_scorecard(pack, score_stock_pack_v2(pack))
    capital = scorecard["dimensions"]["capital_continuity"]

    assert capital["score"] is None
    assert "个股主力净流入日序列本次未取到" in capital["explanation"]
    assert "融资余额已取到" in capital["explanation"]
    assert "证据缺失" not in capital["explanation"]


def test_scorecard_normalizes_total_by_available_weight_and_reports_coverage():
    scorecard = build_formal_scorecard(
        {"quality": {"missing_domains": ["capital_flow"]}},
        {
            "dimensions": {
                "market_environment": {"valid": True, "contribution": 12, "positive": ["市场承接尚可"]},
                "price_volume": {"valid": True, "contribution": 10, "positive": ["量价结构可用"]},
                "industry_theme": {"valid": False, "contribution": None},
                "capital": {"valid": False, "contribution": None},
                "fundamentals_events": {"valid": False, "contribution": None},
                "technical": {"valid": False, "contribution": None},
                "risk": {"valid": False, "contribution": None},
            }
        },
    )

    assert scorecard["raw_total"] == 22
    assert scorecard["available_weight"] == 35
    assert scorecard["total"] == 62.86
    assert scorecard["coverage_pct"] == 35.0
    assert scorecard["valid_dimension_count"] == 2
    assert scorecard["dimension_count"] == 7
    assert scorecard["grade"] == "insufficient"
