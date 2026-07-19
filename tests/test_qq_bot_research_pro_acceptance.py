from __future__ import annotations

import json
from pathlib import Path

from qq_bot.agent_query import build_structured_query
from qq_bot.entity_resolver import EntityCandidate, EntityResolver
from qq_bot.message_handler import parse_intent
from qq_bot.llm_summarizer import format_evidence_reply
from qq_bot.research_pro.writer import render_sector_research_pro, render_stock_research_pro


FIXTURE = Path("tests/fixtures/research_pro_eval_cases.json")


def _cases() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _resolver() -> EntityResolver:
    return EntityResolver(
        [
            (EntityCandidate("stock", "000977", "浪潮信息", 1.0, "canonical"), ["浪潮信息", "浪潮"]),
            (EntityCandidate("stock", "002709", "天赐材料", 1.0, "canonical"), ["天赐材料"]),
            (EntityCandidate("sector", "半导体", "半导体", 1.0, "canonical"), ["半导体"]),
        ]
    )


def test_research_pro_eval_cases_have_required_fields():
    cases = _cases()
    assert len(cases) >= 6
    for case in cases:
        assert case["question"]
        assert case["expected_intent"]
        assert isinstance(case["required_terms"], list)
        assert isinstance(case["forbidden_terms"], list)


def test_research_pro_eval_cases_route_to_expected_intents():
    resolver = _resolver()
    for case in _cases():
        query = build_structured_query(case["question"], resolver=resolver)
        assert query["intent"] == case["expected_intent"], case["question"]


def test_legacy_message_entry_never_turns_stock_research_phrases_into_help():
    for question in (
        "浪潮信息",
        "浪潮信息怎么样",
        "浪潮信息怎么看",
        "分析浪潮信息",
        "000977",
        "分析000977",
    ):
        intent = parse_intent(question)
        assert intent["type"] in {"stock", "deep_analysis"}, question
        assert intent["type"] != "help", question


def test_ambiguous_colloquial_comparison_is_clarified_instead_of_showing_help():
    query = build_structured_query("科技和老登谁强", resolver=_resolver())

    assert query["intent"] == "clarification"
    assert query["clarification_reason"] == "ambiguous_comparison_term"


def test_stock_pro_copy_contains_required_sections_and_no_forbidden_terms():
    evidence = {
        "research_pro_pack": {
            "target": {"code": "000977", "name": "浪潮信息"},
            "quote": {
                "price": 70.68,
                "change_pct": 1.39,
                "amount": 5200000000,
                "quote_time": "2026-07-07 12:05:51",
            },
            "sector_context": {"primary": {"name": "算力", "change_pct": 2.3, "up_count": 72}},
            "capital_flow": {"periods": {"1d": 120000000}},
            "quality": {"missing_domains": []},
        },
        "research_pro_score": {
            "show_score": True,
            "total": 72,
            "rating": "值得跟踪",
            "positive_contributors": ["板块扩散"],
            "negative_contributors": [],
            "follow_up_signals": ["板块能否继续扩散"],
        },
    }
    text = render_stock_research_pro(evidence)

    for term in ["【结论】", "【盘面】", "【我的判断】", "【后续观察】"]:
        assert term in text
    for term in ["cache", "open_not_checked", "market_sync_status", "#", "**", "买入", "卖出"]:
        assert term not in text


def test_sector_pro_copy_contains_specific_leaders_and_no_generic_empty_direction():
    text = render_sector_research_pro(
        {
            "research_pro_pack": {
                "sector": {"name": "半导体"},
                "market": {"change_pct": 3.8, "up_count": 72, "down_count": 18},
                "leaders": [{"name": "中芯国际", "code": "688981", "change_pct": 8.1, "amount": 3100000000}],
                "capital_flow": {"periods": {"1d": 1500000000}},
                "catalysts": [],
            },
            "research_pro_score": {
                "show_score": True,
                "total": 67,
                "rating": "值得跟踪",
                "positive_contributors": ["前排个股 中芯国际 等领涨", "资金净流入合计约 15.00 亿"],
                "negative_contributors": ["明确催化证据缺失"],
                "follow_up_signals": ["观察前排是否继续扩大涨幅"],
            },
        }
    )

    assert "半导体" in text
    assert "中芯国际(688981)" in text
    assert "近 1 日主力净流入 15.00 亿元" in text
    assert "暂无通过校验的方向" not in text


def test_research_pro_v2_copy_contains_paths_and_comparison_without_advice():
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                "target": {"code": "000977", "name": "浪潮信息"},
                "quote": {"price": 70.68, "change_pct": 3.2, "amount": 5200000000},
                "sector_context": {
                    "primary": {"name": "半导体", "change_pct": 4.2, "up_count": 72}
                },
            },
            "research_pro_score_v2": {
                "total": 72,
                "rating": "值得跟踪",
                "human_meaning": "主线观察",
                "confidence": "high",
                "dimensions": {},
            },
            "research_pro_comparison": {
                "leaders": [{"name": "半导体"}],
                "followers": [{"name": "PCB"}],
                "laggards": [{"name": "医药"}],
                "false_strength": [{"name": "算力"}],
            },
            "research_pro_scenarios": [
                {
                    "path": "A",
                    "name": "强势延续",
                    "probability": "40%",
                    "trigger_conditions": ["前排继续放量"],
                    "failure_signals": ["资金转弱"],
                    "watch_points": ["看后排扩散"],
                }
            ],
        }
    )

    for required in ("谁带队", "谁补涨", "谁掉队", "路径 A", "确认信号"):
        assert required in text
    for forbidden in ("买入", "卖出", "荐股", "保证收益", "cache", "#", "**"):
        assert forbidden not in text


def test_research_pro_2_1_copy_contains_structure_migration_and_catalyst_conviction():
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                "target": {"code": "000977", "name": "浪潮信息"},
                "quote": {
                    "price": 63.79,
                    "change_pct": 3.16,
                    "amount": 4706000000,
                    "quote_time": "2026-07-08 10:30:00",
                },
                "sector_context": {
                    "primary": {"name": "半导体", "change_pct": 4.2, "up_count": 72, "down_count": 18}
                },
                "capital_flow": {"periods": {"1d": 280000000, "5d": 620000000}},
                "catalyst_conviction": {
                    "score": 82,
                    "level": "strong",
                    "summary": "政策催化、业绩预期已有可核验证据，核心线索是国家级算力政策落地，催化强度为strong。",
                    "verified_drivers": [{"label": "政策催化", "summary": "国家级算力政策落地"}],
                    "missing_drivers": ["海外映射"],
                },
            },
            "research_pro_score_v2": {
                "total": 76,
                "rating": "主线观察",
                "show_score": True,
                "follow_up_signals": ["半导体前排是否继续放量"],
            },
            "research_pro_comparison": {
                "capital_migration_story": {
                    "summary": "资金最集中在半导体，更像在科技内部轮动，从算力流向半导体，不是整条线全面撤退。",
                    "evidence_lines": ["半导体：涨幅 4.20%，资金净流入约 28.00 亿，扩散 72"],
                    "watch_points": ["看半导体前排能否继续放量"],
                },
                "matrix_summary": {
                    "leaders": "带队：半导体。价格、资金、扩散同步。",
                    "followers": "补涨：PCB。有资金跟随。",
                    "laggards": "掉队：医药。承接偏弱。",
                    "false_strength": "假强：算力。价格先冲，资金确认不足。",
                },
            },
        }
    )

    for required in (
        "【盘面结构】",
        "【资金迁移】",
        "【催化强度】",
        "谁带队",
        "谁补涨",
        "假强观察",
        "资金最集中在半导体",
        "国家级算力政策落地",
        "接下来盯",
    ):
        assert required in text
    for forbidden in ("买入", "卖出", "荐股", "保证收益", "cache", "artifact", "fresh", "stale", "#", "**"):
        assert forbidden not in text


def test_research_pro_2_1_weak_evidence_does_not_invent_catalysts():
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                "target": {"code": "002020", "name": "京新药业"},
                "quote": {"price": 11.25, "change_pct": 0.8, "amount": 240000000},
                "sector_context": {"primary": {"name": "医药", "change_pct": 0.6, "up_count": 41, "down_count": 37}},
                "capital_flow": {"periods": {"1d": None, "5d": None}},
                "catalyst_conviction": {
                    "score": 0,
                    "level": "none",
                    "summary": "未见可核验外部事件，当前更偏资金轮动或技术修复，持续性需要继续验证。",
                    "verified_drivers": [],
                    "watch_only_drivers": [],
                    "missing_drivers": ["政策催化", "海外映射", "公司公告"],
                },
            },
            "research_pro_score_v2": {
                "total": 48,
                "rating": "观察",
                "show_score": True,
                "follow_up_signals": ["等待资金和公告证据补齐"],
            },
        }
    )

    assert "【催化强度】" in text
    assert "未见可核验外部事件" in text
    assert "待补事件记录：政策催化、海外映射、公司公告" in text
    assert "政策催化已有可核验证据" not in text
    assert "国家级算力政策落地" not in text
    for forbidden in ("买入", "卖出", "荐股", "保证收益", "cache", "artifact", "fresh", "stale", "#", "**"):
        assert forbidden not in text


def test_deterministic_fallback_uses_research_pro_writer_for_stock_and_sector():
    stock = format_evidence_reply(
        {
            "intent": "stock_deep_analysis",
            "research_pro_pack": {
                "target": {"code": "000977", "name": "浪潮信息"},
                "quote": {"price": 70.68, "change_pct": 1.39},
            },
            "research_pro_score": {"show_score": False, "rating": "证据不完整"},
        }
    )
    sector = format_evidence_reply(
        {
            "intent": "sector_topic",
            "research_pro_pack": {
                "sector": {"name": "半导体"},
                "market": {"change_pct": 0, "up_count": 0, "down_count": None},
            },
            "research_pro_score": {"show_score": False, "rating": "证据不完整"},
        }
    )

    assert stock.startswith("🔎 个股研究｜浪潮信息")
    assert sector.startswith("📡 主题研究｜半导体")
    assert "下跌 未核验 只" not in sector


def test_verified_sector_outcome_still_uses_research_pro_writer_without_backend_terms():
    from qq_bot.llm_summarizer import _render_verified_outcome

    evidence = {
        "intent": "sector_topic",
        "target": "锂电池",
        "research_pro_pack": {
            "sector": {"name": "锂电池"},
            "market": {"change_pct": -1.2, "up_count": 12, "down_count": 30},
            "capital_flow": {"periods": {}},
        },
        "research_pro_score": {"show_score": False, "rating": "证据不完整"},
    }
    result = {
        "summary": "数据状态为stale",
        "confirmed_facts": [],
        "interpretations": [],
        "watch_points": [],
    }

    text = _render_verified_outcome({"intent": "sector_topic"}, result, evidence)

    assert text.startswith("📡 主题研究｜锂电池")
    assert "stale" not in text


def test_format_research_pro_readiness_is_non_sensitive_and_actionable():
    from scripts.qq_bot_research_data_check import format_research_pro_readiness

    text = format_research_pro_readiness(
        {
            "quote": True,
            "daily": True,
            "capital_flow": False,
            "announcements": True,
            "financials": True,
            "reports": False,
        }
    )

    assert "实时行情：可用" in text
    assert "资金流：缺失" in text
    assert "token" not in text.lower()
    assert "secret" not in text.lower()
