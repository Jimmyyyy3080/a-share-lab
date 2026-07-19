from qq_bot.research_pro.capital_migration import build_capital_migration_story
from qq_bot.research_pro.cross_section_matrix import build_cross_section_matrix


def _story(rows):
    return build_capital_migration_story(build_cross_section_matrix(rows))


def test_capital_migration_detects_internal_rotation():
    story = _story(
        [
            {
                "name": "半导体",
                "category": "科技",
                "change_pct": 4.2,
                "main_flow_1d_yi": 28,
                "main_flow_5d_yi": 52,
                "breadth": 72,
                "leader_count": 6,
            },
            {
                "name": "算力",
                "category": "科技",
                "change_pct": -1.4,
                "main_flow_1d_yi": -12,
                "main_flow_5d_yi": 30,
                "breadth": 16,
                "leader_count": 1,
            },
        ]
    )

    assert story["migration_type"] == "internal_rotation"
    assert story["from"] == "算力"
    assert story["to"] == "半导体"
    assert "科技内部" in story["summary"]
    assert story["watch_points"]


def test_capital_migration_detects_mainline_shift_and_risk_off():
    shift = _story(
        [
            {
                "name": "医药",
                "category": "防御",
                "change_pct": 3.8,
                "main_flow_1d_yi": 18,
                "breadth": 55,
                "leader_count": 3,
            },
            {
                "name": "半导体",
                "category": "科技",
                "change_pct": -2.0,
                "main_flow_1d_yi": -20,
                "breadth": 12,
                "leader_count": 0,
            },
        ]
    )
    risk_off = _story(
        [
            {"name": "半导体", "change_pct": -2.0, "main_flow_1d_yi": -12, "breadth": 10},
            {"name": "医药", "change_pct": -1.1, "main_flow_1d_yi": -6, "breadth": 8},
        ]
    )

    assert shift["migration_type"] == "mainline_shift"
    assert shift["from"] == "半导体"
    assert shift["to"] == "医药"
    assert "从半导体流向医药" in shift["summary"]
    assert risk_off["migration_type"] == "risk_off_outflow"
    assert "同步流出" in risk_off["summary"]


def test_capital_migration_detects_broad_rotation_and_weak_no_direction():
    broad = _story(
        [
            {"name": "半导体", "change_pct": 2.2, "main_flow_1d_yi": 8, "breadth": 36},
            {"name": "医药", "change_pct": 1.8, "main_flow_1d_yi": 7, "breadth": 31},
            {"name": "消费", "change_pct": 1.2, "main_flow_1d_yi": 6, "breadth": 28},
        ]
    )
    weak = _story(
        [
            {"name": "半导体", "change_pct": 0.2, "breadth": 10},
            {"name": "医药", "change_pct": -0.1, "breadth": 8},
        ]
    )

    assert broad["migration_type"] == "broad_rotation"
    assert "多方向都有资金试探" in broad["summary"]
    assert weak["migration_type"] == "weak_no_direction"
    assert "暂未看到清晰迁移" in weak["summary"]
