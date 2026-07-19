from __future__ import annotations

from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import Mock, patch


class QQBotDailyPushTest(unittest.TestCase):
    def _trust(self, status: str) -> dict:
        expected = "2026-06-29"
        return {
            "status": status,
            "report_date": expected,
            "latest_trade_date": expected if status != "stale" else "2026-01-23",
            "reason": "测试数据状态",
            "sources": ["data_freshness"],
            "official_push_allowed": status == "fresh",
            "daily_cache": {
                "status": status,
                "expected_trade_date": expected,
                "effective_trade_date": expected if status != "stale" else "2026-01-23",
            },
            "report": {"status": status},
        }

    @staticmethod
    def _snapshot(data_date: str = "2026-06-29") -> dict:
        return {
            "data_date": data_date,
            "market_regime": "risk_off",
            "sectors": [{"name": "半导体设备"}, {"name": "化学制药"}],
            "picks": [
                {"name": "瑞松科技", "code": "688090", "score": 91.2},
                {"name": "江苏北人", "code": "688218", "score": 88.6},
            ],
            "signal_count": 12,
            "a_level_count": 2,
        }

    def test_midday_push_uses_shared_readable_renderer(self) -> None:
        from qq_bot.push_scheduler import PushScheduler

        scheduler = PushScheduler(target_groups=[123456], debug=True)

        with (
            patch("qq_bot.push_scheduler.query_data_trust_status", return_value=self._trust("fresh")),
            patch(
                "qq_bot.push_scheduler.query_market_index",
                return_value={"regime": "risk_on", "reason": "量能改善", "latest_trade_date": "2026-06-29"},
            ),
            patch(
                "qq_bot.push_scheduler.query_sector_ranking",
                return_value=[{"name": "半导体", "change_pct": 2.5, "main_flow_1d_yi": 12.3}],
            ),
            patch(
                "qq_bot.push_scheduler.query_rocket_candidates",
                return_value=[{"name": "甲", "entry_reason": "板块前排且量价同步"}],
            ),
        ):
            message = scheduler._push_midday()

        self.assertTrue(message.startswith("📋 午间复盘｜风险偏好回升"))
        self.assertIn("【热门方向】", message)
        self.assertIn("半导体主力净流入 12.3 亿元", message)
        self.assertIn("【下午看点】", message)
        self.assertNotIn("risk_on", message)
        self.assertNotIn("数据状态：fresh", message)

    def test_close_review_aggregates_research_tools_into_shared_renderer(self) -> None:
        from qq_bot.push_scheduler import PushScheduler
        from qq_bot.tools import ToolResult

        class FakeRegistry:
            def run(self, name: str, target: str = "") -> ToolResult:
                payloads = {
                    "strong_stocks": {"records": [{"name": "甲", "theme": "半导体", "reason": "量价同步"}]},
                    "northbound_flow": {"records": [{"net_yuan": 1_820_000_000}]},
                    "sector_flow": {"records": [{"sector": "半导体", "main_net_yuan": 1_230_000_000}]},
                    "dragon_tiger": {"records": [{"name": "甲", "net_buy_yuan": 120_000_000, "reason": "日涨幅偏离"}]},
                    "market_sentiment": {
                        "limit_up_count": 48,
                        "failed_limit_count": 15,
                        "limit_down_count": 6,
                        "previous_limit_up_count": 20,
                        "board_ladder": {"3": ["甲(000001)"]},
                        "reason_themes": [{"theme": "半导体", "count": 8}],
                    },
                }
                return ToolResult(name, target, "ok", payloads[name], ["test"], "2026-06-29")

        sender = Mock(return_value=True)
        with tempfile.TemporaryDirectory() as tmp:
            status_path = Path(tmp) / "daily-loop.json"
            status_path.write_text(
                json.dumps({"result": "success", "target_date": "2026-06-29"}),
                encoding="utf-8",
            )
            scheduler = PushScheduler(
                target_groups=[1017570665],
                debug=True,
                message_sender=sender,
                research_status_path=status_path,
                research_registry=FakeRegistry(),
            )
            with patch("qq_bot.push_scheduler.query_data_trust_status", return_value=self._trust("fresh")), patch(
                "qq_bot.push_scheduler.query_close_review_snapshot", return_value=self._snapshot()
            ):
                message = scheduler._push_close_review()

        for label in ("强势股与题材", "北向资金", "板块资金", "龙虎榜", "涨停池", "连板梯队"):
            self.assertIn(label, message)
        self.assertNotIn("每日选股", message)
        sender.assert_called_once()

    def test_stale_scheduled_push_sends_warning_without_picks(self) -> None:
        from qq_bot.push_scheduler import PushScheduler

        scheduler = PushScheduler(target_groups=[123456], debug=True)

        with patch("qq_bot.push_scheduler.query_data_trust_status", return_value=self._trust("stale")):
            message = scheduler._push_premarket()

        self.assertIn("数据过期警告：本报告基于旧行情数据，不适合用于今日复盘", message)
        self.assertNotIn("值得留意", message)

    def test_close_review_silently_skips_degraded_data(self) -> None:
        from qq_bot.push_scheduler import PushScheduler

        sender = Mock(return_value=True)
        scheduler = PushScheduler(target_groups=[123456], debug=True, message_sender=sender)

        with patch("qq_bot.push_scheduler.query_data_trust_status", return_value=self._trust("degraded")):
            message = scheduler._push_close_review()

        self.assertEqual(message, "")
        sender.assert_not_called()

    def test_close_review_silently_skips_date_mismatch(self) -> None:
        from qq_bot.push_scheduler import PushScheduler

        sender = Mock(return_value=True)
        with tempfile.TemporaryDirectory() as tmp:
            status_path = Path(tmp) / "daily-loop.json"
            status_path.write_text(json.dumps({"result": "success", "target_date": "2026-06-29"}), encoding="utf-8")
            scheduler = PushScheduler(
                target_groups=[1017570665],
                debug=True,
                message_sender=sender,
                research_status_path=status_path,
            )
            with patch("qq_bot.push_scheduler.query_data_trust_status", return_value=self._trust("fresh")), patch(
                "qq_bot.push_scheduler.query_close_review_snapshot", return_value=self._snapshot("2026-06-26")
            ):
                message = scheduler._push_close_review()

        self.assertEqual(message, "")
        sender.assert_not_called()

    def test_close_review_silently_skips_incomplete_research_loop(self) -> None:
        from qq_bot.push_scheduler import PushScheduler

        sender = Mock(return_value=True)
        with tempfile.TemporaryDirectory() as tmp:
            status_path = Path(tmp) / "daily-loop.json"
            status_path.write_text(json.dumps({"result": "running", "target_date": "2026-06-29"}), encoding="utf-8")
            scheduler = PushScheduler(
                target_groups=[123456],
                debug=True,
                message_sender=sender,
                research_status_path=status_path,
            )
            with patch("qq_bot.push_scheduler.query_data_trust_status", return_value=self._trust("fresh")), patch(
                "qq_bot.push_scheduler.query_close_review_snapshot", return_value=self._snapshot()
            ):
                message = scheduler._push_close_review()

        self.assertEqual(message, "")
        sender.assert_not_called()

    def test_close_review_sends_one_concise_message_when_all_dates_align(self) -> None:
        from qq_bot.push_scheduler import PushScheduler

        sender = Mock(return_value=True)
        with tempfile.TemporaryDirectory() as tmp:
            status_path = Path(tmp) / "daily-loop.json"
            status_path.write_text(json.dumps({"result": "success", "target_date": "2026-06-29"}), encoding="utf-8")
            scheduler = PushScheduler(
                target_groups=[1017570665],
                debug=True,
                message_sender=sender,
                research_status_path=status_path,
            )
            with patch("qq_bot.push_scheduler.query_data_trust_status", return_value=self._trust("fresh")), patch(
                "qq_bot.push_scheduler.query_close_review_snapshot", return_value=self._snapshot()
            ):
                message = scheduler._push_close_review()

        self.assertIn("收盘总结｜2026-06-29", message)
        self.assertIn("防守", message)
        self.assertNotIn("risk_off", message)
        self.assertNotIn("数据状态：", message)
        sender.assert_called_once()
        self.assertEqual(sender.call_args.kwargs["feature_name"], "daily_close")

    def test_close_snapshot_uses_only_latest_professional_signal_date(self) -> None:
        from qq_bot import data_service

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "professional_signals.csv"
            path.write_text(
                "stock_code,stock_name,data_date,sector,market_regime,sector_strength_score,professional_score,professional_level\n"
                "688090,瑞松科技,2026-06-29,机器人,risk_off,88,91.2,A 级重点观察\n"
                "688218,江苏北人,2026-06-29,机器人,risk_off,88,88.6,B 级普通观察\n"
                "688183,生益电子,2026-06-29,半导体,risk_off,92,86.1,B 级普通观察\n"
                "000001,旧样本,2026-06-26,银行,risk_on,99,99,A 级重点观察\n",
                encoding="utf-8",
            )
            with patch.object(data_service, "PROFESSIONAL_SIGNALS_CSV", path):
                snapshot = data_service.query_close_review_snapshot()

        self.assertEqual(snapshot["data_date"], "2026-06-29")
        self.assertEqual(snapshot["market_regime"], "risk_off")
        self.assertEqual([item["name"] for item in snapshot["sectors"]], ["半导体", "机器人"])
        self.assertEqual(snapshot["picks"][0]["name"], "瑞松科技")
        self.assertNotIn("旧样本", [item["name"] for item in snapshot["picks"]])

    def test_missing_daily_report_returns_clear_message(self) -> None:
        from qq_bot.push_scheduler import PushScheduler

        scheduler = PushScheduler(target_groups=[123456], debug=True)

        with patch("qq_bot.push_scheduler.OUTPUTS_DIR", Path(self._testMethodName)):
            message = scheduler._push_daily_report()

        self.assertIn("完整日报尚未生成", message)

    def test_scheduled_push_is_skipped_when_exchange_is_closed(self) -> None:
        from qq_bot.push_scheduler import PushScheduler

        class ClosedCalendar:
            def is_session(self, value) -> bool:
                return False

        scheduler = PushScheduler(target_groups=[123456], debug=True, trading_calendar=ClosedCalendar())

        with patch.object(scheduler, "_push_midday") as push_midday:
            result = scheduler._run_scheduled_push(scheduler._push_midday)

        self.assertEqual(result, "")
        push_midday.assert_not_called()


if __name__ == "__main__":
    unittest.main()
