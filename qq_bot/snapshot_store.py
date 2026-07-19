"""Atomic local snapshots for validated QQ research observations."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from typing import Any


SENSITIVE_KEYS = {"token", "secret", "password", "cookie", "api_key", "authorization"}


def _contains_sensitive(value: Any) -> bool:
    if isinstance(value, dict):
        return any(
            str(key).strip().lower() in SENSITIVE_KEYS or _contains_sensitive(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_sensitive(item) for item in value)
    return False


class SnapshotStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    @staticmethod
    def _domain(value: str) -> str:
        normalized = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(value or "unknown")).strip("_")
        return normalized or "unknown"

    def _path(self, domain: str, target: str) -> Path:
        digest = hashlib.sha256(str(target).encode("utf-8")).hexdigest()[:16]
        return self.root / self._domain(domain) / f"{digest}.json"

    def write(
        self,
        domain: str,
        target: str,
        payload: dict[str, Any],
        meta: dict[str, Any],
    ) -> dict[str, Any]:
        record = {
            "schema_version": 1,
            "domain": str(domain),
            "target": str(target),
            "written_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "meta": dict(meta),
            "payload": dict(payload),
        }
        if _contains_sensitive(record):
            raise ValueError("snapshot contains sensitive keys")

        path = self._path(domain, target)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(record, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        temp.replace(path)
        return record

    def read_latest(self, domain: str, target: str) -> dict[str, Any] | None:
        path = self._path(domain, target)
        if not path.exists():
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
