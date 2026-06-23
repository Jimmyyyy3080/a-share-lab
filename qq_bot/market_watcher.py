"""Market polling engine for the Phase 1 QQ bot."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from qq_bot.config import WATCH_INTERVAL_SECONDS
from qq_bot.data_service import query_rocket_candidates
from qq_bot.message_handler import send_message
from qq_bot.response_templates import format_rocket_alert


class DebounceCache:
    """Prevent repeated pushes for the same event during a cooldown window."""

    def __init__(self, cooldown_seconds: int = 1800):
        self._cache: dict[str, datetime] = {}
        self.cooldown = timedelta(seconds=cooldown_seconds)

    def should_push(self, key: str, *, now: datetime | None = None) -> bool:
        current = now or datetime.now()
        last_push = self._cache.get(key)
        if last_push and current - last_push < self.cooldown:
            return False
        self._cache[key] = current
        return True


def is_trading_time(now: datetime | None = None) -> bool:
    """Return whether the local time is within the Phase 1 trading window."""
    current = now or datetime.now()
    if current.weekday() >= 5:
        return False
    current_time = current.time()
    return time(9, 15) <= current_time <= time(15, 0)


class MarketWatcher:
    """APScheduler-backed market watcher."""

    def __init__(self, *, debug: bool = True, cooldown_seconds: int = 1800, max_alerts_per_check: int = 5):
        self.debug = debug
        self.scheduler = BackgroundScheduler()
        self.debounce = DebounceCache(cooldown_seconds=cooldown_seconds)
        self.max_alerts_per_check = max(1, int(max_alerts_per_check))
        self.groups: list[int] = []

    def check_rockets(self, target_groups: list[int] | None = None, *, require_trading_time: bool = True) -> list[dict]:
        """Scan local candidates and push newly seen rocket-like items."""
        groups = target_groups if target_groups is not None else self.groups
        if require_trading_time and not is_trading_time():
            return []
        pushed: list[dict] = []
        for item in query_rocket_candidates():
            if len(pushed) >= self.max_alerts_per_check:
                break
            code = str(item.get("code") or "")
            if not code or not self.debounce.should_push(f"rocket:{code}"):
                continue
            message = format_rocket_alert(item)
            self.push_to_groups(groups, message)
            pushed.append(item)
        return pushed

    def push_to_groups(self, groups: list[int], message: str) -> None:
        """Push a message to every configured group."""
        for group_id in groups:
            send_message("group", int(group_id), message, debug=self.debug)

    def start(self, groups: list[int]) -> None:
        """Start the interval watcher."""
        self.groups = [int(group_id) for group_id in groups]
        if not self.scheduler.get_job("rocket_watch"):
            self.scheduler.add_job(
                self.check_rockets,
                IntervalTrigger(seconds=WATCH_INTERVAL_SECONDS),
                id="rocket_watch",
                kwargs={"target_groups": self.groups},
                replace_existing=True,
            )
        if not self.scheduler.running:
            self.scheduler.start()

    def stop(self) -> None:
        """Stop the watcher if running."""
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
