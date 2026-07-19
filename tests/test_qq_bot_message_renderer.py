from __future__ import annotations

import unittest

from qq_bot.qq_message_renderer import FIXED_RISK_LINE, render_sections, split_qq_message


class QQMessageRendererTest(unittest.TestCase):
    def test_stock_analysis_builds_conclusion_and_amount_from_verified_metrics(self) -> None:
        from qq_bot.qq_message_renderer import render_stock_analysis

        text = render_stock_analysis(
            {"summary": "", "interpretations": [], "watch_points": []},
            {
                "target": "000977",
                "resolved_target": {"name": "浪潮信息"},
                "quote_time": "2026-07-02 16:14:12",
                "data_status": "stale",
                "metrics": {"amount": 4_706_240_000.0},
                "observations": [
                    {
                        "tool_name": "realtime_quote",
                        "data": {
                            "quotes": {
                                "000977": {
                                    "price": 63.79,
                                    "change_pct": -5.16,
                                    "stale": False,
                                }
                            }
                        },
                    }
                ],
                "missing_evidence": [],
            },
        )

        self.assertIn("最新价 63.79 元，涨跌幅 -5.16%", text)
        self.assertIn("实时成交额 47.06 亿元", text)
        self.assertNotIn("当前先按已核验证据观察", text)

    def test_stock_analysis_keeps_verified_realtime_and_marks_missing_domains(self) -> None:
        from qq_bot.qq_message_renderer import render_stock_analysis

        text = render_stock_analysis(
            {
                "summary": "浪潮信息盘中上涨，短线量价有所改善。",
                "interpretations": [{"text": "当前更像盘中资金主动抬升，持续性仍需观察。"}],
                "watch_points": ["观察成交额能否继续放大"],
            },
            {
                "target": "000977",
                "resolved_target": {"name": "浪潮信息"},
                "latest_trade_date": "2026-07-01",
                "quote_time": "2026-07-02 10:39:20",
                "observations": [
                    {
                        "tool_name": "realtime_quote",
                        "data": {
                            "quotes": {
                                "000977": {
                                    "price": 65.2,
                                    "change_pct": 4.36,
                                    "amount_yi": 18.3,
                                    "source": "a-stock-data/tencent",
                                    "stale": False,
                                }
                            }
                        },
                    },
                    {
                        "tool_name": "stock_research_snapshot",
                        "data": {"profile": {"name": "浪潮信息"}, "factors": {"stock": {"final_score": 78}}},
                    },
                ],
                "missing_evidence": ["stock_financials", "stock_reports"],
            },
        )

        self.assertIn("浪潮信息", text)
        self.assertIn("65.2 元", text)
        self.assertIn("+4.36%", text)
        self.assertIn("行情时间 2026-07-02 10:39:20", text)
        self.assertIn("财报证据暂不可用", text)
        self.assertIn("研报证据暂不可用", text)
        self.assertNotIn("暂停输出该结论", text)
    def test_sections_are_answer_first_and_never_emit_markdown_or_backend_fields(self) -> None:
        text = render_sections(
            title="🔎 主题查询｜半导体近期表现",
            conclusion="价格与资金同步走强。",
            evidence_lines=["板块上涨 2.5%，主力净流入 12.3 亿元。"],
            judgment="扩散度尚可，更像资金集中试探。",
            watch_lines=["观察成交额和前排持续性。"],
        )

        self.assertLess(text.index("【结论】"), text.index("【盘面表现】"))
        self.assertNotIn("**", text)
        for forbidden in ("cache", "artifact", "cache-miss", "market_sync_status"):
            self.assertNotIn(forbidden, text)
        self.assertTrue(text.endswith(FIXED_RISK_LINE))

    def test_chunking_preserves_content_and_size_limit(self) -> None:
        original = "第一段。\n\n" + "第二段。" * 20 + "\n\n风险段。"

        chunks = split_qq_message(original, max_chars=40)

        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(item) <= 40 for item in chunks))
        self.assertEqual("".join(chunks).replace("\n", ""), original.replace("\n", ""))

    def test_global_disclaimer_matches_fixed_short_risk_line(self) -> None:
        from qq_bot.config import DISCLAIMER

        self.assertEqual(DISCLAIMER, FIXED_RISK_LINE)

    def test_sector_anomaly_includes_flow_breadth_and_no_catalyst_fallback(self) -> None:
        from qq_bot.qq_message_renderer import render_sector_anomaly

        text = render_sector_anomaly(
            {
                "sector": "半导体",
                "change_pct": 2.5,
                "member_count": 120,
                "advancing_count": 88,
                "main_flow_1d_yi": 12.3,
                "leaders": ["甲", "乙"],
                "catalysts": [],
                "judgment": "资金和扩散度同步改善，更接近短线集中进攻。",
                "watch_points": ["观察前排是否继续放量", "观察上涨家数是否继续扩散"],
            }
        )

        self.assertTrue(text.startswith("📌 盘中异动｜半导体资金开始活跃"))
        self.assertIn("主力净流入 12.3 亿元", text)
        self.assertIn("88/120", text)
        self.assertIn("当前暂无明确事件催化", text)

    def test_sector_anomaly_discloses_unverified_flow(self) -> None:
        from qq_bot.qq_message_renderer import FLOW_UNAVAILABLE_LINE, render_sector_anomaly

        text = render_sector_anomaly(
            {
                "sector": "医药",
                "change_pct": 1.2,
                "member_count": 50,
                "advancing_count": 30,
                "watch_points": ["观察持续性"],
            }
        )

        self.assertIn(FLOW_UNAVAILABLE_LINE, text)

    def test_sector_anomaly_does_not_fabricate_missing_breadth_as_zero(self) -> None:
        from qq_bot.qq_message_renderer import render_sector_anomaly

        text = render_sector_anomaly(
            {
                "sector": "半导体",
                "change_pct": None,
                "member_count": None,
                "advancing_count": None,
                "main_flow_1d_yi": 0,
            }
        )

        self.assertIn("板块涨幅未核验", text)
        self.assertIn("上涨家数未核验", text)
        self.assertIn("主力净流入 0 亿元", text)
        self.assertNotIn("上涨 0%", text)
        self.assertNotIn("约 0 只", text)

    def test_multi_sector_scan_groups_industries_and_themes(self) -> None:
        from qq_bot.qq_message_renderer import render_multi_sector_scan

        text = render_multi_sector_scan(
            {
                "industries": [
                    {"name": "电子", "change_pct": 2.1, "main_flow_1d_yi": 8.2}
                ],
                "themes": [
                    {"name": "存储芯片", "change_pct": 3.4, "main_flow_1d_yi": 5.1}
                ],
                "judgment": "资金集中在科技内部轮动。",
                "watch_points": ["看哪个方向继续扩散"],
            }
        )

        self.assertTrue(text.startswith("📡 盘中扫描｜多条资金线同时异动"))
        self.assertLess(text.index("行业方向"), text.index("主题方向"))
        self.assertIn("电子上涨 2.1%", text)
        self.assertIn("存储芯片上涨 3.4%", text)

    def test_midday_review_translates_regime_and_lists_afternoon_watch_points(self) -> None:
        from qq_bot.qq_message_renderer import render_midday_review

        text = render_midday_review(
            {
                "regime": "risk_on",
                "market_summary": "指数震荡上行，活跃度改善。",
                "hot_sectors": [
                    {"name": "半导体", "change_pct": 2.5, "main_flow_1d_yi": 12.3}
                ],
                "stocks": [{"name": "甲", "reason": "板块前排且量价同步"}],
                "afternoon_watch": ["半导体扩散度", "指数成交额"],
                "judgment": "风险偏好回升，但仍需确认量能。",
            }
        )

        self.assertTrue(text.startswith("📋 午间复盘｜风险偏好回升"))
        self.assertNotIn("risk_on", text)
        self.assertIn("【市场状态】", text)
        self.assertIn("【热门方向】", text)
        self.assertIn("半导体主力净流入 12.3 亿元", text)
        self.assertIn("【值得跟踪】", text)
        self.assertIn("【下午看点】", text)

    def test_theme_query_contains_all_four_flow_windows(self) -> None:
        from qq_bot.qq_message_renderer import render_theme_query

        text = render_theme_query(
            {
                "theme": "锂电",
                "as_of": "2026-07-01",
                "trust_text": "收盘数据已校验",
                "change_pct": 1.8,
                "breadth_ratio": 0.62,
                "persistence_days": 3,
                "main_flow_1d_yi": 2.0,
                "main_flow_3d_yi": 5.0,
                "main_flow_5d_yi": 7.0,
                "main_flow_10d_yi": -3.0,
                "judgment": "资金短期回流，中期仍处修复阶段。",
                "watch_points": ["观察5日资金能否继续转正"],
            }
        )

        self.assertTrue(text.startswith("🔎 主题查询｜锂电近期表现"))
        for label in ("近1日", "近3日", "近5日", "近10日"):
            self.assertIn(label, text)
        self.assertIn("近10日主力净流出 3 亿元", text)
        self.assertIn("2026-07-01", text)
        self.assertNotIn("**", text)

    def test_theme_query_preserves_real_zero_and_marks_missing_metrics(self) -> None:
        from qq_bot.qq_message_renderer import render_theme_query

        text = render_theme_query(
            {
                "theme": "锂电",
                "change_pct": 0,
                "breadth_ratio": None,
                "persistence_days": None,
                "main_flow_1d_yi": 0,
            }
        )

        self.assertIn("锂电涨幅 0%", text)
        self.assertIn("上涨扩散度未核验", text)
        self.assertIn("连续活跃天数未核验", text)
        self.assertIn("近1日主力净流入 0 亿元", text)
        self.assertNotIn("上涨扩散度 0%", text)

    def test_close_review_contains_required_market_evidence_without_stock_picks(self) -> None:
        from qq_bot.qq_message_renderer import render_close_review

        text = render_close_review(
            {
                "as_of": "2026-07-01",
                "market_summary": "指数震荡，结构性机会集中在科技。",
                "strong_stocks": [
                    {"name": "甲", "theme": "半导体", "reason": "量价同步"}
                ],
                "northbound_text": "净流入 18.2 亿元",
                "sector_flows": [{"name": "半导体", "main_flow_1d_yi": 12.3}],
                "dragon_tiger": [
                    {"name": "甲", "net_buy_yi": 1.2, "reason": "日涨幅偏离"}
                ],
                "sentiment": {
                    "limit_up_count": 48,
                    "failed_limit_count": 15,
                    "limit_down_count": 6,
                    "previous_limit_up_count": 20,
                    "board_ladder": {"3": ["甲(000001)"]},
                    "reason_themes": [{"theme": "半导体", "count": 8}],
                },
                "judgment": "情绪修复但炸板率仍高。",
                "watch_points": ["观察连板高度", "观察主线资金持续性"],
            }
        )

        for label in (
            "强势股与题材",
            "北向资金",
            "板块资金",
            "龙虎榜",
            "涨停池",
            "炸板",
            "跌停",
            "昨日涨停",
            "连板梯队",
            "涨停原因题材",
        ):
            self.assertIn(label, text)
        self.assertNotIn("每日选股", text)
        self.assertTrue(text.endswith(FIXED_RISK_LINE))


if __name__ == "__main__":
    unittest.main()
