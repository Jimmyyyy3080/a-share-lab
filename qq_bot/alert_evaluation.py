"""Intraday alert measurement, feedback, and human-approved thresholds."""

from __future__ import annotations

from datetime import date, datetime
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Any


DEFAULT_THRESHOLDS = {
    "stock_change_pct": 5.0,
    "stock_amount_ratio": 2.0,
    "rocket_full_1m_pct": 1.2,
    "rocket_full_3m_pct": 2.0,
    "rocket_full_amount_yuan": 5_000_000,
    "rocket_full_burst_ratio": 2.5,
    "rocket_watch_1m_pct": 0.9,
    "rocket_watch_3m_pct": 1.6,
    "rocket_watch_amount_yuan": 3_000_000,
    "rocket_watch_burst_ratio": 2.0,
    "sector_change_pct": 3.0,
    "sector_breadth": 5,
}


def ensure_event_id(event: dict[str, Any]) -> dict[str, Any]:
    if event.get("event_id"):
        return event
    identity = "|".join(
        str(event.get(key) or "") for key in ("event_type", "target", "event_time", "source")
    )
    event["event_id"] = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    return event


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(percentile * len(ordered)) - 1))
    return round(float(ordered[index]), 3)


class AlertEvaluationStore:
    def __init__(self, base_dir: str | Path):
        self.base_dir = Path(base_dir)
        self.feedback_path = self.base_dir / "alert_feedback.json"

    def _poll_path(self, day: date) -> Path:
        return self.base_dir / f"alert_poll_metrics_{day.isoformat()}.jsonl"

    def _alert_path(self, day: date) -> Path:
        return self.base_dir / f"alert_events_{day.isoformat()}.jsonl"

    def _replay_path(self, day: date) -> Path:
        return self.base_dir / f"intraday_replay_{day.isoformat()}.json"

    @staticmethod
    def _append(path: Path, record: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    @staticmethod
    def _read_jsonl(path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        records: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                records.append(value)
        return records

    def record_poll(self, metrics: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
        current = now or datetime.now()
        record = {
            "timestamp": current.isoformat(timespec="seconds"),
            "stock_source": str(metrics.get("stock_source") or ""),
            "sector_source": str(metrics.get("sector_source") or ""),
            "watched_count": int(metrics.get("watched_count") or 0),
            "emitted_count": int(metrics.get("emitted_count") or 0),
            "suppressed_count": int(metrics.get("suppressed_count") or 0),
            "fallback_count": int(metrics.get("fallback_count") or 0),
            "source_failure_count": int(metrics.get("source_failure_count") or 0),
            "processing_latency_ms": float(metrics.get("processing_latency_ms") or 0),
            "quote_age_seconds": float(metrics.get("quote_age_seconds") or 0),
        }
        self._append(self._poll_path(current.date()), record)
        return record

    def record_alert(self, event: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
        current = now or datetime.now()
        event = ensure_event_id(dict(event))
        record = {
            "timestamp": current.isoformat(timespec="seconds"),
            "event_id": event["event_id"],
            "event_type": str(event.get("event_type") or "intraday"),
            "target": str(event.get("target") or ""),
            "source": str(event.get("source") or ""),
            "event_time": str(event.get("event_time") or ""),
            "latest_trade_time": str(event.get("latest_trade_time") or ""),
        }
        self._append(self._alert_path(current.date()), record)
        return record

    def record_replay_summary(self, summary: dict[str, Any], *, day: date | None = None) -> dict[str, Any]:
        current = day or date.today()
        record = {
            "date": current.isoformat(),
            "session_sample_count": int(summary.get("session_sample_count") or 0),
            "qualified_count": int(summary.get("qualified_count") or 0),
            "sent_count": int(summary.get("sent_count") or 0),
            "missed_alert_estimate": int(summary.get("missed_alert_estimate") or 0),
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        }
        _atomic_json(self._replay_path(current), record)
        return record

    def find_event(self, event_id: str) -> dict[str, Any]:
        for path in sorted(self.base_dir.glob("alert_events_*.jsonl"), reverse=True)[:30]:
            for record in reversed(self._read_jsonl(path)):
                if record.get("event_id") == event_id:
                    return record
        return {}

    def feedback_records(self) -> list[dict[str, Any]]:
        if not self.feedback_path.exists():
            return []
        try:
            payload = json.loads(self.feedback_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return list(payload.get("items") or []) if isinstance(payload, dict) else []

    def record_feedback(
        self,
        *,
        event_id: str,
        label: str,
        event_type: str,
        target_type: str,
        target_id: int,
        user_id: int,
        tier: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if label not in {"useful", "invalid"}:
            raise ValueError("unsupported alert feedback label")
        current = now or datetime.now()
        records = self.feedback_records()
        key = (str(event_id), int(user_id))
        record = {
            "event_id": str(event_id),
            "label": label,
            "event_type": str(event_type or "unknown"),
            "target_type": str(target_type),
            "target_id": int(target_id),
            "user_id": int(user_id),
            "tier": str(tier),
            "timestamp": current.isoformat(timespec="seconds"),
        }
        replaced = False
        for index, item in enumerate(records):
            if (str(item.get("event_id")), int(item.get("user_id") or 0)) == key:
                records[index] = record
                replaced = True
                break
        if not replaced:
            records.append(record)
        _atomic_json(self.feedback_path, {"items": records[-5000:]})
        return record

    def daily_summary(self, *, day: date | None = None) -> dict[str, Any]:
        current = day or date.today()
        polls = self._read_jsonl(self._poll_path(current))
        processing = [float(item.get("processing_latency_ms") or 0) for item in polls]
        quote_age = [float(item.get("quote_age_seconds") or 0) for item in polls]

        def switches(field: str) -> int:
            values = [str(item.get(field) or "") for item in polls if str(item.get(field) or "")]
            return sum(1 for before, after in zip(values, values[1:]) if before != after)

        feedback = self.feedback_records()
        labeled = len(feedback)
        invalid = sum(1 for item in feedback if item.get("label") == "invalid")
        replay: dict[str, Any] = {}
        replay_path = self._replay_path(current)
        if replay_path.exists():
            try:
                replay = json.loads(replay_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                replay = {}
        return {
            "date": current.isoformat(),
            "poll_count": len(polls),
            "watched_count": sum(int(item.get("watched_count") or 0) for item in polls),
            "emitted_count": sum(int(item.get("emitted_count") or 0) for item in polls),
            "suppressed_count": sum(int(item.get("suppressed_count") or 0) for item in polls),
            "fallback_count": sum(int(item.get("fallback_count") or 0) for item in polls),
            "source_failure_count": sum(int(item.get("source_failure_count") or 0) for item in polls),
            "stock_source_switches": switches("stock_source"),
            "sector_source_switches": switches("sector_source"),
            "processing_latency_ms": {
                "average": round(sum(processing) / len(processing), 3) if processing else 0.0,
                "p95": _percentile(processing, 0.95),
            },
            "quote_age_seconds": {
                "average": round(sum(quote_age) / len(quote_age), 3) if quote_age else 0.0,
                "p95": _percentile(quote_age, 0.95),
            },
            "feedback_count": labeled,
            "invalid_feedback_count": invalid,
            "labeled_false_positive_rate": round(invalid / labeled, 4) if labeled else None,
            "replay": replay,
        }


class ThresholdManager:
    def __init__(self, path: str | Path, *, evaluation_store: AlertEvaluationStore):
        self.path = Path(path)
        self.evaluation_store = evaluation_store

    def _read(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(payload, dict):
                    payload.setdefault("active", dict(DEFAULT_THRESHOLDS))
                    payload.setdefault("history", [])
                    payload.setdefault("recommendations", [])
                    return payload
            except (OSError, json.JSONDecodeError):
                pass
        return {"active": dict(DEFAULT_THRESHOLDS), "history": [], "recommendations": []}

    def active(self) -> dict[str, Any]:
        return dict(self._read()["active"])

    def recommend(self, event_type: str) -> dict[str, Any] | None:
        records = [item for item in self.evaluation_store.feedback_records() if item.get("event_type") == event_type]
        if len(records) < 10:
            return None
        invalid_ratio = sum(1 for item in records if item.get("label") == "invalid") / len(records)
        payload = self._read()
        active = dict(payload["active"])
        proposed = dict(active)
        if event_type == "sector_lift":
            key, lower, upper = "sector_change_pct", 2.0, 5.0
        else:
            key, lower, upper = "stock_change_pct", 3.0, 8.0
        delta = 0.5 if invalid_ratio > 0.4 else -0.5 if invalid_ratio < 0.15 else 0.0
        proposed[key] = round(max(lower, min(upper, float(active[key]) + delta)), 2)
        identity = f"{event_type}|{len(records)}|{proposed[key]}|{invalid_ratio:.4f}"
        recommendation = {
            "id": hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12],
            "event_type": event_type,
            "sample_count": len(records),
            "invalid_ratio": round(invalid_ratio, 4),
            "proposed": proposed,
            "status": "pending",
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        existing = next((item for item in payload["recommendations"] if item.get("id") == recommendation["id"]), None)
        if existing:
            return existing
        payload["recommendations"].append(recommendation)
        _atomic_json(self.path, payload)
        return recommendation

    def apply(self, recommendation_id: str, *, actor_tier: str) -> dict[str, Any]:
        if actor_tier != "internal":
            raise PermissionError("threshold changes require internal tier")
        payload = self._read()
        recommendation = next(
            (item for item in payload["recommendations"] if item.get("id") == recommendation_id and item.get("status") == "pending"),
            None,
        )
        if recommendation is None:
            raise KeyError("threshold recommendation not found")
        payload["history"].append({"active": dict(payload["active"]), "changed_at": datetime.now().isoformat(timespec="seconds")})
        payload["active"] = dict(recommendation["proposed"])
        recommendation["status"] = "applied"
        recommendation["applied_at"] = datetime.now().isoformat(timespec="seconds")
        _atomic_json(self.path, payload)
        return dict(recommendation)

    def rollback(self, *, actor_tier: str) -> dict[str, Any]:
        if actor_tier != "internal":
            raise PermissionError("threshold rollback requires internal tier")
        payload = self._read()
        if not payload["history"]:
            return dict(payload["active"])
        previous = payload["history"].pop()
        payload["active"] = dict(previous["active"])
        _atomic_json(self.path, payload)
        return dict(payload["active"])
