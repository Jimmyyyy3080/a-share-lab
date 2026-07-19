from __future__ import annotations

from datetime import datetime, timedelta
import unittest
from unittest.mock import patch

from qq_bot.config import DISCLAIMER


FRESH_TRUST = {
    "status": "fresh",
    "latest_trade_date": "2026-06-25",
    "reason": "本地缓存已通过新鲜度检查",
    "sources": ["data_freshness", "professional_signals"],
    "official_push_allowed": True,
}


STALE_TRUST = {
    "status": "stale",
    "latest_trade_date": "2026-06-20",
    "reason": "行情数据已过期",
    "sources": ["data_freshness"],
    "official_push_allowed": False,
}


class QQBotIntradayAlertsTest(unittest.TestCase):
    def test_rocket_message_uses_event_quote_time_and_nonzero_amount(self) -> None:
        from qq_bot.response_templates import format_intraday_alert

        message = format_intraday_alert(
            {
                "event_type": "rocket_launch",
                "target": "浪潮信息(000977)",
                "latest_trade_time": "2026-07-02 10:39:20",
                "source": "a-stock-data/tencent",
                "evidence": {
                    "window": "3m",
                    "price_move_pct": 2.18,
                    "amount_delta_yuan": 83_000_000,
                    "amount_burst_ratio": 2.9,
                    "price": 65.2,
                    "daily_change_pct": 4.36,
                    "breakout_5m": True,
                    "stale": False,
                },
            },
            {"latest_trade_date": "2026-07-01"},
        )

        self.assertIn("3 分钟涨幅：+2.18%", message)
        self.assertIn("1 分钟新增成交额：0.83 亿元", message)
        self.assertIn("盘中行情截至 10:39:20", message)
        self.assertIn("来源 a-stock-data/tencent", message)
        self.assertNotIn("0.00 亿", message)
        self.assertNotIn("盘中实时行情尚未核验", message)
        self.assertNotIn("**", message)

    def test_rocket_message_does_not_render_missing_amount_as_zero(self) -> None:
        from qq_bot.response_templates import format_intraday_alert

        message = format_intraday_alert(
            {
                "event_type": "rocket_launch",
                "target": "浪潮信息(000977)",
                "latest_trade_time": "2026-07-02 10:39:20",
                "source": "a-stock-data/tencent",
                "evidence": {
                    "window": "1m",
                    "price_move_pct": 1.3,
                    "amount_delta_yuan": None,
                    "stale": False,
                },
            },
            {"latest_trade_date": "2026-07-01"},
        )

        self.assertIn("成交额暂未取得", message)
        self.assertNotIn("0.00 亿", message)
    def test_build_intraday_alert_event_has_required_contract(self) -> None:
        from qq_bot.market_watcher import build_intraday_alert_event

        now = datetime(2026, 6, 25, 10, 31, 5)
        event = build_intraday_alert_event(
            event_type="sector_lift",
            target="锂电",
            severity="medium",
            reason="板块本地摘要涨幅达到 +3.20%",
            source="eastmoney_board_cache",
            cooldown_key="sector_lift:锂电",
            latest_trade_time="2026-06-25 10:30:00",
            now=now,
        )

        self.assertEqual(event["event_type"], "sector_lift")
        self.assertEqual(event["target"], "锂电")
        self.assertEqual(event["severity"], "medium")
        self.assertEqual(event["event_time"], "2026-06-25 10:31:05")
        self.assertEqual(event["latest_trade_time"], "2026-06-25 10:30:00")
        self.assertEqual(event["reason"], "板块本地摘要涨幅达到 +3.20%")
        self.assertEqual(event["source"], "eastmoney_board_cache")
        self.assertEqual(event["cooldown_key"], "sector_lift:锂电")

    def test_format_intraday_sector_alert_is_plain_professional_and_compact(self) -> None:
        from qq_bot.response_templates import format_intraday_alert

        event = {
            "event_id": "3b0a65761338a0f5",
            "event_type": "sector_lift",
            "target": "化学制药",
            "severity": "medium",
            "event_time": "2026-06-29 10:17:16",
            "latest_trade_time": "",
            "source": "a-stock-data/eastmoney-sector",
            "reason": "化学制药 板块拉升：涨幅 +3.69%，扩散家数 160",
            "evidence": {"change_pct": 3.69, "breadth": 160, "lead_stocks": ["恒瑞医药", "药明康德", "复星医药"], "catalyst_news": {}},
        }
        trust = {
            "status": "fresh",
            "latest_trade_date": "2026-06-26",
            "sources": ["data_freshness", "professional_signals"],
            "realtime": {"status": "open_not_checked", "latest_quote_time": ""},
            "report": {"status": "fresh", "reason": "ready"},
        }

        message = format_intraday_alert(event, trust)
        lines = message.splitlines()

        self.assertEqual(lines[0], "📌 盘中异动｜化学制药资金开始活跃")
        self.assertIn("【结论】", message)
        self.assertIn("板块上涨 3.69%", message)
        self.assertIn("160 只", message)
        self.assertIn("恒瑞医药、药明康德、复星医药", message)
        self.assertIn("资金数据暂未通过校验", message)
        self.assertIn("当前暂无明确事件催化", message)
        self.assertEqual(message.count(DISCLAIMER), 1)
        for internal_text in (
            "sector_lift",
            "事件来源",
            "重要程度",
            "报告就绪",
            "主要来源",
            "海外催化：无",
            "政策催化：无",
            "行业消息：无",
            "公司公告：无",
        ):
            self.assertNotIn(internal_text, message)

    def test_format_intraday_digest_summarizes_targets_without_internal_fields(self) -> None:
        from qq_bot.response_templates import format_intraday_alert

        targets = ["其他生物制品", "生物制品", "医疗服务", "半导体设备"]
        event = {
            "event_id": "13def01acbaea4ce",
            "event_type": "alert_digest",
            "target": "盘中预警摘要",
            "severity": "medium",
            "event_time": "2026-06-29 10:07:16",
            "source": "alert_aggregator",
            "reason": f"本轮触发 4 条事件：{'、'.join(targets)}",
            "events": [{"target": target} for target in targets],
        }
        trust = {
            "status": "fresh",
            "latest_trade_date": "2026-06-26",
            "realtime": {"status": "open_not_checked", "latest_quote_time": ""},
        }

        message = format_intraday_alert(event, trust)

        self.assertTrue(message.startswith("📡 盘中扫描｜多条资金线同时异动"))
        self.assertIn("【行业方向】", message)
        for target in targets:
            self.assertIn(target, message)
        self.assertNotIn("alert_digest", message)
        self.assertNotIn("alert_aggregator", message)
        self.assertNotIn("**", message)

    def test_intraday_alert_fallbacks_stay_compact_and_action_neutral(self) -> None:
        from qq_bot.response_templates import format_intraday_alert

        trust = {"status": "fresh", "latest_trade_date": "2026-06-26"}
        cases = [
            (
                {
                    "event_id": "abc123456789",
                    "event_type": "watch_pool_stock_move",
                    "target": "天华新能(300390)",
                    "event_time": "2026-06-29 10:20:00",
                    "reason": "观察池标的盘中异动：涨跌幅 +6.20%，成交额约 2.40 亿",
                },
                "📈【个股异动｜天华新能(300390)】",
                "怎么看：异动幅度较大，需要结合成交持续性和实时行情复核。",
            ),
            (
                {
                    "event_id": "def123456789",
                    "event_type": "source_fault",
                    "target": "盘中预警数据源",
                    "event_time": "2026-06-29 10:21:00",
                    "source": "professional_signals",
                    "reason": "数据源异常：local cache timeout",
                },
                "📡【数据源异常｜professional_signals】",
                "影响：相关盘中预警暂时无法正常更新。",
            ),
            (
                {
                    "event_id": "pause12345678",
                    "event_type": "data_status",
                    "target": "数据可信系统",
                    "event_time": "2026-06-29 10:21:30",
                    "reason": "数据状态为 stale，暂停盘中预警：行情数据已过期",
                },
                "⏸️【预警暂停｜数据未通过检查】",
                "影响：盘中预警暂停，避免使用过期或不完整数据。",
            ),
            (
                {
                    "event_id": "ghi123456789",
                    "event_type": "unmapped_event",
                    "target": "未知方向",
                    "event_time": "2026-06-29 10:22:00",
                    "reason": "出现新的盘中变化",
                },
                "📡【盘中观察｜未知方向】",
                "怎么看：这是模型捕捉到的盘中变化，需要结合实时行情确认。",
            ),
        ]

        for event, title, expected in cases:
            with self.subTest(event_type=event["event_type"]):
                message = format_intraday_alert(event, trust)
                self.assertEqual(message.splitlines()[0], title)
                self.assertIn(expected, message)
                self.assertLessEqual(len(message.splitlines()), 6)
                self.assertNotIn("事件类型", message)
                self.assertNotIn("重要程度", message)
                self.assertEqual(message.count(DISCLAIMER), 1)

    @patch("qq_bot.market_watcher.query_rocket_candidates")
    @patch("qq_bot.market_watcher.query_data_trust_status", return_value=FRESH_TRUST)
    def test_check_intraday_alerts_pushes_events_and_debounces(
        self,
        _trust_mock,
        candidates_mock,
    ) -> None:
        from qq_bot.market_watcher import MarketWatcher

        candidates_mock.return_value = [
            {
                "code": "300390",
                "name": "天华新能",
                "pct_20d": 8.8,
                "price": 18.88,
                "amount_yi": 2.6,
                "source": "professional_signals",
                "latest_trade_time": "2026-06-25 10:30:00",
            }
        ]
        watcher = MarketWatcher(debug=True, cooldown_seconds=60, max_alerts_per_check=3)
        pushed: list[tuple[list[int], str]] = []
        watcher.push_to_groups = lambda groups, message: pushed.append((list(groups), message))
        now = datetime(2026, 6, 25, 10, 31, 5)

        first = watcher.check_intraday_alerts([123456], require_trading_time=False, now=now)
        second = watcher.check_intraday_alerts([123456], require_trading_time=False, now=now + timedelta(seconds=30))
        third = watcher.check_intraday_alerts([123456], require_trading_time=False, now=now + timedelta(seconds=61))

        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["event_type"], "watch_pool_stock")
        self.assertEqual(first[0]["cooldown_key"], "watch_pool_stock:300390")
        self.assertEqual(second, [])
        self.assertEqual(len(third), 1)
        self.assertEqual(len(pushed), 2)
        self.assertEqual(pushed[0][0], [123456])
        self.assertIn("个股异动", pushed[0][1])

    @patch("qq_bot.market_watcher.query_rocket_candidates")
    @patch("qq_bot.market_watcher.query_data_trust_status", return_value=STALE_TRUST)
    def test_stale_data_only_allows_data_status_alert(
        self,
        _trust_mock,
        candidates_mock,
    ) -> None:
        from qq_bot.market_watcher import MarketWatcher

        watcher = MarketWatcher(debug=True, cooldown_seconds=60)
        pushed: list[tuple[list[int], str]] = []
        watcher.push_to_groups = lambda groups, message: pushed.append((list(groups), message))

        events = watcher.check_intraday_alerts([123456], require_trading_time=False, now=datetime(2026, 6, 25, 10, 31))

        candidates_mock.assert_not_called()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "data_status")
        self.assertNotEqual(events[0]["event_type"], "watch_pool_stock")
        self.assertIn("数据状态为 stale", pushed[0][1])
        self.assertIn("暂停盘中预警", pushed[0][1])

    @patch("qq_bot.market_watcher.query_data_trust_status", return_value=FRESH_TRUST)
    def test_source_failure_becomes_fault_alert_not_market_signal(self, _trust_mock) -> None:
        from qq_bot.market_watcher import MarketWatcher

        def broken_provider() -> list[dict[str, object]]:
            raise RuntimeError("local cache timeout")

        watcher = MarketWatcher(debug=True, cooldown_seconds=60)
        pushed: list[tuple[list[int], str]] = []
        watcher.push_to_groups = lambda groups, message: pushed.append((list(groups), message))

        events = watcher.check_intraday_alerts(
            [123456],
            require_trading_time=False,
            now=datetime(2026, 6, 25, 10, 31),
            candidate_provider=broken_provider,
            source_name="professional_signals",
        )

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "source_fault")
        self.assertIn("professional_signals", events[0]["source"])
        self.assertNotIn("watch_pool_stock", {event["event_type"] for event in events})
        self.assertIn("数据源异常", pushed[0][1])
        self.assertIn("local cache timeout", pushed[0][1])

    def test_debug_push_does_not_call_http_api(self) -> None:
        from qq_bot.market_watcher import MarketWatcher

        watcher = MarketWatcher(debug=True)
        with patch("qq_bot.message_handler.httpx.post", side_effect=AssertionError("should not send HTTP")):
            watcher.push_to_groups([123456], "测试盘中预警")


if __name__ == "__main__":
    unittest.main()
