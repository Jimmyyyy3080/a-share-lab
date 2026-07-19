from qq_bot.research_pro.scenario_engine import (
    build_scenarios,
    calculate_path_probabilities,
    extract_scenario_inputs,
)


def test_extract_scenario_inputs_uses_scorecard_timeline_catalyst_comparison_and_risk():
    inputs = extract_scenario_inputs(
        {
            "capital_timeline": {"continuity": {"label": "continuous_inflow"}},
            "catalyst_pack": {"items": [{"confidence": "high", "evidence_status": "verified"}]},
        },
        {
            "total": 76,
            "dimensions": {
                "risk": {"score": 2, "weight": 5, "negative": ["日内波动较大"]},
                "capital_continuity": {"score": 16, "weight": 20},
            },
        },
        {"leaders": [{"name": "半导体"}], "followers": [{"name": "PCB"}], "false_strength": []},
    )

    assert 0 <= inputs["score_strength"] <= 1
    assert inputs["score_strength"] == 0.76
    assert inputs["capital_strength"] > 0.7
    assert inputs["catalyst_strength"] == 1.0
    assert inputs["leader_strength"] > 0.5
    assert inputs["risk_pressure"] > 0


def test_calculate_path_probabilities_sum_to_100_and_move_with_evidence():
    strong = calculate_path_probabilities(
        {
            "score_strength": 0.8,
            "capital_strength": 0.9,
            "catalyst_strength": 0.8,
            "leader_strength": 0.8,
            "risk_pressure": 0.1,
        }
    )
    mixed = calculate_path_probabilities(
        {
            "score_strength": 0.55,
            "capital_strength": 0.45,
            "catalyst_strength": 0.2,
            "leader_strength": 0.2,
            "risk_pressure": 0.35,
        }
    )
    risk_heavy = calculate_path_probabilities(
        {
            "score_strength": 0.35,
            "capital_strength": 0.1,
            "catalyst_strength": 0.0,
            "leader_strength": 0.1,
            "risk_pressure": 0.9,
        }
    )

    assert sum(strong.values()) == 100
    assert strong["A"] > strong["B"] > strong["C"]
    assert mixed["B"] >= mixed["A"]
    assert risk_heavy["C"] > risk_heavy["A"]


def test_build_scenarios_returns_three_paths_with_triggers_and_failures():
    scenarios = build_scenarios(
        {
            "quote": {"change_pct": 3.2, "amount": 5200000000},
            "capital_flow": {"periods": {"1d": 180000000}},
            "sector_context": {"primary": {"name": "半导体", "up_count": 72}},
        },
        {"total": 72, "human_meaning": "主线观察", "confidence": "high"},
        {
            "leaders": [{"name": "半导体"}],
            "followers": [{"name": "PCB"}],
            "false_strength": [],
        },
    )

    assert [item["path"] for item in scenarios] == ["A", "B", "C"]
    assert scenarios[0]["name"] == "强势延续"
    assert "probability" not in scenarios[0]
    assert scenarios[0]["likelihood"] in {"相对更高", "中等", "相对较低", "不确定"}
    assert scenarios[0]["calibration_status"] == "uncalibrated"
    assert scenarios[0]["trigger_conditions"]
    assert scenarios[0]["failure_signals"]
    assert "买入" not in str(scenarios)
    assert "证据不足" not in str(scenarios)


def test_build_scenarios_explains_logic_and_dynamic_evidence():
    scenarios = build_scenarios(
        {
            "quote": {"change_pct": 4.1, "amount": 8600000000},
            "capital_flow": {"periods": {"1d": 320000000, "5d": 980000000}},
            "sector_context": {
                "primary": {
                    "name": "半导体",
                    "change_pct": 4.8,
                    "up_count": 88,
                    "down_count": 11,
                }
            },
        },
        {
            "total": 79,
            "human_meaning": "强势跟踪",
            "confidence": "high",
            "positive_contributors": ["资金净流入合计约 13.00 亿", "板块扩散 88 涨 / 11 跌"],
            "negative_contributors": [],
        },
        {
            "leaders": [{"name": "半导体"}],
            "followers": [{"name": "PCB"}],
            "laggards": [{"name": "医药"}],
            "false_strength": [{"name": "算力"}],
            "capital_migration": "资金更集中在半导体，PCB跟随，医药掉队。",
        },
    )

    assert len(scenarios) == 3
    assert all("probability" not in item for item in scenarios)
    for item in scenarios:
        assert item["evidence_basis"]
        assert "。。" not in item["evidence_basis"]
        assert item["trigger_conditions"]
        assert item["failure_signals"]
        assert item["watch_points"]
    assert "半导体" in scenarios[0]["evidence_basis"]
    assert "资金" in scenarios[0]["evidence_basis"]


def test_build_scenarios_uses_formal_scorecard_for_relative_likelihood_reasoning():
    scenarios = build_scenarios(
        {
            "capital_timeline": {"continuity": {"label": "continuous_inflow", "explanation": "4 天里 3 天净流入"}},
            "catalyst_pack": {"items": [{"confidence": "high", "evidence_status": "verified", "summary": "政策与资金同步确认"}]},
            "sector_context": {"primary": {"name": "算力", "change_pct": 3.2, "up_count": 72}},
        },
        {"total": 72, "confidence": "high"},
        {"leaders": [{"name": "算力"}], "followers": [{"name": "光模块"}]},
        {
            "total": 78,
            "dimensions": {
                "risk": {"score": 4, "weight": 5, "negative": []},
                "capital_continuity": {"score": 17, "weight": 20},
            },
        },
    )

    assert all("probability" not in item for item in scenarios)
    assert any(item["likelihood"] == "相对更高" for item in scenarios)
    assert "4 天里 3 天净流入" in scenarios[0]["evidence_basis"]
    assert "催化" in scenarios[0]["trigger_conditions"][0]
    assert "未经过历史校准" in scenarios[0]["calibration_note"]


def test_scenario_inputs_use_catalyst_conviction_over_raw_watch_only_items():
    strong = extract_scenario_inputs(
        {
            "catalyst_pack": {"items": [{"confidence": "low", "evidence_status": "watch_only"}]},
            "catalyst_conviction": {"score": 82, "level": "strong"},
        },
        {"total": 70, "dimensions": {}},
        {},
    )
    weak = extract_scenario_inputs(
        {
            "catalyst_pack": {"items": [{"confidence": "high", "evidence_status": "verified"}]},
            "catalyst_conviction": {"score": 22, "level": "weak"},
        },
        {"total": 70, "dimensions": {}},
        {},
    )

    assert strong["catalyst_strength"] > 0.8
    assert weak["catalyst_strength"] < 0.5


def test_build_scenarios_adds_role_aware_multi_day_evolution():
    scenarios = build_scenarios(
        {
            "quote": {"change_pct": 4.1, "amount": 8600000000},
            "capital_flow": {"periods": {"1d": 320000000, "5d": 980000000}},
            "capital_timeline": {"continuity": {"label": "continuous_inflow", "explanation": "5 天里 4 天净流入"}},
            "catalyst_conviction": {"score": 78, "level": "strong", "summary": "政策和业绩线索已经互相确认"},
            "sector_context": {
                "primary": {
                    "name": "半导体",
                    "change_pct": 4.8,
                    "up_count": 88,
                    "down_count": 11,
                }
            },
        },
        {
            "total": 79,
            "human_meaning": "强势跟踪",
            "confidence": "high",
            "positive_contributors": ["资金净流入合计约 13.00 亿", "板块扩散 88 涨 / 11 跌"],
            "negative_contributors": [],
        },
        {
            "leaders": [{"name": "半导体"}],
            "followers": [{"name": "PCB"}],
            "laggards": [{"name": "医药"}],
            "false_strength": [{"name": "算力"}],
            "capital_migration_story": {
                "summary": "资金从算力流向半导体，PCB跟随，医药掉队。",
                "watch_points": ["看半导体前排能否继续放量", "看PCB能否补涨扩散"],
            },
        },
    )

    first = scenarios[0]
    assert first["horizon"] == "明日到 1-3 个交易日"
    assert "带队：半导体" in first["role_read"]
    assert "补涨：PCB" in first["role_read"]
    assert "掉队：医药" in first["role_read"]
    assert "假强：算力" in first["role_read"]
    assert "资金从算力流向半导体" in first["capital_read"]
    assert "半导体" in first["desk_read"]
    assert any("明日" in item for item in first["next_days"])
    assert any("1-3日" in item for item in first["next_days"])
    assert any("3-5日" in item for item in first["next_days"])
    assert "买入" not in str(scenarios)


def test_build_scenarios_keeps_weak_evidence_uncertain_without_fabricated_roles():
    scenarios = build_scenarios(
        {
            "quote": {"change_pct": 0.8, "amount": 240000000},
            "capital_flow": {"periods": {"1d": None, "5d": None}},
            "capital_timeline": {"continuity": {"label": "mixed", "explanation": "资金连续性不清晰"}},
            "catalyst_conviction": {"score": 0, "level": "none", "summary": "未见可核验催化"},
            "sector_context": {"primary": {"name": "医药", "change_pct": 0.6, "up_count": 41, "down_count": 37}},
        },
        {"total": 48, "confidence": "low"},
        {},
    )

    assert scenarios[0]["horizon"]
    assert "暂未形成明确带队方向" in scenarios[0]["role_read"]
    assert "不做强推演" in scenarios[0]["desk_read"]
    assert len(scenarios[0]["next_days"]) >= 3
    assert "已经确认反转" not in str(scenarios)


def test_incomplete_evidence_and_negative_price_do_not_make_path_a_dominant():
    scenarios = build_scenarios(
        {
            "quote": {"change_pct": -4.5, "amount": 14756000000},
            "capital_flow": {"periods": {}},
            "catalyst_conviction": {"score": 45, "level": "medium", "summary": "公司公告已有核验"},
            "sector_context": {"primary": {}},
        },
        {"total": 25, "confidence": "low"},
        {"laggards": [{"name": "浪潮信息"}]},
        {
            "total": 25,
            "confidence": "low",
            "dimensions": {
                "market": {"score": None, "weight": 15, "valid": False},
                "theme": {"score": None, "weight": 20, "valid": False},
                "price_volume": {"score": 0, "weight": 20, "valid": True},
                "capital_continuity": {"score": None, "weight": 20, "valid": False},
                "fundamentals_events": {"score": 10, "weight": 10, "valid": True},
                "technical": {"score": 10, "weight": 10, "valid": True},
                "risk": {"score": 5, "weight": 5, "valid": True},
            },
        },
    )

    assert scenarios[0]["likelihood"] != "相对更高"
    assert "不做强推演" in scenarios[0]["desk_read"]


def test_weak_evidence_paths_are_all_marked_uncertain_without_exact_numbers():
    scenarios = build_scenarios(
        {
            "quote": {"change_pct": None},
            "capital_flow": {"periods": {}},
            "sector_context": {"primary": {"name": "机器人"}},
        },
        {"total": 0, "confidence": "low", "dimensions": {}},
        {"status": "insufficient_evidence", "leaders": [], "followers": []},
    )

    assert {item["likelihood"] for item in scenarios} == {"不确定"}
    assert all("probability" not in item for item in scenarios)
    assert "%" not in "".join(item["calibration_note"] for item in scenarios)
