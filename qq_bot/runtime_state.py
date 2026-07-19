"""Small local runtime-state helpers for operational QQ commands."""

from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
from typing import Any

from qq_bot.config import QQ_BOT_ALERT_EVENTS_PATH
from qq_bot.alert_evaluation import ensure_event_id


SENSITIVE_KEYS = {"token", "secret", "password", "cookie", "api_key", "app_secret", "authorization", "cooldown_key"}
SEVERITY_RANK = {"critical": 5, "high": 4, "warning": 3, "medium": 2, "info": 1, "": 0}


def build_research_audit_record(
    *,
    research_rounds: int,
    tool_calls: int,
    tool_status_counts: dict[str, Any],
    evidence_count: int,
    trust_summary: dict[str, Any],
    reasoner_status: str,
    claim_verification: str,
    fallback_used: bool,
    send_result: str,
) -> dict[str, Any]:
    """Return bounded V2 runtime metrics without prompts or evidence records."""
    return {
        "research_rounds": min(2, max(0, int(research_rounds))),
        "tool_calls": min(8, max(0, int(tool_calls))),
        "tool_status_counts": {
            str(key): max(0, int(value)) for key, value in dict(tool_status_counts or {}).items()
        },
        "evidence_count": max(0, int(evidence_count)),
        "trust_summary": {
            str(key): max(0, int(value)) for key, value in dict(trust_summary or {}).items()
        },
        "reasoner_status": str(reasoner_status or "unknown")[:40],
        "claim_verification": str(claim_verification or "not_run")[:40],
        "fallback_used": bool(fallback_used),
        "send_result": str(send_result or "unknown")[:40],
    }


def _strip_sensitive(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): _strip_sensitive(item)
            for key, item in value.items()
            if str(key).strip().lower() not in SENSITIVE_KEYS
        }
    if isinstance(value, list):
        return [_strip_sensitive(item) for item in value]
    return value


def _event_evidence_count(event: dict[str, Any]) -> int:
    evidence = event.get("evidence")
    if isinstance(evidence, dict):
        return len([key for key in evidence if str(key).strip().lower() not in SENSITIVE_KEYS])
    if isinstance(evidence, list):
        return len(evidence)
    if event.get("events") and isinstance(event.get("events"), list):
        return len(event["events"])
    return 0


def append_alert_event(
    event: dict[str, Any],
    data_trust_status: dict[str, Any] | None = None,
    *,
    path: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Append sanitized alert metadata without message text or credentials."""
    current = now or datetime.now()
    event = ensure_event_id(dict(event))
    record = {
        "timestamp": current.isoformat(timespec="seconds"),
        "event_type": str(event.get("event_type") or "intraday"),
        "event_id": str(event.get("event_id") or ""),
        "target": str(event.get("target") or "盘中事件"),
        "severity": str(event.get("severity") or "info"),
        "event_time": str(event.get("event_time") or current.strftime("%Y-%m-%d %H:%M:%S")),
        "source": str(event.get("source") or "unknown"),
        "data_status": str((data_trust_status or {}).get("status") or ""),
        "reason": str(event.get("reason") or "")[:240],
        "evidence_count": _event_evidence_count(event),
    }
    if event.get("latest_trade_time"):
        record["latest_trade_time"] = str(event.get("latest_trade_time"))
    record = _strip_sensitive(record)
    state_path = Path(path or QQ_BOT_ALERT_EVENTS_PATH)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with state_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def read_today_alert_events(*, path: str | Path | None = None, today: date | None = None) -> list[dict[str, Any]]:
    current = today or date.today()
    state_path = Path(path or QQ_BOT_ALERT_EVENTS_PATH)
    if not state_path.exists():
        return []
    events: list[dict[str, Any]] = []
    for line in state_path.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if str(item.get("timestamp") or item.get("event_time") or "").startswith(current.isoformat()):
            events.append(item)
    return events


def read_today_alert_summary(*, path: str | Path | None = None, today: date | None = None) -> dict[str, Any]:
    events = read_today_alert_events(path=path, today=today)
    if not events:
        return {
            "count": 0,
            "highest_severity": "",
            "latest_event": {},
            "source": "",
            "data_status": "",
            "events": [],
        }
    latest = events[-1]
    highest = max(events, key=lambda item: SEVERITY_RANK.get(str(item.get("severity") or ""), 0))
    return {
        "count": len(events),
        "highest_severity": str(highest.get("severity") or ""),
        "latest_event": latest,
        "source": str(latest.get("source") or ""),
        "data_status": str(latest.get("data_status") or ""),
        "events": events[-5:],
    }
