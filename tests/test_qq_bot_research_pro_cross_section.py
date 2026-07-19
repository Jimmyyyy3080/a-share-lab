from qq_bot.research_pro.cross_section import compare_research_targets


def test_compare_research_targets_classifies_leaders_followers_and_false_strength():
    result = compare_research_targets(
        [
            {
                "name": "半导体",
                "change_pct": 4.2,
                "main_flow_1d_yi": 28.0,
                "breadth": 72,
                "leader_count": 6,
            },
            {
                "name": "PCB",
                "change_pct": 2.1,
                "main_flow_1d_yi": 8.0,
                "breadth": 35,
                "leader_count": 2,
            },
            {
                "name": "算力",
                "change_pct": 5.0,
                "main_flow_1d_yi": -3.0,
                "breadth": 12,
                "leader_count": 1,
            },
            {
                "name": "医药",
                "change_pct": -0.5,
                "main_flow_1d_yi": -2.0,
                "breadth": 8,
                "leader_count": 0,
            },
        ]
    )

    assert result["leaders"][0]["name"] == "半导体"
    assert result["followers"][0]["name"] == "PCB"
    assert result["false_strength"][0]["name"] == "算力"
    assert result["laggards"][0]["name"] == "医药"
    assert result["ranking"][0]["label"] == "带队"


def test_compare_research_targets_explains_capital_migration_and_group_reasons():
    result = compare_research_targets(
        [
            {
                "name": "半导体",
                "change_pct": 4.2,
                "main_flow_1d_yi": 28.0,
                "breadth": 72,
                "leader_count": 6,
            },
            {
                "name": "PCB",
                "change_pct": 2.1,
                "main_flow_1d_yi": 8.0,
                "breadth": 35,
                "leader_count": 2,
            },
            {
                "name": "算力",
                "change_pct": 5.0,
                "main_flow_1d_yi": -3.0,
                "breadth": 12,
                "leader_count": 1,
            },
            {
                "name": "医药",
                "change_pct": -0.5,
                "main_flow_1d_yi": -2.0,
                "breadth": 8,
                "leader_count": 0,
            },
        ]
    )

    assert "半导体" in result["capital_migration"]
    assert "资金" in result["capital_migration"]
    assert result["leaders"][0]["reason"]
    assert result["followers"][0]["reason"]
    assert result["laggards"][0]["reason"]
    assert result["false_strength"][0]["reason"]
    assert "带队" in result["group_summaries"]["leaders"]
    assert "补涨" in result["group_summaries"]["followers"]


def test_compare_research_targets_exposes_cross_section_matrix_without_breaking_old_keys():
    result = compare_research_targets(
        [
            {
                "name": "半导体",
                "change_pct": 4.2,
                "main_flow_1d_yi": 28.0,
                "breadth": 72,
                "leader_count": 6,
                "catalyst_score": 80,
            },
            {
                "name": "消费",
                "change_pct": 0.4,
                "breadth": 18,
                "leader_count": 0,
            },
        ]
    )

    assert result["leaders"][0]["name"] == "半导体"
    assert result["matrix"]["rows"][0]["name"] == "半导体"
    assert result["matrix"]["watch_only"][0]["name"] == "消费"
    assert "leaders" in result["matrix_summary"]
    assert "watch_only" in result["matrix_summary"]


def test_compare_research_targets_exposes_capital_migration_story():
    result = compare_research_targets(
        [
            {
                "name": "半导体",
                "category": "科技",
                "change_pct": 4.2,
                "main_flow_1d_yi": 28.0,
                "breadth": 72,
                "leader_count": 6,
            },
            {
                "name": "算力",
                "category": "科技",
                "change_pct": -1.4,
                "main_flow_1d_yi": -12.0,
                "breadth": 16,
                "leader_count": 1,
            },
        ]
    )

    assert result["capital_migration_story"]["migration_type"] == "internal_rotation"
    assert result["capital_migration_story"]["from"] == "算力"
    assert result["capital_migration_story"]["to"] == "半导体"
    assert result["capital_migration"] == result["capital_migration_story"]["summary"]


def test_single_target_cannot_create_a_cross_section_leaderboard():
    result = compare_research_targets(
        [
            {
                "name": "浪潮信息",
                "change_pct": 2.4,
                "main_flow_1d_yi": 3.2,
                "breadth": 1,
                "leader_count": 1,
                "trade_date": "2026-07-14",
            }
        ]
    )

    assert result["status"] == "insufficient_evidence"
    assert result["sample_size"] == 1
    assert result["ranking"] == []
    assert result["leaders"] == []
    assert result["followers"] == []
    assert result["laggards"] == []
    assert result["false_strength"] == []
    assert "不生成" in result["capital_migration"]


def test_cross_section_requires_same_observation_date_for_roles():
    result = compare_research_targets(
        [
            {
                "name": "半导体",
                "change_pct": 4.2,
                "main_flow_1d_yi": 28.0,
                "breadth": 72,
                "leader_count": 6,
                "trade_date": "2026-07-14",
            },
            {
                "name": "PCB",
                "change_pct": 2.1,
                "main_flow_1d_yi": 8.0,
                "breadth": 35,
                "leader_count": 2,
                "trade_date": "2026-07-11",
            },
        ]
    )

    assert result["status"] == "incomparable_evidence"
    assert result["ranking"] == []
    assert "时间口径" in result["capital_migration"]
