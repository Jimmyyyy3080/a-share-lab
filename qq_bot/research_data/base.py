"""Shared evidence contract for external research domains."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import re
from typing import Any


VALID_STATUSES = {"ok", "empty", "degraded", "failed", "unavailable"}
_SECRET_VALUE = re.compile(
    r"(?i)\b(token|secret|api[_-]?key|authorization|password|cookie)\s*[=:]\s*[^\s,;]+"
)


def sanitize_error(value: Any) -> str:
    text = str(value or "")[:1000]
    return _SECRET_VALUE.sub(lambda match: f"{match.group(1)}=[REDACTED]", text)


@dataclass
class DomainEvidence:
    domain: str
    target: str
    status: str
    records: list[dict[str, Any]] = field(default_factory=list)
    source: str = ""
    as_of: str = ""
    fetched_at: str = ""
    evidence_kind: str = ""
    stale: bool = False
    cache_hit: bool = False
    quality_flags: list[str] = field(default_factory=list)
    schema_version: str = "1.0"
    error: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status not in VALID_STATUSES:
            raise ValueError(f"invalid research evidence status: {self.status}")
        if not self.fetched_at:
            self.fetched_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self.records = [dict(item) for item in self.records if isinstance(item, dict)]
        self.quality_flags = sorted({str(item) for item in self.quality_flags if item})
        self.error = sanitize_error(self.error)

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["error"] = sanitize_error(value.get("error"))
        return value

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "DomainEvidence":
        allowed = {
            "domain",
            "target",
            "status",
            "records",
            "source",
            "as_of",
            "fetched_at",
            "evidence_kind",
            "stale",
            "cache_hit",
            "quality_flags",
            "schema_version",
            "error",
            "metadata",
        }
        return cls(**{key: value[key] for key in allowed if key in value})
