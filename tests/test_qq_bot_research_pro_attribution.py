from qq_bot.agent_planner import build_tool_plan
from qq_bot.research_pro.attribution import (
    build_sector_driver_attribution,
    build_stock_driver_attribution,
)
from qq_bot.research_pro.evidence_pack import build_sector_evidence_pack, build_stock_evidence_pack
from qq_bot.research_pro.writer import render_sector_research_pro, render_stock_research_pro


def test_stock_driver_attribution_uses_available_evidence_without_fabricating_policy_or_overseas():
    pack = build_stock_evidence_pack(
        {
            "target": "000977",
            "resolved_target": {"code": "000977", "name": "浪潮信息"},
            "observations": [
                {
                    "tool_name": "realtime_quote",
                    "data": {
                        "records": [
                            {
                                "price": 70.68,
                                "change_pct": 4.2,
                                "amount": 5200000000,
                                "quote_time": "2026-07-08 10:30:00",
                            }
                        ]
                    },
                },
                {
                    "tool_name": "stock_research_snapshot",
                    "data": {"factors": {"ma": {"ma5": 68.0, "ma20": 61.0}, "returns": {"return_5d": 7.8}}},
                },
                {
                    "tool_name": "stock_announcements",
                    "data": {"records": [{"date": "2026-07-07", "title": "中标重大算力服务器项目"}]},
                },
                {
                    "tool_name": "stock_reports",
                    "data": {
                        "records": [
                            {
                                "publish_date": "2026-07-07",
                                "organization": "示例证券",
                                "rating": "增持",
                                "title": "AI 服务器景气度延续",
                            }
                        ]
                    },
                },
                {
                    "tool_name": "stock_capital_flow",
                    "data": {
                        "records": [
                            {
                                "main_net_1d_yuan": 180000000,
                                "main_net_5d_yuan": 620000000,
                            }
                        ]
                    },
                },
            ],
        }
    )

    attribution = build_stock_driver_attribution(pack)
    driver_types = {item["type"] for item in attribution["drivers"]}

    assert {"company_announcement", "capital_rotation", "earnings_expectation", "technical_rebound"} <= driver_types
    assert "policy_catalyst" not in driver_types
    assert "overseas_mapping" not in driver_types
    assert "政策催化" in attribution["unverified_labels"]
    assert "海外映射" in attribution["unverified_labels"]


def test_stock_research_writer_renders_driver_attribution_in_wenzhi_style():
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                "target": {"code": "000977", "name": "浪潮信息"},
                "quote": {"price": 70.68, "change_pct": 4.2, "amount": 5200000000},
                "sector_context": {"primary": {"name": "算力", "change_pct": 2.3, "up_count": 72, "down_count": 18}},
                "capital_flow": {"periods": {"1d": 180000000, "5d": 620000000}},
                "daily_technical": {"ma5": 68.0, "ma20": 61.0, "return_5d": 7.8},
                "announcements": [{"date": "2026-07-07", "title": "中标重大算力服务器项目"}],
                "reports": [{"organization": "示例证券", "rating": "增持", "title": "AI 服务器景气度延续"}],
                "driver_attribution": {
                    "drivers": [
                        {"type": "company_announcement", "label": "公司公告", "emoji": "📌", "summary": "中标重大算力服务器项目"},
                        {"type": "capital_rotation", "label": "资金轮动", "emoji": "🔥", "summary": "1 日主力净流入 1.80 亿"},
                        {"type": "earnings_expectation", "label": "业绩预期", "emoji": "🧾", "summary": "示例证券增持，AI 服务器景气度延续"},
                        {"type": "technical_rebound", "label": "技术反弹", "emoji": "📈", "summary": "近 5 日表现 +7.80%，短期均线强于中期均线"},
                    ],
                    "unverified_labels": ["政策催化", "海外映射"],
                },
            },
            "research_pro_score_v2": {
                "show_score": True,
                "total": 72,
                "rating": "值得跟踪",
                "human_meaning": "主线观察",
                "confidence": "high",
                "dimensions": {},
                "follow_up_signals": ["资金能否继续流入"],
            },
        }
    )

    assert "【归因拆解】" in text
    assert "📌 公司公告" in text
    assert "🔥 资金轮动" in text
    assert "🧾 业绩预期" in text
    assert "📈 技术反弹" in text
    assert "当前事件记录未匹配到政策催化、海外映射对应的可核验条目" in text
    assert "当前数据包" not in text
    assert "海外催化：无" not in text
    assert "政策催化：无" not in text


def test_sector_reason_plan_fetches_flow_and_news_by_default():
    plan = build_tool_plan(
        {
            "intent": "sector_move_reason",
            "topic": "半导体",
            "required_tools": ["data_trust", "sector_realtime_snapshot", "sector_topic"],
        },
        max_external_calls=5,
    )

    assert "sector_flow" in plan["tools"]
    assert "sector_news_context" in plan["tools"]


def test_sector_pack_and_writer_use_flow_and_news_context_for_catalyst_attribution():
    pack = build_sector_evidence_pack(
        {
            "target": "半导体",
            "observations": [
                {
                    "tool_name": "sector_realtime_snapshot",
                    "data": {
                        "records": [
                            {
                                "name": "半导体",
                                "change_pct": 3.8,
                                "up_count": 72,
                                "down_count": 18,
                                "leaders": [{"name": "中芯国际", "code": "688981", "change_pct": 8.1, "amount": 3100000000}],
                            }
                        ]
                    },
                },
                {
                    "tool_name": "sector_flow",
                    "data": {"records": [{"sector": "半导体", "main_net_yuan": 1500000000}]},
                },
                {
                    "tool_name": "sector_news_context",
                    "data": {
                        "items": [
                            {
                                "title": "工信部推动算力基础设施高质量发展",
                                "summary": "政策方向与半导体产业链相关",
                                "causality_status": "candidate_catalyst",
                            }
                        ]
                    },
                },
            ],
        }
    )

    attribution = build_sector_driver_attribution(pack)
    driver_types = {item["type"] for item in attribution["drivers"]}
    text = render_sector_research_pro({"research_pro_pack": pack, "research_pro_score": {"show_score": True, "total": 70, "rating": "值得跟踪"}})

    assert "capital_rotation" in driver_types
    assert "policy_catalyst" in driver_types
    assert "近 1 日主力净流入 15.00 亿元" in text
    assert "【归因拆解】" in text
    assert "工信部推动算力基础设施高质量发展" in text


def test_negative_sector_move_is_not_described_as_capital_attack_or_technical_rebound():
    attribution = build_sector_driver_attribution(
        {
            "sector": {"name": "锂电池"},
            "market": {"change_pct": -4.65, "up_count": 8, "down_count": 92},
        }
    )

    labels = {item["label"] for item in attribution["drivers"]}
    summaries = "\n".join(item["summary"] for item in attribution["drivers"])

    assert "技术反弹" not in labels
    assert "集中试探" not in summaries
    assert "板块承压" in labels
    assert "技术走弱" in labels
    assert "承压" in summaries or "走弱" in summaries
    assert "+4.65%" not in summaries


def test_negative_stock_day_does_not_create_technical_rebound_driver():
    attribution = build_stock_driver_attribution(
        {
            "quote": {"change_pct": -4.5},
            "daily_technical": {"ma5": 64.35, "ma20": 63.775},
        }
    )

    assert "技术反弹" not in {item["label"] for item in attribution["drivers"]}


def test_negative_stock_sector_context_is_described_as_contraction_not_expansion():
    attribution = build_stock_driver_attribution(
        {
            "sector_context": {
                "primary": {
                    "name": "锂电池",
                    "change_pct": -4.82,
                    "up_count": 4,
                    "down_count": 29,
                    "main_net_yuan": 199_153_152,
                }
            }
        }
    )

    sector_driver = next(
        item for item in attribution["drivers"] if item["type"] == "sector_rotation"
    )
    assert "承压" in sector_driver["summary"]
    assert "扩散偏弱" in sector_driver["summary"]
    assert "扩散已经开始" not in sector_driver["summary"]
