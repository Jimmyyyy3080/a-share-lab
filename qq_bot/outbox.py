"""Durable local outbox for official QQ operational notifications."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Callable, Iterator

from qq_bot.compliance import finalize_paid_output


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def _file_lock(path: Path) -> Iterator[None]:
    lock_path = path.with_suffix(path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class OutboxStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def _read_unlocked(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"items": []}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"items": []}
        return {"items": list(payload.get("items") or [])} if isinstance(payload, dict) else {"items": []}

    def _write_unlocked(self, payload: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def items(self) -> list[dict[str, Any]]:
        with _file_lock(self.path):
            return list(self._read_unlocked()["items"])

    def enqueue(
        self,
        *,
        notification_key: str,
        target_type: str,
        target_id: int,
        message: str,
        feature_name: str,
        data_status: str,
    ) -> dict[str, Any]:
        key = str(notification_key).strip()
        item_id = hashlib.sha256(key.encode("utf-8")).hexdigest()[:20]
        with _file_lock(self.path):
            payload = self._read_unlocked()
            existing = next((item for item in payload["items"] if item.get("notification_key") == key), None)
            if existing:
                return dict(existing)
            current = _now()
            item = {
                "id": item_id,
                "notification_key": key,
                "target_type": str(target_type),
                "target_id": int(target_id),
                "message": str(message),
                "feature_name": str(feature_name),
                "data_status": str(data_status),
                "status": "pending",
                "attempts": 0,
                "last_error": "",
                "created_at": current,
                "updated_at": current,
            }
            payload["items"].append(item)
            payload["items"] = payload["items"][-500:]
            self._write_unlocked(payload)
            return dict(item)

    def record_attempt(self, item_id: str, *, delivered: bool, error: str = "") -> dict[str, Any]:
        with _file_lock(self.path):
            payload = self._read_unlocked()
            updated: dict[str, Any] = {}
            for item in payload["items"]:
                if item.get("id") != item_id:
                    continue
                item["attempts"] = int(item.get("attempts") or 0) + 1
                item["status"] = "delivered" if delivered else "failed"
                item["last_error"] = "" if delivered else str(error)[:300]
                item["updated_at"] = _now()
                updated = dict(item)
                break
            self._write_unlocked(payload)
            return updated

    def backlog_count(self, *, max_attempts: int = 5) -> int:
        return sum(
            1
            for item in self.items()
            if item.get("status") != "delivered" and int(item.get("attempts") or 0) < max_attempts
        )


class OutboxDrainer:
    def __init__(
        self,
        *,
        store: OutboxStore,
        sender: Callable[..., bool],
        max_attempts: int = 5,
        tier_resolver: Callable[[str, int], str] | None = None,
    ):
        self.store = store
        self.sender = sender
        self.max_attempts = max(1, int(max_attempts))
        self.tier_resolver = tier_resolver or (lambda target_type, target_id: "free_trial")

    def drain_once(self) -> dict[str, int]:
        summary = {"processed": 0, "delivered": 0, "failed": 0}
        for item in self.store.items():
            if item.get("status") == "delivered" or int(item.get("attempts") or 0) >= self.max_attempts:
                continue
            summary["processed"] += 1
            error = ""
            try:
                sent = bool(
                    self.sender(
                        str(item.get("target_type") or "group"),
                        int(item.get("target_id") or 0),
                        finalize_paid_output(str(item.get("message") or "")),
                        feature_name=str(item.get("feature_name") or "daily_report"),
                        data_status=str(item.get("data_status") or ""),
                        tier=self.tier_resolver(str(item.get("target_type") or "group"), int(item.get("target_id") or 0)),
                    )
                )
            except Exception as exc:  # noqa: BLE001
                sent = False
                error = f"{type(exc).__name__}: {exc}"
            self.store.record_attempt(str(item.get("id") or ""), delivered=sent, error=error or "send returned false")
            summary["delivered" if sent else "failed"] += 1
        return summary
