from __future__ import annotations

from datetime import datetime, timedelta
import unittest

from qq_bot.config import DISCLAIMER, WATCH_INTERVAL_SECONDS


class QQBotMarketWatcherTest(unittest.TestCase):
    def test_debounce_cache_blocks_repeat_until_cooldown(self) -> None:
        from qq_bot.market_watcher import DebounceCache

        now = datetime(2026, 6, 23, 10, 0)
        cache = DebounceCache(cooldown_seconds=60)

        self.assertTrue(cache.should_push("rocket:300390", now=now))
        self.assertFalse(cache.should_push("rocket:300390", now=now + timedelta(seconds=30)))
        self.assertTrue(cache.should_push("rocket:300390", now=now + timedelta(seconds=61)))

    def test_market_watcher_detects_rockets_and_debounces(self) -> None:
        from qq_bot.market_watcher import MarketWatcher

        watcher = MarketWatcher(debug=True)
        first = watcher.check_rockets([123456], require_trading_time=False)
        second = watcher.check_rockets([123456], require_trading_time=False)

        self.assertIsInstance(first, list)
        self.assertGreaterEqual(len(first), 0)
        self.assertLessEqual(len(first), 5)
        self.assertLessEqual(len(second), 5)
        first_codes = {item.get("code") for item in first}
        second_codes = {item.get("code") for item in second}
        self.assertTrue(first_codes.isdisjoint(second_codes))

    def test_market_watcher_start_stop_registers_interval_job(self) -> None:
        from qq_bot.market_watcher import MarketWatcher

        watcher = MarketWatcher(debug=True)
        watcher.start(groups=[123456])
        try:
            self.assertTrue(watcher.scheduler.running)
            jobs = watcher.scheduler.get_jobs()
            self.assertEqual(len(jobs), 1)
            self.assertEqual(int(jobs[0].trigger.interval.total_seconds()), WATCH_INTERVAL_SECONDS)
        finally:
            watcher.stop()
        self.assertFalse(watcher.scheduler.running)


class QQBotPushSchedulerTest(unittest.TestCase):
    def test_push_scheduler_registers_daily_jobs_and_debug_pushes(self) -> None:
        from qq_bot.push_scheduler import PushScheduler

        scheduler = PushScheduler(target_groups=[123456], debug=True)
        scheduler.start()
        try:
            job_ids = sorted(job.id for job in scheduler.scheduler.get_jobs())
            self.assertEqual(
                job_ids,
                ["close_review_push", "daily_report_push", "midday_push", "premarket_push"],
            )
            close_job = scheduler.scheduler.get_job("close_review_push")
            self.assertIn("hour='17'", str(close_job.trigger))
            self.assertIn("minute='30'", str(close_job.trigger))
            message = scheduler._push_midday()
            self.assertIn("复盘", message)
            self.assertIn(DISCLAIMER, message)
        finally:
            scheduler.stop()
        self.assertFalse(scheduler.scheduler.running)


class QQBotMainEntryTest(unittest.TestCase):
    def test_bot_runtime_starts_and_stops_services_in_debug_mode(self) -> None:
        from qq_bot.bot import BotRuntime, main

        runtime = BotRuntime(target_groups=[123456], debug=True)
        runtime.start_services()
        try:
            self.assertTrue(runtime.watcher.scheduler.running)
            self.assertTrue(runtime.push_scheduler.scheduler.running)
        finally:
            runtime.stop_services()

        returned = main(target_groups=[123456], debug=True, run_forever=False)
        try:
            self.assertIsInstance(returned, BotRuntime)
        finally:
            returned.stop_services()


if __name__ == "__main__":
    unittest.main()
