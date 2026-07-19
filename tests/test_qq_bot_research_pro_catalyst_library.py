from qq_bot.research_pro.attribution import build_stock_driver_attribution
from qq_bot.research_pro.catalyst_library import build_catalyst_pack, normalize_catalyst_records
from qq_bot.research_pro.writer import render_stock_research_pro


def test_normalize_catalyst_records_supports_all_research_types():
    records = [
        {"date": "2026-07-01", "type": "policy", "title": "国务院支持人工智能产业应用", "source": "gov"},
        {"date": "2026-07-01", "type": "overseas", "summary": "英伟达隔夜大涨", "source_family": "overseas_market"},
        {"date": "2026-07-01", "type": "industry_news", "title": "存储价格继续上行", "source": "news"},
        {"date": "2026-07-01", "type": "announcement", "title": "中标算力服务器项目", "source": "cninfo"},
        {"date": "2026-07-01", "type": "report", "title": "AI 服务器景气度延续", "source": "research_report"},
        {"date": "2026-07-01", "type": "capital_rotation", "summary": "5 日主力资金持续净流入", "source": "eastmoney"},
        {"date": "2026-07-01", "type": "technical_rebound", "summary": "短期均线重新站上中期均线", "source": "daily_bar"},
    ]

    catalysts = normalize_catalyst_records(records)

    assert [item["type"] for item in catalysts] == [
        "policy_catalyst",
        "overseas_mapping",
        "industry_news",
        "company_announcement",
        "earnings_expectation",
        "capital_rotation",
        "technical_rebound",
    ]
    assert all(item["date"] == "2026-07-01" for item in catalysts)
    assert all(item["confidence"] in {"high", "medium"} for item in catalysts)


def test_normalize_catalyst_records_rejects_missing_date_and_downgrades_missing_source():
    catalysts = normalize_catalyst_records(
        [
            {"type": "policy", "title": "没有日期的政策消息", "source": "gov"},
            {"date": "2026-07-01", "type": "industry_news", "title": "没有来源的行业消息"},
        ]
    )

    assert len(catalysts) == 1
    assert catalysts[0]["summary"] == "没有来源的行业消息"
    assert catalysts[0]["source_family"] == "unknown"
    assert catalysts[0]["evidence_status"] == "source_missing"
    assert catalysts[0]["confidence"] == "low"


def test_build_catalyst_pack_from_existing_research_domains_without_false_policy_or_overseas():
    pack = build_catalyst_pack(
        {
            "target": {"code": "000977", "name": "浪潮信息"},
            "quote": {"change_pct": 4.2, "quote_time": "2026-07-08 10:30:00"},
            "daily_technical": {"ma5": 68.0, "ma20": 61.0, "r5": 7.8},
            "capital_flow": {"periods": {"1d": 180_000_000, "5d": 620_000_000}},
            "capital_timeline": {
                "latest": {"date": "2026-07-08"},
                "continuity": {"explanation": "4 天里 3 天净流入，资金连续性较好。"},
            },
            "announcements": [{"date": "2026-07-07", "title": "中标重大算力服务器项目"}],
            "reports": [{"publish_date": "2026-07-07", "organization": "示例证券", "rating": "增持", "title": "AI 服务器景气度延续"}],
            "sector_news": [],
        }
    )

    types = {item["type"] for item in pack["items"]}

    assert {"company_announcement", "earnings_expectation", "capital_rotation", "technical_rebound"} <= types
    assert "policy_catalyst" not in types
    assert "overseas_mapping" not in types
    assert pack["verified_count"] == len(pack["items"])


def test_build_catalyst_pack_keeps_explicit_policy_and_overseas_evidence():
    pack = build_catalyst_pack(
        {
            "sector_news": [
                {"date": "2026-07-08", "type": "policy", "title": "工信部推动算力基础设施高质量发展", "source": "official_news"},
                {"date": "2026-07-08", "type": "overseas", "title": "英伟达隔夜走强带动 AI 算力映射", "source": "overseas_market"},
            ]
        }
    )

    assert [item["type"] for item in pack["items"]] == ["policy_catalyst", "overseas_mapping"]


def test_attribution_prefers_normalized_catalyst_pack_items():
    attribution = build_stock_driver_attribution(
        {
            "catalyst_pack": {
                "items": [
                    {
                        "type": "company_announcement",
                        "label": "公司公告",
                        "emoji": "📌",
                        "summary": "中标重大算力服务器项目",
                        "confidence": "high",
                    },
                    {
                        "type": "capital_rotation",
                        "label": "资金轮动",
                        "emoji": "🔥",
                        "summary": "4 天里 3 天净流入，资金连续性较好。",
                        "confidence": "high",
                    },
                ]
            }
        }
    )

    assert [item["summary"] for item in attribution["drivers"][:2]] == [
        "中标重大算力服务器项目",
        "4 天里 3 天净流入，资金连续性较好。",
    ]
    assert "政策催化" in attribution["unverified_labels"]


def test_writer_renders_catalyst_pack_before_driver_interpretation():
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                "target": {"code": "000977", "name": "浪潮信息"},
                "quote": {"price": 70.68, "change_pct": 4.2, "amount": 5200000000},
                "sector_context": {"primary": {"name": "算力", "change_pct": 2.3}},
                "capital_flow": {"periods": {"1d": 180_000_000, "5d": 620_000_000}},
                "catalyst_pack": {
                    "items": [
                        {
                            "date": "2026-07-07",
                            "type": "company_announcement",
                            "label": "公司公告",
                            "summary": "中标重大算力服务器项目",
                            "source_family": "announcement",
                            "confidence": "high",
                        },
                        {
                            "date": "2026-07-08",
                            "type": "capital_rotation",
                            "label": "资金轮动",
                            "summary": "4 天里 3 天净流入，资金连续性较好。",
                            "source_family": "capital_flow",
                            "confidence": "high",
                        },
                    ]
                },
                "driver_attribution": {
                    "drivers": [
                        {"type": "company_announcement", "label": "公司公告", "emoji": "📌", "summary": "中标重大算力服务器项目"}
                    ]
                },
            },
            "research_pro_score_v2": {"show_score": True, "total": 72, "rating": "值得跟踪"},
        }
    )

    assert "【催化归因】" in text
    assert "公司公告：中标重大算力服务器项目（2026-07-07，高可信）" in text
    assert "资金轮动：4 天里 3 天净流入，资金连续性较好。" in text
    assert text.index("【催化归因】") < text.index("【归因拆解】")
    assert "海外催化：无" not in text
    assert "政策催化：无" not in text
