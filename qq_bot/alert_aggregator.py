"""Aggregation and rate limiting for intraday alert V2."""

from __future__ import annotations

from datetime import datetime
from datetime import timedelta
from typing import Any


class AlertAggregator:
    def __init__(self, *, cooldown_seconds: int = 1800, max_events: int = 5, digest_threshold: int = 4):
        self._cache: dict[str, datetime] = {}
        self.cooldown = timedelta(seconds=cooldown_seconds)
        self.max_events = max(1, int(max_events))
        self.digest_threshold = max(2, int(digest_threshold))

    def _should_push(self, key: str, now: datetime) -> bool:
        last = self._cache.get(key)
        if last and now - last < self.cooldown:
            return False
        self._cache[key] = now
        return True

    def filter(self, events: list[dict[str, Any]], *, now: datetime | None = None) -> list[dict[str, Any]]:
        current = now or datetime.now()
        eligible = [
            event
            for event in events
            if self._should_push(str(event.get("cooldown_key") or f"{event.get('event_type')}:{event.get('target')}"), current)
        ]
        if len(eligible) >= self.digest_threshold:
            names = "、".join(str(event.get("target")) for event in eligible[: self.max_events])
            digest = {
                "event_type": "alert_digest",
                "target": "盘中预警摘要",
                "severity": "medium",
                "event_time": current.strftime("%Y-%m-%d %H:%M:%S"),
                "latest_trade_time": "",
                "reason": f"本轮触发 {len(eligible)} 条事件：{names}",
                "source": "alert_aggregator",
                "cooldown_key": "alert_digest:cycle",
            }
            digest["events"] = eligible[: self.max_events]
            return [digest]
        return eligible[: self.max_events]
