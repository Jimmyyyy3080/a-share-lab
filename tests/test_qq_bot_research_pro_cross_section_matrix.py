from qq_bot.research_pro.cross_section_matrix import build_cross_section_matrix


def test_cross_section_matrix_classifies_roles_with_reasons():
    matrix = build_cross_section_matrix(
        [
            {
                "name": "半导体",
                "category": "科技",
                "change_pct": 4.2,
                "main_flow_1d_yi": 28.0,
                "breadth": 72,
                "leader_count": 6,
                "catalyst_score": 78,
            },
            {
                "name": "PCB",
                "category": "科技",
                "change_pct": 2.1,
                "main_flow_1d_yi": 8.0,
                "breadth": 35,
                "leader_count": 2,
                "catalyst_score": 45,
            },
            {
                "name": "算力",
                "category": "科技",
                "change_pct": 5.0,
                "main_flow_1d_yi": -3.0,
                "breadth": 12,
                "leader_count": 1,
            },
            {
                "name": "医药",
                "category": "防御",
                "change_pct": -0.5,
                "main_flow_1d_yi": -2.0,
                "breadth": 8,
                "leader_count": 0,
            },
            {
                "name": "消费",
                "category": "消费",
                "change_pct": 0.4,
                "breadth": 18,
                "leader_count": 0,
            },
        ]
    )

    assert matrix["leaders"][0]["name"] == "半导体"
    assert matrix["followers"][0]["name"] == "PCB"
    assert matrix["false_strength"][0]["name"] == "算力"
    assert matrix["laggards"][0]["name"] == "医药"
    assert matrix["watch_only"][0]["name"] == "消费"
    assert matrix["rows"][0]["role"] == "带队"
    assert "资金" in matrix["leaders"][0]["reason"]
    assert "资金未核验" in matrix["watch_only"][0]["reason"]


def test_cross_section_matrix_does_not_render_missing_flow_as_zero():
    matrix = build_cross_section_matrix(
        [
            {
                "name": "机器人",
                "change_pct": 1.6,
                "breadth": 20,
                "leader_count": 1,
            }
        ]
    )

    row = matrix["rows"][0]
    assert row["capital_score"] is None
    assert "capital_missing" in row["quality_flags"]
    assert "0.00 亿" not in row["reason"]
    assert "资金未核验" in row["reason"]


def test_cross_section_matrix_does_not_score_missing_dimensions_as_zero():
    matrix = build_cross_section_matrix(
        [
            {
                "name": "机器人",
                "change_pct": 1.6,
                "breadth": None,
                "leader_count": None,
                "main_flow_1d_yi": None,
            }
        ]
    )

    row = matrix["rows"][0]
    assert row["capital_score"] is None
    assert row["breadth_score"] is None
    assert row["leadership_score"] is None
    assert row["available_weight"] == 25
    assert row["coverage"] == 0.25
    assert row["total_score"] is not None
