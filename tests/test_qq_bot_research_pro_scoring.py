from __future__ import annotations

from qq_bot.research_pro.scoring import score_sector_pack, score_stock_pack


def test_score_stock_pack_requires_five_valid_dimensions_to_show_score():
    pack = {
        "quote": {
            "price": 10.0,
            "change_pct": 3.2,
            "amount": 800000000,
            "quote_time": "2026-07-07 10:00:00",
        },
        "daily_technical": {"ma5": 9.5, "ma20": 8.8, "r5": 8.0},
        "sector_context": {"primary": {"change_pct": 2.5, "up_count": 80, "down_count": 20}},
        "capital_flow": {},
        "fundamentals": {},
        "announcements": [],
        "reports": [],
        "quality": {"missing_domains": ["capital_flow", "fundamentals"]},
    }

    result = score_stock_pack(pack)

    assert result["show_score"] is False
    assert result["rating"] == "暂不定级"
    assert "capital_flow" in result["missing_evidence"]
    assert not any("缺失" in item for item in result["negative_contributors"])


def test_score_stock_pack_explains_positive_and_negative_contributors():
    pack = {
        "quote": {
            "price": 10.0,
            "change_pct": 5.2,
            "amount": 1800000000,
            "quote_time": "2026-07-07 10:00:00",
        },
        "daily_technical": {"ma5": 9.5, "ma20": 8.8, "r5": 9.0, "r20": 18.0},
        "sector_context": {"primary": {"change_pct": 3.4, "up_count": 96, "down_count": 18}},
        "capital_flow": {"periods": {"1d": 120000000, "5d": 520000000}},
        "fundamentals": {"latest_period": "2026Q1", "revenue": 1000000000, "net_profit": 120000000},
        "announcements": [{"title": "回购股份公告"}],
        "reports": [{"rating": "增持"}],
        "market_context": {"risk_regime": "risk_on"},
        "quality": {"missing_domains": []},
    }

    result = score_stock_pack(pack)

    assert result["show_score"] is True
    assert result["total"] >= 65
    assert any("板块" in item for item in result["positive_contributors"])
    assert len(result["follow_up_signals"]) <= 4


def test_score_sector_pack_uses_leaders_capital_and_catalysts():
    pack = {
        "sector": {"name": "半导体", "classification": "theme"},
        "market": {"change_pct": 3.8, "up_count": 72, "down_count": 18, "quote_time": "2026-07-07 10:30:00"},
        "leaders": [
            {"name": "中芯国际", "change_pct": 8.1},
            {"name": "寒武纪", "change_pct": 6.5},
        ],
        "capital_flow": {"periods": {"1d": 1500000000, "5d": 4200000000}},
        "catalysts": [{"title": "算力需求改善"}],
        "quality": {"missing_domains": []},
    }

    result = score_sector_pack(pack)

    assert result["show_score"] is True
    assert result["total"] >= 55
    assert any("前排" in item for item in result["positive_contributors"])
    assert any("资金" in item for item in result["positive_contributors"])
