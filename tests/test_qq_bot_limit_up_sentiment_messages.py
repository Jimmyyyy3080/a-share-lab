from __future__ import annotations

from unittest import TestCase

from qq_bot.qq_message_renderer import render_close_review
from qq_bot.research_data.base import DomainEvidence
from qq_bot.response_templates import format_intraday_alert
from qq_bot.tools import create_default_registry


class LimitUpSentimentMessageTest(TestCase):
    def test_registry_exposes_normalized_limit_up_sentiment_tool(self) -> None:
        class Gateway:
            def query(self, domain: str, target: str) -> DomainEvidence:
                return DomainEvidence(
                    domain,
                    target or "2026-07-10",
                    "ok",
                    records=[{"pool_type": "limit_up", "code": "000001", "name": "平安银行"}],
                    source="a-stock-data/eastmoney+hexin",
                    as_of="2026-07-10",
                    metadata={"metrics": {"limit_up_count": 1, "confidence": "high"}},
                )

        class Market:
            def quotes(self, _codes):
                return {"quotes": {}}

            def order_book(self, _code):
                return {"status": "empty"}

        registry = create_default_registry(research_gateway=Gateway(), market_service=Market())
        result = registry.run("limit_up_sentiment", "2026-07-10")

        self.assertIn("limit_up_sentiment", registry.names())
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.data["limit_up_count"], 1)
        self.assertEqual(result.data["records"][0]["code"], "000001")

    def test_close_review_explains_board_sentiment_with_leaders_and_reasons(self) -> None:
        message = render_close_review(
            {
                "report_date": "2026-07-10",
                "market_state_cn": "情绪回暖，但分歧仍大",
                "market_summary": "指数震荡，短线情绪修复。",
                "strong_stocks": [],
                "sector_flow": [],
                "dragon_tiger": [],
                "sentiment": {
                    "limit_up_count": 42,
                    "open_board_count": 18,
                    "open_board_rate_pct": 30.0,
                    "limit_down_count": 3,
                    "previous_limit_up_count": 20,
                    "previous_promotion_rate_pct": 35.0,
                    "board_quality": "中等",
                    "leading_themes": [{"theme": "机器人", "count": 8}],
                    "leading_stocks": [
                        {
                            "name": "示例股份",
                            "code": "000001",
                            "board_count": 3,
                            "change_pct": 10.02,
                            "reason": "机器人+业绩预增",
                        }
                    ],
                    "confidence": "high",
                },
                "judgment": "资金集中在机器人方向，但炸板率仍高，属于有主线、也有分歧。",
                "watch_points": ["观察三板核心能否继续带队", "观察炸板率是否回落"],
            }
        )

        self.assertIn("涨停 42 只，炸板 18 只", message)
        self.assertIn("炸板率 30.0%", message)
        self.assertIn("昨日涨停晋级率 35.0%", message)
        self.assertIn("机器人：8 只涨停", message)
        self.assertIn("示例股份(000001)：3板", message)
        self.assertIn("机器人+业绩预增", message)
        self.assertNotIn("quality_flags", message)

    def test_intraday_digest_uses_sentiment_to_name_the_active_theme_and_leader(self) -> None:
        message = format_intraday_alert(
            {
                "event_type": "alert_digest",
                "target": "盘中预警摘要",
                "events": [
                    {
                        "target": "电子",
                        "evidence": {"sector_kind": "industry", "change_pct": 2.8, "main_flow_1d_yi": 12.6},
                    },
                    {
                        "target": "机器人",
                        "evidence": {"sector_kind": "theme", "change_pct": 4.2, "main_flow_1d_yi": 18.3},
                    },
                ],
                "sentiment": {
                    "limit_up_count": 42,
                    "open_board_count": 18,
                    "open_board_rate_pct": 30.0,
                    "leading_themes": [{"theme": "机器人", "count": 8}],
                    "leading_stocks": [
                        {"name": "示例股份", "code": "000001", "board_count": 3, "reason": "机器人+业绩预增"}
                    ],
                    "board_quality": "中等",
                },
            }
        )

        self.assertIn("机器人方向有 8 只涨停", message)
        self.assertIn("示例股份(000001)", message)
        self.assertIn("炸板率 30.0%", message)
        self.assertIn("封板质量中等", message)

    def test_market_watcher_attaches_cached_sentiment_only_to_sector_events(self) -> None:
        from qq_bot.market_watcher import MarketWatcher
        from qq_bot.tools import ToolResult

        class Registry:
            def run(self, tool_name: str, target: str) -> ToolResult:
                self.called = (tool_name, target)
                return ToolResult(
                    tool_name,
                    target,
                    "ok",
                    {"limit_up_count": 42, "leading_themes": [{"theme": "机器人", "count": 8}]},
                )

        registry = Registry()
        watcher = MarketWatcher(debug=True, research_registry=registry)
        sector_event = {"event_type": "alert_digest", "target": "盘中预警摘要"}
        rocket_event = {"event_type": "rocket_launch", "target": "示例股份"}

        watcher._attach_sentiment(sector_event, "2026-07-10")
        watcher._attach_sentiment(rocket_event, "2026-07-10")

        self.assertEqual(sector_event["sentiment"]["limit_up_count"], 42)
        self.assertNotIn("sentiment", rocket_event)
        self.assertEqual(registry.called, ("limit_up_sentiment", "2026-07-10"))
