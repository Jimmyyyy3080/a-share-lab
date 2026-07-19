"""In-memory source health tracking for intraday realtime adapters."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass
class SourceHealthState:
    source_name: str
    status: str = "healthy"
    failure_count: int = 0
    empty_count: int = 0
    stale_count: int = 0
    last_success_at: str = ""
    last_failure_at: str = ""
    last_error: str = ""
    recovered_at: str = ""


class SourceHealthMonitor:
    def __init__(self, *, failure_threshold: int = 3, empty_threshold: int = 3, stale_threshold: int = 3):
        self.failure_threshold = max(1, int(failure_threshold))
        self.empty_threshold = max(1, int(empty_threshold))
        self.stale_threshold = max(1, int(stale_threshold))
        self._states: dict[str, SourceHealthState] = {}
        self._last_emitted: dict[tuple[str, str], int] = {}

    def state_for(self, source_name: str) -> SourceHealthState:
        source = str(source_name or "unknown")
        if source not in self._states:
            self._states[source] = SourceHealthState(source_name=source)
        return self._states[source]

    def observe(self, payload: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any] | None:
        current = now or datetime.now()
        current_text = current.strftime("%Y-%m-%d %H:%M:%S")
        source = str(payload.get("source") or "unknown")
        status = str(payload.get("status") or "unknown")
        reason = str(payload.get("reason") or "")
        latest_quote_time = _latest_quote_time(payload)
        state = self.state_for(source)

        if status == "ok":
            was_unhealthy = state.status in {"failed", "empty", "stale"}
            state.status = "healthy"
            state.failure_count = 0
            state.empty_count = 0
            state.stale_count = 0
            state.last_success_at = current_text
            state.recovered_at = current_text if was_unhealthy else state.recovered_at
            state.last_error = ""
            if was_unhealthy:
                return self._event(
                    "source_health_recovered",
                    state,
                    current_text,
                    f"{source} 数据源已恢复。",
                    latest_quote_time=latest_quote_time,
                )
            return None

        if status in {"failed", "disabled"}:
            state.status = "failed"
            state.failure_count += 1
            state.last_failure_at = current_text
            state.last_error = reason
            if state.failure_count >= self.failure_threshold and self._should_emit(source, "source_health_fault", "failed", state.failure_count):
                return self._event("source_health_fault", state, current_text, reason or f"{source} 数据源连续失败。", latest_quote_time=latest_quote_time)
            return None

        if status == "empty":
            state.status = "empty"
            state.empty_count += 1
            state.last_failure_at = current_text
            state.last_error = reason
            if state.empty_count >= self.empty_threshold and self._should_emit(source, "source_health_fault", "empty", state.empty_count):
                return self._event("source_health_fault", state, current_text, reason or f"{source} 数据源连续空响应。", latest_quote_time=latest_quote_time)
            return None

        if status == "stale":
            state.status = "stale"
            state.stale_count += 1
            state.last_failure_at = current_text
            state.last_error = reason
            if state.stale_count >= self.stale_threshold and self._should_emit(source, "source_health_stale", "stale", state.stale_count):
                return self._event("source_health_stale", state, current_text, reason or f"{source} 数据源连续延迟。", latest_quote_time=latest_quote_time)
        return None

    def _should_emit(self, source: str, event_type: str, status: str, count: int) -> bool:
        key = (source, event_type, status)
        if self._last_emitted.get(key) == count:
            return False
        self._last_emitted[key] = count
        return True

    def _event(
        self,
        event_type: str,
        state: SourceHealthState,
        event_time: str,
        reason: str,
        *,
        latest_quote_time: str = "",
    ) -> dict[str, Any]:
        severity = "info" if event_type == "source_health_recovered" else "warning"
        return {
            "event_type": event_type,
            "target": "盘中预警数据源",
            "severity": severity,
            "event_time": event_time,
            "latest_trade_time": latest_quote_time,
            "reason": reason,
            "source": state.source_name,
            "cooldown_key": f"{event_type}:{state.source_name}:{state.status}",
            "evidence": {
                "source": state.source_name,
                "status": state.status,
                "failure_count": state.failure_count,
                "empty_count": state.empty_count,
                "stale_count": state.stale_count,
                "last_success_at": state.last_success_at,
                "last_failure_at": state.last_failure_at,
                "last_error": state.last_error,
                "recovered_at": state.recovered_at,
                "latest_quote_time": latest_quote_time,
            },
        }


def _latest_quote_time(payload: dict[str, Any]) -> str:
    for quote in (payload.get("quotes") or {}).values():
        if isinstance(quote, dict) and quote.get("latest_quote_time"):
            return str(quote["latest_quote_time"])
    for sector in payload.get("sectors") or []:
        if isinstance(sector, dict) and sector.get("latest_quote_time"):
            return str(sector["latest_quote_time"])
    return ""
