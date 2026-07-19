from qq_bot.research_pro.scoring import score_sector_pack, score_stock_pack_v2


def test_score_stock_pack_v2_returns_weights_reasons_and_human_meaning():
    result = score_stock_pack_v2(
        {
            "market_context": {"regime": "risk_on"},
            "sector_context": {
                "primary": {
                    "name": "半导体",
                    "change_pct": 4.2,
                    "up_count": 72,
                    "down_count": 18,
                }
            },
            "quote": {"price": 70.68, "change_pct": 3.1, "amount": 5200000000},
            "capital_flow": {"periods": {"1d": 180000000, "5d": 620000000}},
            "fundamentals": {
                "latest_period": "2026Q1",
                "revenue": 18000000000,
                "net_profit": 1200000000,
            },
            "announcements": [{"title": "中标重大算力服务器项目"}],
            "reports": [{"rating": "增持"}],
            "daily_technical": {"ma5": 68, "ma20": 61, "r5": 7.8},
            "quality": {"missing_domains": []},
        }
    )

    assert result["show_score"] is True
    assert result["dimensions"]["industry_theme"]["weight"] == 20
    assert result["dimensions"]["capital"]["weight"] == 20
    assert result["human_meaning"] in {"主线观察", "强势跟踪", "中性观察"}
    assert result["confidence"] == "high"
    assert result["positive_contributors"]


def test_score_stock_pack_v2_explains_every_formal_dimension():
    result = score_stock_pack_v2(
        {
            "market_context": {"regime": "risk_on"},
            "sector_context": {
                "primary": {
                    "name": "半导体",
                    "change_pct": 4.2,
                    "up_count": 72,
                    "down_count": 18,
                }
            },
            "quote": {"price": 70.68, "change_pct": 3.1, "amount": 5200000000},
            "capital_flow": {"periods": {"1d": 180000000, "5d": 620000000}},
            "fundamentals": {
                "latest_period": "2026Q1",
                "revenue": 18000000000,
                "net_profit": 1200000000,
            },
            "announcements": [{"title": "中标重大算力服务器项目"}],
            "reports": [{"rating": "增持"}],
            "daily_technical": {"ma5": 68, "ma20": 61, "r5": 7.8},
            "quality": {"missing_domains": []},
        }
    )

    expected = {
        "market_environment",
        "industry_theme",
        "price_volume",
        "capital",
        "fundamentals_events",
        "technical",
        "risk",
    }
    assert set(result["dimensions"]) == expected
    for key in expected:
        item = result["dimensions"][key]
        assert item["label"]
        assert item["weight"] > 0
        assert item["status"] in {"加分", "扣分", "中性", "未覆盖"}
        assert item["explanation"]
        assert item["human_line"].startswith(item["label"])
        assert "cache" not in item["human_line"]
        assert "#" not in item["human_line"]
    assert result["dimensions"]["risk"]["status"] == "中性"


def test_negative_price_change_is_a_deduction_not_a_positive_contributor():
    result = score_stock_pack_v2(
        {
            "sector_context": {
                "primary": {"name": "锂电池", "change_pct": -4.65, "up_count": 8, "down_count": 92}
            },
            "quote": {
                "price": 42.0,
                "change_pct": -4.5,
                "amount": 600000000,
            },
            "quality": {"missing_domains": []},
        }
    )

    dimension = result["dimensions"]["price_volume"]

    assert dimension["status"] == "扣分"
    assert not any("-4.50%" in item for item in dimension["positive"])
    assert any("下跌 4.50%" in item for item in dimension["negative"])
    assert "量价结构 0/20：扣分" in dimension["human_line"]

    sector_dimension = result["dimensions"]["industry_theme"]
    assert sector_dimension["status"] == "扣分"
    assert not any("-4.65%" in item for item in sector_dimension["positive"])
    assert any("下跌 4.65%" in item for item in sector_dimension["negative"])


def test_negative_sector_change_is_not_a_positive_contributor():
    result = score_sector_pack(
        {
            "sector": {"name": "锂电池"},
            "market": {"change_pct": -4.65, "up_count": 8, "down_count": 92},
            "quality": {"missing_domains": []},
        }
    )

    dimension = result["dimensions"]["sector_market"]

    assert dimension["valid"] is True
    assert not any("-4.65%" in item for item in dimension["positive"])
    assert any("下跌 4.65%" in item for item in dimension["negative"])
    assert not any("扩大涨幅" in item for item in result["follow_up_signals"])
    assert any("止跌" in item for item in result["follow_up_signals"])


def test_unverified_sector_leader_is_not_counted_as_positive_evidence():
    result = score_sector_pack(
        {
            "sector": {"name": "锂电池"},
            "market": {"change_pct": -4.65},
            "leaders": [{"name": "鹏辉能源", "change_pct": None, "amount": None}],
            "quality": {"missing_domains": []},
        }
    )

    dimension = result["dimensions"]["leaders"]

    assert dimension["valid"] is False
    assert dimension["score"] is None
    assert dimension["positive"] == []
    assert "前排个股涨跌幅证据缺失" in dimension["negative"]


def test_missing_dimensions_are_excluded_from_score_and_reported_as_coverage():
    result = score_stock_pack_v2(
        {
            "quote": {"price": 20.0, "change_pct": 2.0, "amount": 500000000},
            "daily_technical": {"ma5": 19.0, "ma20": 18.0},
            "quality": {"missing_domains": ["capital_flow", "fundamentals"]},
        }
    )

    capital = result["dimensions"]["capital"]
    fundamentals = result["dimensions"]["fundamentals_events"]
    assert capital["score"] is None
    assert capital["contribution"] is None
    assert fundamentals["score"] is None
    assert result["valid_dimension_count"] < result["dimension_count"]
    assert 0 < result["coverage_pct"] < 100
    assert result["show_score"] is False
    assert result["human_meaning"] == "暂不定级"
    assert not any("缺失" in item for item in result["negative_contributors"])
