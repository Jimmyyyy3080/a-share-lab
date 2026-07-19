from __future__ import annotations

from qq_bot.research_pro.writer import (
    build_research_pro_llm_payload,
    render_research_pro_with_llm,
    render_comparison_research_pro,
    render_multi_sector_capital_research,
    render_sector_research_pro,
    render_stock_research_pro,
    verify_numeric_claims,
)


def _stock_evidence() -> dict:
    return {
        "research_pro_pack": {
            "target": {"code": "000977", "name": "浪潮信息"},
            "quote": {
                "price": 70.68,
                "change_pct": 1.39,
                "amount": 5200000000,
                "quote_time": "2026-07-07 12:05:51",
            },
            "sector_context": {
                "primary": {"name": "算力", "change_pct": 2.3, "up_count": 72, "down_count": 18}
            },
            "capital_flow": {"periods": {"1d": 120000000, "5d": 520000000}},
            "daily_technical": {"ma5": 68.0, "ma20": 61.0, "r5": 7.8},
            "fundamentals": {"latest_period": "2026Q1"},
            "announcements": [],
            "reports": [],
            "quality": {"missing_domains": []},
        },
        "research_pro_score": {
            "show_score": True,
            "total": 72,
            "rating": "值得跟踪",
            "dimensions": {
                "market_environment": {"score": 12, "valid": True},
                "industry_theme": {"score": 15, "valid": True},
                "price_volume": {"score": 11, "valid": True},
                "capital": {"score": 15, "valid": True},
                "fundamentals_events": {"score": 12, "valid": True},
                "technical": {"score": 14, "valid": True},
                "risk": {"score": 8, "valid": True},
            },
            "positive_contributors": ["板块涨幅 2.30%", "资金净流入合计约 6.40 亿"],
            "negative_contributors": [],
            "follow_up_signals": ["板块能否继续扩散", "个股成交额能否维持"],
        },
    }


def test_render_stock_research_pro_outputs_complete_sections_without_backend_terms():
    text = render_stock_research_pro(_stock_evidence())

    assert "🔎 个股研究｜浪潮信息（000977）" in text
    assert "【结论】" in text
    assert "【盘面】" in text
    assert "【多维评分】" in text
    assert "市场环境" in text
    assert "题材" in text
    assert "量价" in text
    assert "【我的判断】" in text
    assert "【后续观察】" in text
    for forbidden in ("cache", "open_not_checked", "artifact", "fresh", "risk_off", "**", "#"):
        assert forbidden not in text


def test_render_stock_research_pro_contains_research_style_framework_sections():
    evidence = _stock_evidence()
    evidence["research_pro_pack"]["market_context"] = {
        "regime": "risk_on",
        "up_count": 3200,
        "down_count": 1800,
    }
    evidence["research_pro_pack"]["fundamentals"] = {
        "latest_period": "2026Q1",
        "revenue": 18_600_000_000,
        "net_profit": 1_240_000_000,
    }
    evidence["research_pro_pack"]["announcements"] = [
        {"date": "2026-07-06", "title": "中标重大算力服务器项目"}
    ]
    evidence["research_pro_pack"]["reports"] = [
        {"organization": "示例证券", "rating": "增持", "title": "AI 服务器景气度延续"}
    ]
    evidence["research_pro_pack"]["dragon_tiger"] = {
        "records": [{"name": "浪潮信息", "net_buy_yuan": 220_000_000}]
    }

    text = render_stock_research_pro(evidence)

    for label in (
        "【市场环境】",
        "【产业与题材】",
        "【基本面与事件】",
        "【资金流向】",
        "【技术面】",
        "【多维评分】",
    ):
        assert label in text
    assert "风险偏好回升" in text
    assert "营业收入 186.00 亿" in text
    assert "净利润 12.40 亿" in text
    assert "中标重大算力服务器项目" in text
    assert "示例证券：增持" in text
    assert "龙虎榜净流入 2.20 亿" in text


def test_stock_writer_explains_primary_sector_flow_in_industry_section():
    evidence = _stock_evidence()
    evidence["requested_intents"] = ["overview", "risk"]
    evidence["research_pro_pack"]["sector_context"]["primary"].update(
        {
            "main_net_yuan": -1_759_435_494,
            "up_count": 25,
            "down_count": 248,
        }
    )

    text = render_stock_research_pro(evidence)

    assert "所属板块主力净流出 17.59 亿元" in text
    assert "上涨 25 只" in text
    assert "下跌 248 只" in text


def test_market_writer_does_not_present_empty_sentiment_sample_as_real_zero_counts():
    evidence = _stock_evidence()
    evidence["requested_intents"] = ["overview", "risk"]
    evidence["research_pro_pack"]["market_context"] = {
        "regime": "risk_off",
        "up_count": 397,
        "down_count": 4729,
        "sample_count": 0,
        "limit_up_count": 0,
        "limit_down_count": 0,
    }

    text = render_stock_research_pro(evidence)

    assert "上涨 397 家" in text
    assert "下跌 4729 家" in text
    assert "涨停 0 家" not in text
    assert "跌停 0 家" not in text


def test_data_boundaries_translate_backend_field_names_to_reader_language():
    evidence = _stock_evidence()
    evidence["requested_intents"] = ["overview", "risk"]
    result = {
        "data_gaps": [
            "缺少锂电池板块龙头股信息（research_pro_comparison.leaders为空）。",
        ],
        "data_caveats": [
            "daily_basis和intraday_overlay同为2026-07-17，但confirmed_close为false。",
        ],
    }

    text = render_stock_research_pro(evidence, research_result=result)

    assert "前排个股" in text
    assert "已确认历史日线" in text
    assert "盘中行情" in text
    assert "收盘确认状态" in text
    for backend_term in (
        "research_pro_comparison",
        "daily_basis",
        "intraday_overlay",
        "confirmed_close",
    ):
        assert backend_term not in text


def test_render_sector_research_pro_names_leaders_and_capital_flow():
    text = render_sector_research_pro(
        {
            "research_pro_pack": {
                "sector": {"name": "半导体"},
                "market": {"change_pct": 3.8, "up_count": 72, "down_count": 18},
                "leaders": [
                    {"name": "中芯国际", "code": "688981", "change_pct": 8.1, "amount": 3100000000},
                    {"name": "寒武纪", "code": "688256", "change_pct": 6.5, "amount": 2600000000},
                ],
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

    assert text.startswith("📡 主题研究｜半导体")
    assert "中芯国际(688981)" in text
    assert "近 1 日主力净流入 15.00 亿元" in text
    assert "当前事件数据未匹配到可用于解释本轮波动" in text
    assert "当前暂无明确事件催化" not in text
    assert "明确催化证据缺失" not in text
    assert "明确催化数据未取到" in text
    assert "【我的判断】" in text


def test_sector_leader_and_buyability_question_answers_both_requirements():
    text = render_sector_research_pro(
        {
            "requested_intents": [
                "leader_identification",
                "buyability",
                "risk",
            ],
            "research_pro_pack": {
                "sector": {"name": "半导体"},
                "market": {
                    "change_pct": -1.2,
                    "up_count": 24,
                    "down_count": 81,
                },
                "leaders": [
                    {
                        "name": "中芯国际",
                        "code": "688981",
                        "change_pct": 1.8,
                    }
                ],
                "capital_flow": {
                    "periods": {
                        "1d": -1_200_000_000,
                        "5d": 3_500_000_000,
                    }
                },
            },
            "research_pro_score": {
                "show_score": False,
                "rating": "暂不定级",
                "valid_dimension_count": 3,
                "dimension_count": 5,
                "positive_contributors": ["前排个股中芯国际相对抗跌"],
                "negative_contributors": [
                    "板块下跌 1.20%",
                    "近 1 日资金净流出",
                ],
                "follow_up_signals": ["观察资金是否重新回流"],
            },
        }
    )

    assert "当前前排：中芯国际(688981)" in text
    assert "【研究状态】" in text
    assert "【支持证据】" in text
    assert "【反对证据】" in text
    assert "【确认条件】" in text
    assert "【失效条件】" in text


def test_sector_buyability_does_not_treat_bare_leader_name_as_support():
    text = render_sector_research_pro(
        {
            "requested_intents": [
                "leader_identification",
                "buyability",
                "risk",
            ],
            "research_pro_pack": {
                "sector": {"name": "半导体"},
                "market": {
                    "change_pct": -3.24,
                    "up_count": 20,
                    "down_count": 161,
                },
                "leaders": [{"name": "沐曦股份-U"}],
                "capital_flow": {"periods": {"1d": -5_550_000_000}},
            },
            "research_pro_score": {
                "show_score": False,
                "rating": "暂不定级",
                "valid_dimension_count": 3,
                "dimension_count": 5,
                "positive_contributors": [],
                "negative_contributors": ["板块下跌 3.24%"],
                "follow_up_signals": ["观察资金是否重新回流"],
            },
        }
    )

    support = text.split("【支持证据】", 1)[1].split("【反对证据】", 1)[0]
    opposition = text.split("【反对证据】", 1)[1].split("【确认条件】", 1)[0]
    assert "沐曦股份-U" not in support
    assert "当前未形成支持信号" in support
    assert "主力净流出 55.50 亿" in support
    assert "主力净流出 55.50 亿" in opposition


def test_sector_writer_repairs_incomplete_model_state_phrase_without_losing_counts():
    text = render_sector_research_pro(
        {
            "research_pro_pack": {
                "sector": {"name": "半导体"},
                "market": {"change_pct": -3.24},
                "leaders": [],
                "capital_flow": {"periods": {}},
            },
            "research_pro_score": {
                "show_score": False,
                "rating": "暂不定级",
                "positive_contributors": [],
                "negative_contributors": ["板块下跌 3.24%"],
                "follow_up_signals": [],
            },
        },
        research_result={
            "confirmed_facts": [
                {
                    "text": "截至2026-07-17，市场整体处于状态，上涨397家，下跌4729家。",
                    "evidence_ids": ["E1"],
                }
            ]
        },
    )

    assert "处于状态" not in text
    assert "上涨397家，下跌4729家" in text


def test_sector_writer_translates_raw_missing_domain_keys_for_users():
    text = render_sector_research_pro(
        {
            "research_pro_pack": {
                "sector": {"name": "数据中心"},
                "market": {"change_pct": -1.0},
                "leaders": [],
                "capital_flow": {"periods": {}},
            },
            "research_pro_score": {
                "show_score": False,
                "rating": "暂不定级",
                "positive_contributors": [],
                "negative_contributors": ["板块下跌 1.00%"],
                "follow_up_signals": [],
            },
        },
        research_result={
            "confirmed_facts": [
                {
                    "text": "板块龙头为日科化学（根据research_pro_pack.leaders）。",
                    "evidence_ids": ["E1"],
                }
            ],
            "data_gaps": ["catalysts", "sector_flow"],
            "data_caveats": ["sector_flow数据可能滞后"],
        },
    )

    assert "\n5. catalysts" not in text
    assert "research_pro_pack" not in text
    assert "板块龙头为日科化学" in text
    assert "催化事件数据本次未取到" in text
    assert "板块资金流向数据本次未取到" in text
    assert "板块资金流向数据可能滞后" in text


def test_render_negative_sector_uses_pressure_copy_and_hides_missing_leader_code():
    text = render_sector_research_pro(
        {
            "research_pro_pack": {
                "sector": {"name": "锂电池"},
                "market": {"change_pct": -4.65},
                "leaders": [{"name": "鹏辉能源", "change_pct": None, "amount": None}],
                "capital_flow": {"periods": {}},
                "catalysts": [],
            },
            "research_pro_score": {
                "show_score": False,
                "rating": "证据不完整",
                "positive_contributors": [],
                "negative_contributors": ["板块下跌 4.65%", "前排个股涨跌幅证据缺失"],
                "follow_up_signals": ["观察能否止跌并恢复扩散"],
            },
        }
    )

    assert "锂电池当前下跌 4.65%" in text
    assert "当前不是进攻结构" in text
    assert "鹏辉能源" in text
    assert "鹏辉能源 涨跌幅未核验" not in text
    assert "(--" not in text
    assert "等领涨" not in text


def test_sector_capital_question_degrades_directly_without_full_template_when_flow_missing():
    text = render_sector_research_pro(
        {
            "requested_intents": ["sector_outlook", "capital_flow"],
            "latest_trade_date": "2026-07-13",
            "research_pro_pack": {
                "sector": {"name": "机器人"},
                "market": {"change_pct": -3.26},
                "leaders": [{"name": "埃斯顿"}],
                "capital_flow": {"periods": {}},
                "catalysts": [],
            },
            "research_pro_score": {
                "show_score": False,
                "rating": "证据不完整",
                "positive_contributors": [],
                "negative_contributors": ["板块资金证据缺失"],
                "follow_up_signals": ["核对资金是否由流出转为回流"],
            },
        }
    )

    assert "机器人资金方向目前无法确认" in text
    assert "资金数据暂不可用" in text
    assert "板块涨跌幅 -3.26%" in text
    assert "【资金流向】" in text
    assert "【多维评分】" not in text
    assert "【催化与归因】" not in text
    assert text.count("仅供研究观察") == 1


def test_multi_sector_capital_writer_consolidates_missing_and_available_flows_once():
    text = render_multi_sector_capital_research(
        [
            {"name": "机器人", "as_of": "2026-07-14", "change_pct": -3.26, "periods": {}},
            {"name": "军工", "as_of": "2026-07-14", "change_pct": -5.70, "periods": {"1d": -800_000_000}},
            {"name": "创新药", "as_of": "2026-07-14", "change_pct": -0.26, "periods": {}},
        ]
    )

    assert text.startswith("📊 多板块资金对比｜机器人、军工、创新药")
    assert "军工：近 1 日主力净流出 8.00 亿" in text
    assert "机器人：资金数据暂不可用" in text
    assert "创新药：资金数据暂不可用" in text
    assert text.count("【数据限制】") == 1
    assert text.count("【后续观察】") == 1
    assert text.count("仅供研究观察") == 1


def test_buyability_question_does_not_repeat_confirmation_as_follow_up():
    evidence = _stock_evidence()
    evidence["requested_intents"] = ["overview", "buyability", "risk"]

    text = render_stock_research_pro(evidence)

    assert text.count("板块能否继续扩散") == 1
    assert text.count("个股成交额能否维持") == 1


def test_stock_overview_query_uses_complete_research_sections():
    evidence = _stock_evidence()
    evidence["requested_intents"] = ["overview", "trend", "risk"]
    evidence["research_pro_score"]["negative_contributors"] = [
        "股价若跌破 MA20，当前趋势判断需要下调"
    ]

    text = render_stock_research_pro(evidence)

    assert "【多维评分】" in text
    assert "【正面证据】" in text
    assert "【反面证据】" in text
    assert "【归因拆解】" in text
    assert "【我的判断】" in text


def test_stock_writer_shows_margin_balance_without_calling_it_main_flow():
    evidence = _stock_evidence()
    evidence["requested_intents"] = ["overview", "capital_flow", "risk"]
    evidence["research_pro_pack"]["capital_flow"] = {
        "periods": {},
        "margin": {
            "as_of": "2026-07-14",
            "latest_balance_yuan": 1_406_000_000,
            "previous_balance_yuan": 1_382_000_000,
            "change_yuan": 24_000_000,
        },
    }

    text = render_stock_research_pro(evidence)

    assert "融资余额：2026-07-14 为 14.06 亿元" in text
    assert "较上一交易日增加 0.24 亿元" in text
    assert "主力净流入" not in text


def test_stock_judgment_combines_model_view_with_deterministic_price_sector_and_technical_read():
    evidence = _stock_evidence()
    evidence["requested_intents"] = ["overview", "trend", "risk"]
    evidence["research_pro_pack"]["quote"].update({"price": 62.30, "change_pct": -7.0})
    evidence["research_pro_pack"]["sector_context"]["primary"].update(
        {
            "name": "锂电池",
            "change_pct": -4.82,
            "main_net_yuan": 199_153_152,
        }
    )
    evidence["research_pro_pack"]["daily_technical"] = {"ma5": 67.72, "ma20": 83.00}
    evidence["research_pro_pack"]["capital_flow"] = {
        "periods": {},
        "margin": {
            "as_of": "2026-07-14",
            "latest_balance_yuan": 1_405_996_775,
            "previous_balance_yuan": 1_405_743_736,
            "change_yuan": 253_039,
        },
    }
    result = {
        "interpretations": [
            {"text": "当前重点是个股能否随锂电池板块一起止跌。"}
        ]
    }

    text = render_stock_research_pro(evidence, research_result=result)
    judgment = text.split("【我的判断】", 1)[1].split("\n\n【", 1)[0]

    assert "当前重点是个股能否随锂电池板块一起止跌" in judgment
    assert "个股与锂电池当前同步走弱" in judgment
    assert "板块资金与价格背离" in judgment
    assert "现价低于 MA5 和 MA20" in judgment


def test_llm_payload_contains_only_research_pro_allowlist():
    evidence = {
        "research_pro_pack": {
            "quote": {"price": 10.0},
            "driver_attribution": {"drivers": [{"label": "资金轮动", "summary": "1 日主力净流入"}]},
        },
        "research_pro_score": {"total": 70},
        "token": "secret",
        "raw_payload": {"x": 1},
    }
    payload = build_research_pro_llm_payload(evidence, answer_type="stock_full")

    assert "token" not in payload
    assert "raw_payload" not in payload
    assert payload["answer_type"] == "stock_full"
    assert payload["driver_attribution"]["drivers"][0]["label"] == "资金轮动"
    assert "盘中交易员" in payload["style"]


def test_verify_numeric_claims_rejects_changed_numbers():
    evidence = {"research_pro_pack": {"quote": {"price": 10.0, "change_pct": 2.5}}}

    assert verify_numeric_claims({"numeric_claims": [{"path": "quote.price", "value": 10.0}]}, evidence)
    assert not verify_numeric_claims({"numeric_claims": [{"path": "quote.price", "value": 11.0}]}, evidence)


def test_writer_preserves_real_zero_but_never_turns_missing_values_into_zero():
    evidence = _stock_evidence()
    pack = evidence["research_pro_pack"]
    pack["market_context"] = {"regime": "neutral", "up_count": 0, "down_count": None}
    pack["quote"] = {
        "price": 0,
        "change_pct": 0,
        "amount": None,
        "quote_time": "2026-07-10 15:00:00",
    }
    pack["sector_context"]["primary"].update(
        {"change_pct": None, "up_count": 0, "down_count": None}
    )
    pack["capital_flow"] = {"periods": {"1d": 0, "5d": None}}

    text = render_stock_research_pro(evidence)

    assert "实时价格 0.00 元，涨跌幅 +0.00%" in text
    assert "涨跌家数：上涨 0 家" in text
    assert "下跌 未核验 家" not in text
    assert "近 1 日主力持平 0.00 亿元" in text
    assert "近 5 日主力" not in text
    assert "板块涨幅 +0.00%" not in text
    assert "下跌 0 只" not in text


def test_llm_body_with_unlisted_number_falls_back_to_deterministic_writer():
    class Provider:
        def summarize(self, payload):
            return {
                "text": (
                    '{"title":"研究结果","conclusion":"目标价 99.99 元",'
                    '"sections":[],"numeric_claims":[]}'
                )
            }

    text = render_research_pro_with_llm(_stock_evidence(), Provider(), "stock_full")

    assert "99.99" not in text
    assert text.startswith("🔎 个股研究｜浪潮信息")


def test_focused_capital_question_only_renders_available_evidence_sections():
    text = render_stock_research_pro(
        {
            "requested_intents": ["capital_flow", "risk"],
            "research_pro_pack": {
                "target": {"code": "300001", "name": "示例股份"},
                "quote": {
                    "price": 12.34,
                    "change_pct": 1.25,
                    "quote_time": "2026-07-14 10:30:00",
                },
                "capital_flow": {
                    "periods": {"1d": 120_000_000, "3d": -80_000_000, "5d": None}
                },
            },
            "research_pro_score_v2": {
                "show_score": False,
                "rating": "等待确认",
                "positive_contributors": ["近 1 日资金回流"],
                "negative_contributors": ["近 3 日资金仍为净流出"],
                "follow_up_signals": ["观察短期回流能否延续"],
            },
        }
    )

    assert text.index("【结论】") < text.index("【资金流向】")
    assert "近 1 日主力净流入 1.20 亿元" in text
    assert "近 3 日主力净流出 0.80 亿元" in text
    assert "【市场环境】" not in text
    assert "【基本面】" not in text
    assert "【技术面】" not in text
    assert "所属方向" not in text
    assert "未核验" not in text
    assert "等待更多" not in text
    assert text.count("仅供研究观察") == 1


def test_buyability_question_answers_research_state_without_using_disclaimer_as_answer():
    evidence = _stock_evidence()
    evidence["requested_intents"] = ["overview", "buyability", "risk"]

    text = render_stock_research_pro(evidence)

    assert "【研究状态】" in text
    assert any(label in text for label in ("可继续研究", "等待确认", "风险偏高"))
    assert "【支持证据】" in text
    assert "【反对证据】" in text
    assert "【确认条件】" in text
    assert "【失效条件】" in text
    assert text.index("【研究状态】") < text.index("仅供研究观察")


def test_stock_conclusion_names_co_weakness_instead_of_waiting_confirmation():
    text = render_stock_research_pro(
        {
            "research_pro_pack": {
                "target": {"code": "002192", "name": "融捷股份"},
                "quote": {"price": 62.30, "change_pct": -7.0, "amount": 1_500_000_000},
                "sector_context": {
                    "primary": {
                        "name": "锂电池",
                        "change_pct": -4.82,
                        "up_count": 4,
                        "down_count": 29,
                    }
                },
            },
            "research_pro_score_v2": {
                "show_score": False,
                "rating": "暂不定级",
                "positive_contributors": ["成交额可用"],
                "negative_contributors": ["个股下跌 7.00%", "板块下跌 4.82%"],
                "follow_up_signals": [],
            },
        }
    )

    assert "承压观察" in text
    assert "个股与板块同步走弱" in text
    assert "先看个股能否缩窄跌幅" in text
    assert "等待确认" not in text


def test_verified_reasoning_is_used_after_claim_verification_instead_of_discarded():
    evidence = _stock_evidence()
    result = {
        "summary": "量价与短期资金同步改善，但板块扩散仍决定持续性。",
        "interpretations": [
            {"text": "当前更像核心股主动走强，尚未形成全面扩散。", "evidence_ids": ["E1"]}
        ],
        "watch_points": ["观察板块上涨家数与成交额能否继续增加"],
        "failure_signals": [{"text": "资金转为净流出且价格跌破短期均线。", "evidence_ids": ["E1"]}],
    }

    text = render_stock_research_pro(evidence, research_result=result)

    assert "量价与短期资金同步改善" in text
    assert "当前更像核心股主动走强" in text
    assert "资金转为净流出且价格跌破短期均线" in text


def test_verified_deep_reasoning_sections_are_preserved_in_final_writer():
    evidence = _stock_evidence()
    result = {
        "summary": "价格、资金与板块扩散尚未形成同向确认，当前属于弱势观察。",
        "confirmed_facts": [
            {"text": "近 1 日主力资金为净流出。", "evidence_ids": ["E1"]}
        ],
        "interpretations": [
            {
                "text": "下跌不只是价格波动，资金撤出与板块承压共同降低反弹持续性。",
                "evidence_ids": ["E1"],
            }
        ],
        "cross_section": [
            {
                "text": "相对同板块前排，个股价格与资金表现都偏弱。",
                "evidence_ids": ["E1"],
            }
        ],
        "capital_migration": [
            {
                "text": "资金没有从板块回流到个股，当前更像撤退而非内部轮动。",
                "evidence_ids": ["E1"],
            }
        ],
        "hypotheses": [
            {
                "text": "若板块先修复而个股仍无资金回流，弱势可能来自个股自身。",
                "verification_needed": "核对后续资金与同板块相对强弱",
            }
        ],
        "trigger_conditions": [
            {
                "text": "价格止跌、资金回流且板块扩散改善三项至少同步出现。",
                "evidence_ids": ["E1"],
            }
        ],
        "failure_signals": [
            {
                "text": "资金继续净流出且价格结构进一步走弱。",
                "evidence_ids": ["E1"],
            }
        ],
        "data_gaps": ["融资余额当前只覆盖到最近一个可用交易日。"],
        "data_caveats": ["公告与行情来源日期不同，不能按同一时点硬比较。"],
    }

    text = render_stock_research_pro(evidence, research_result=result)

    for expected in (
        "【已确认事实】",
        "近 1 日主力资金为净流出",
        "【归因拆解】",
        "资金撤出与板块承压共同降低反弹持续性",
        "相对同板块前排",
        "撤退而非内部轮动",
        "待验证：若板块先修复",
        "【确认条件】",
        "价格止跌、资金回流且板块扩散改善",
        "【数据边界】",
        "融资余额当前只覆盖",
        "公告与行情来源日期不同",
    ):
        assert expected in text


def test_overview_omits_placeholder_paths_and_duplicate_role_sections():
    evidence = _stock_evidence()
    evidence["requested_intents"] = ["overview", "trend", "risk"]
    evidence["research_pro_comparison"] = {
        "matrix_summary": {
            "leaders": "带队：所属方向。样本不足。",
            "followers": "补涨：所属方向。等待确认。",
        },
        "leaders": [{"name": "所属方向"}],
        "followers": [{"name": "所属方向"}],
    }
    evidence["research_pro_scenarios"] = [
        {
            "path": "A",
            "name": "强势延续",
            "likelihood": "相对更高",
            "evidence_basis": "样本不足",
            "trigger_conditions": ["等待确认"],
            "failure_signals": ["所属方向失效"],
        }
    ]

    text = render_stock_research_pro(evidence)

    assert text.index("【结论】") < text.index("【盘面】")
    assert "【路径推演】" not in text
    assert "【谁带队】" not in text
    assert "【谁补涨】" not in text
    assert "所属方向" not in text
    assert "样本不足" not in text
    assert text.count("仅供研究观察") == 1


def test_comparison_writer_answers_first_with_dated_two_sided_evidence():
    text = render_comparison_research_pro(
        {
            "research_pro_comparison": {
                "condition_text": "如果半导体回调",
                "leader_code": "000977",
                "decisive_metric_count": 5,
                "subjects": [
                    {
                        "code": "000977",
                        "name": "浪潮信息",
                        "as_of": "2026-07-12",
                        "price": 80.0,
                        "pct_20d": 8.0,
                        "pct_60d": 20.0,
                        "drawdown_20d": -5.0,
                        "volatility_20d": 8.0,
                        "rps20": 80.0,
                        "advantages": ["20日趋势", "回撤控制", "相对强度"],
                    },
                    {
                        "code": "603019",
                        "name": "中科曙光",
                        "as_of": "2026-07-12",
                        "price": 70.0,
                        "pct_20d": 3.0,
                        "pct_60d": 12.0,
                        "drawdown_20d": -9.0,
                        "volatility_20d": 12.0,
                        "rps20": 65.0,
                        "advantages": [],
                    },
                ],
                "limitations": [],
            }
        }
    )

    assert text.index("【结论】") < text.index("【对比证据】")
    assert "如果半导体回调" in text
    assert "浪潮信息" in text and "中科曙光" in text
    assert "2026-07-12" in text
    assert "20日涨跌" in text and "20日回撤" in text and "RPS20" in text
    assert "当前证据不足，先保持观察" not in text
    assert "40%" not in text
    assert text.count("仅供研究观察") == 1
