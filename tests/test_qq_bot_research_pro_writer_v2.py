from qq_bot.research_pro.writer import render_stock_research_pro


def test_writer_v2_outputs_trader_research_sections_without_trading_advice():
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
                "dimensions": {"industry_theme": {"weight": 20, "contribution": 16}},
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
                },
                {
                    "path": "B",
                    "name": "分歧震荡",
                    "probability": "35%",
                    "trigger_conditions": ["前排分化"],
                    "failure_signals": ["炸板增多"],
                    "watch_points": ["看修复"],
                },
                {
                    "path": "C",
                    "name": "回落降温",
                    "probability": "25%",
                    "trigger_conditions": ["前排失去承接"],
                    "failure_signals": ["重新放量"],
                    "watch_points": ["看缩量"],
                },
            ],
        }
    )

    for term in ("【谁带队】", "【谁补涨】", "【谁掉队】", "【路径推演】", "【确认信号】"):
        assert term in text
    assert "半导体" in text
    assert "路径 A" in text
    for forbidden in ("买入", "卖出", "荐股", "cache", "#", "**"):
        assert forbidden not in text


def test_writer_v2_renders_formal_score_paths_and_capital_migration():
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                "target": {"code": "000977", "name": "浪潮信息"},
                "quote": {
                    "price": 70.68,
                    "change_pct": 3.2,
                    "amount": 5200000000,
                    "quote_time": "2026-07-08 10:31:00",
                },
                "sector_context": {
                    "primary": {
                        "name": "半导体",
                        "change_pct": 4.2,
                        "up_count": 72,
                        "down_count": 18,
                    }
                },
                "capital_flow": {"periods": {"1d": 180000000, "5d": 620000000}},
                "daily_technical": {"ma5": 68, "ma20": 61, "r5": 7.8},
            },
            "research_pro_score_v2": {
                "total": 72,
                "rating": "值得跟踪",
                "show_score": True,
                "human_meaning": "主线观察",
                "confidence": "high",
                "dimensions": {
                    "market_environment": {
                        "label": "市场环境",
                        "contribution": 12,
                        "weight": 15,
                        "status": "加分",
                        "human_line": "市场环境 12/15：加分。风险偏好回升。",
                    },
                    "industry_theme": {
                        "label": "题材强度",
                        "contribution": 18,
                        "weight": 20,
                        "status": "加分",
                        "human_line": "题材强度 18/20：加分。半导体涨幅 4.20%。",
                    },
                    "price_volume": {
                        "label": "量价结构",
                        "contribution": 13,
                        "weight": 20,
                        "status": "加分",
                        "human_line": "量价结构 13/20：加分。成交额 52.00 亿。",
                    },
                    "capital": {
                        "label": "资金流向",
                        "contribution": 15,
                        "weight": 20,
                        "status": "加分",
                        "human_line": "资金流向 15/20：加分。资金净流入。",
                    },
                },
                "positive_contributors": ["板块扩散 72 涨 / 18 跌"],
                "negative_contributors": [],
                "follow_up_signals": ["前排是否继续放量"],
            },
            "research_pro_comparison": {
                "capital_migration": "资金最集中在半导体，PCB偏跟随，医药暂时掉队。",
                "group_summaries": {
                    "leaders": "带队：半导体。涨幅和资金同步。",
                    "followers": "补涨：PCB。资金跟随但扩散弱一些。",
                    "laggards": "掉队：医药。资金承接偏弱。",
                    "false_strength": "假强：算力。涨幅有但资金不足。",
                },
                "leaders": [{"name": "半导体", "reason": "涨幅和资金同步"}],
                "followers": [{"name": "PCB", "reason": "资金跟随"}],
                "laggards": [{"name": "医药", "reason": "承接偏弱"}],
                "false_strength": [{"name": "算力", "reason": "涨幅有但资金不足"}],
            },
            "research_pro_scenarios": [
                {
                    "path": "A",
                    "name": "强势延续",
                    "probability": "40%",
                    "evidence_basis": "半导体资金和扩散同步。",
                    "trigger_conditions": ["前排继续放量", "资金继续净流入"],
                    "failure_signals": ["前排冲高回落", "资金转弱"],
                    "watch_points": ["看后排扩散"],
                    "calibration_note": "概率只是情景权重，不代表确定结果。",
                },
                {
                    "path": "B",
                    "name": "分歧震荡",
                    "probability": "35%",
                    "evidence_basis": "资金守前排但后排放慢。",
                    "trigger_conditions": ["前排分化"],
                    "failure_signals": ["炸板增多"],
                    "watch_points": ["看修复"],
                },
                {
                    "path": "C",
                    "name": "回落降温",
                    "probability": "25%",
                    "evidence_basis": "扩散和资金一起收缩。",
                    "trigger_conditions": ["前排失去承接"],
                    "failure_signals": ["重新放量"],
                    "watch_points": ["看缩量"],
                },
            ],
        }
    )

    for term in (
        "【多维评分】",
        "市场环境 12/15",
        "题材强度 18/20",
        "资金迁移",
        "资金最集中在半导体",
        "路径 A：强势延续",
        "逻辑：半导体资金和扩散同步",
        "触发：前排继续放量",
        "失效：前排冲高回落",
        "概率只是情景权重",
    ):
        assert term in text
    assert "【基础评分】" not in text
    assert "。。" not in text
    assert "在 半导体" not in text
    for forbidden in ("买入", "卖出", "荐股", "cache", "#", "**"):
        assert forbidden not in text


def test_writer_v2_renders_wenzhi_style_structure_migration_and_catalyst_conviction():
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                "target": {"code": "000977", "name": "浪潮信息"},
                "quote": {"price": 63.79, "change_pct": 3.16, "amount": 4_706_000_000, "quote_time": "2026-07-08 10:30:00"},
                "sector_context": {"primary": {"name": "半导体", "change_pct": 4.2, "up_count": 72, "down_count": 18}},
                "capital_flow": {"periods": {"1d": 280_000_000, "5d": 620_000_000}},
                "catalyst_conviction": {
                    "score": 82,
                    "level": "strong",
                    "summary": "政策催化、业绩预期已有可核验证据，核心线索是国家级算力政策落地，催化强度为strong。",
                    "verified_drivers": [{"label": "政策催化", "summary": "国家级算力政策落地"}],
                    "watch_only_drivers": [],
                    "missing_drivers": ["海外映射"],
                },
            },
            "research_pro_score_v2": {"total": 76, "rating": "主线观察", "show_score": True, "follow_up_signals": ["半导体前排是否继续放量"]},
            "research_pro_comparison": {
                "capital_migration_story": {
                    "migration_type": "internal_rotation",
                    "from": "算力",
                    "to": "半导体",
                    "summary": "资金最集中在半导体，更像在科技内部轮动，从算力流向半导体，不是整条线全面撤退。",
                    "evidence_lines": ["半导体：涨幅 4.20%，资金净流入约 28.00 亿，扩散 72"],
                    "watch_points": ["看半导体前排能否继续放量"],
                },
                "matrix": {
                    "rows": [
                        {"name": "半导体", "role": "带队", "reason": "半导体：涨幅 4.20%，资金净流入约 28.00 亿，扩散 72，价格、资金、扩散同步。"},
                        {"name": "PCB", "role": "补涨", "reason": "PCB：涨幅 2.10%，资金净流入约 8.00 亿，扩散 35，有资金跟随。"},
                        {"name": "算力", "role": "假强", "reason": "算力：涨幅 5.00%，资金净流出约 3.00 亿，扩散 12，价格先冲。"},
                    ]
                },
                "matrix_summary": {
                    "leaders": "带队：半导体。价格、资金、扩散同步。",
                    "followers": "补涨：PCB。有资金跟随。",
                    "laggards": "掉队：医药。承接偏弱。",
                    "false_strength": "假强：算力。价格先冲，资金确认不足。",
                },
            },
            "research_pro_scenarios": [
                    {
                        "path": "A",
                        "name": "强势延续",
                        "likelihood": "相对更高",
                        "calibration_status": "uncalibrated",
                    "evidence_basis": "半导体资金和扩散同步。",
                    "trigger_conditions": ["已验证催化继续被资金确认", "半导体前排继续放量"],
                    "failure_signals": ["资金转弱"],
                        "calibration_note": "路径只做相对排序，未经过历史校准，不代表确定结果。",
                }
            ],
        }
    )

    for term in (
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
        assert term in text
    for forbidden in ("买入", "卖出", "荐股", "cache", "artifact", "fresh", "stale", "#", "**"):
        assert forbidden not in text


def test_writer_v2_renders_role_aware_scenario_evolution():
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                "target": {"code": "000977", "name": "浪潮信息"},
                "quote": {"price": 63.79, "change_pct": 3.16, "amount": 4_706_000_000},
                "sector_context": {"primary": {"name": "半导体", "change_pct": 4.2, "up_count": 72, "down_count": 18}},
            },
            "research_pro_score_v2": {"total": 76, "rating": "主线观察", "show_score": True},
            "research_pro_scenarios": [
                {
                    "path": "A",
                    "name": "强势延续",
                    "likelihood": "相对更高",
                    "calibration_status": "uncalibrated",
                    "horizon": "明日到 1-3 个交易日",
                    "role_read": "带队：半导体；补涨：PCB；掉队：医药；假强：算力",
                    "capital_read": "资金从算力流向半导体，PCB跟随，医药掉队",
                    "desk_read": "半导体继续带队时，先看前排能否稳住成交；如果PCB开始补涨，说明资金不是只顶一两个点。",
                    "evidence_basis": "半导体资金和扩散同步。",
                    "trigger_conditions": ["半导体前排继续放量", "PCB开始补涨扩散"],
                    "failure_signals": ["半导体冲高回落", "资金由净流入转为净流出"],
                    "next_days": [
                        "明日：看半导体前排是否继续放量。",
                        "1-3日：看PCB能否补涨扩散。",
                        "3-5日：看资金是否继续留在半导体。",
                    ],
                    "calibration_note": "路径只做相对排序，未经过历史校准，不代表确定结果。",
                }
            ],
        }
    )

    for term in (
        "路径 A：强势延续（相对更高，明日到 1-3 个交易日）",
        "盘面角色：带队：半导体；补涨：PCB；掉队：医药；假强：算力",
        "演化：半导体继续带队",
        "资金：资金从算力流向半导体",
        "接下来盯：明日：看半导体前排是否继续放量",
        "1-3日：看PCB能否补涨扩散",
        "3-5日：看资金是否继续留在半导体",
    ):
        assert term in text
    for forbidden in ("买入", "卖出", "荐股", "cache", "artifact", "fresh", "stale", "#", "**"):
        assert forbidden not in text
