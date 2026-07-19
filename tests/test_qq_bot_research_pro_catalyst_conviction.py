from qq_bot.research_pro.catalyst_conviction import build_catalyst_conviction
from qq_bot.research_pro.evidence_pack import build_stock_evidence_pack


def test_catalyst_conviction_scores_verified_multi_source_drivers_high():
    conviction = build_catalyst_conviction(
        {
            "items": [
                {
                    "type": "policy_catalyst",
                    "label": "政策催化",
                    "summary": "国家级算力政策落地",
                    "confidence": "high",
                    "evidence_status": "verified",
                    "source_family": "policy",
                },
                {
                    "type": "earnings_expectation",
                    "label": "业绩预期",
                    "summary": "机构上修业绩预期",
                    "confidence": "medium",
                    "evidence_status": "verified",
                    "source_family": "research_report",
                },
            ]
        }
    )

    assert conviction["level"] == "strong"
    assert conviction["score"] >= 70
    assert conviction["dominant_driver"] == "政策催化"
    assert "政策催化" in conviction["summary"]


def test_catalyst_conviction_discounts_watch_only_mapping():
    conviction = build_catalyst_conviction(
        {
            "items": [
                {
                    "type": "overseas_mapping",
                    "label": "海外映射",
                    "summary": "英伟达上涨",
                    "confidence": "low",
                    "evidence_status": "watch_only",
                    "source_family": "overseas",
                }
            ]
        }
    )

    assert conviction["level"] == "weak"
    assert conviction["score"] < 50
    assert conviction["verified_drivers"] == []
    assert conviction["watch_only_drivers"][0]["label"] == "海外映射"
    assert "观察" in conviction["summary"]


def test_catalyst_conviction_handles_capital_or_technical_only_without_fake_event():
    capital_only = build_catalyst_conviction(
        {
            "items": [
                {
                    "type": "capital_rotation",
                    "label": "资金轮动",
                    "summary": "1 日主力净流入 8.00 亿",
                    "confidence": "high",
                    "evidence_status": "verified",
                    "source_family": "capital_flow",
                }
            ]
        }
    )
    empty = build_catalyst_conviction({"items": []})

    assert capital_only["level"] == "medium"
    assert capital_only["dominant_driver"] == "资金轮动"
    assert "外部事件" in capital_only["summary"]
    assert empty["level"] == "none"
    assert "未见可核验外部事件" in empty["summary"]


def test_stock_evidence_pack_attaches_catalyst_conviction():
    pack = build_stock_evidence_pack(
        {
            "target": "000977",
            "resolved_target": {"code": "000977", "name": "浪潮信息"},
            "observations": [
                {
                    "tool_name": "stock_announcements",
                    "data": {
                        "records": [
                            {
                                "date": "2026-07-08",
                                "title": "中标重大算力服务器项目",
                                "source": "cninfo",
                            }
                        ]
                    },
                }
            ],
        }
    )

    assert pack["catalyst_conviction"]["level"] in {"medium", "strong"}
    assert pack["catalyst_conviction"]["dominant_driver"] == "公司公告"
    assert "中标重大算力服务器项目" in pack["catalyst_conviction"]["summary"]


def test_repeated_announcement_type_does_not_fake_multi_source_strong_conviction():
    conviction = build_catalyst_conviction(
        {
            "items": [
                {
                    "type": "company_announcement",
                    "label": "公司公告",
                    "summary": title,
                    "confidence": "high",
                    "evidence_status": "verified",
                }
                for title in ("公告一", "公告二", "公告三")
            ]
        }
    )

    assert conviction["score"] < 70
    assert conviction["level"] == "medium"
    assert conviction["summary"].count("公司公告") == 1
