"""Atomic TTL cache for normalized research evidence."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Callable

from qq_bot.research_data.base import DomainEvidence


_SENSITIVE_KEY = re.compile(r"(?i)(token|secret|api[_-]?key|authorization|password|cookie)")


def _contains_sensitive_key(value: Any) -> bool:
    if isinstance(value, dict):
        return any(_SENSITIVE_KEY.search(str(key)) or _contains_sensitive_key(item) for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return any(_contains_sensitive_key(item) for item in value)
    return False


@dataclass(frozen=True)
class CacheRead:
    status: str
    evidence: DomainEvidence | None = None
    reason: str = ""


class AtomicResearchCache:
    def __init__(
        self,
        root: str | Path,
        *,
        max_records: int = 200,
        max_bytes: int = 2_000_000,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.root = Path(root)
        self.max_records = max(1, int(max_records))
        self.max_bytes = max(1024, int(max_bytes))
        self.now_fn = now_fn or (lambda: datetime.now(timezone.utc))

    def path_for(self, domain: str, target: str, query_version: str) -> Path:
        normalized_domain = re.sub(r"[^a-z0-9_-]+", "_", str(domain).lower()).strip("_") or "unknown"
        digest = hashlib.sha256(f"{target}\0{query_version}".encode("utf-8")).hexdigest()[:24]
        return self.root / normalized_domain / f"{digest}.json"

    def put(self, domain: str, target: str, query_version: str, evidence: DomainEvidence) -> Path:
        if len(evidence.records) > self.max_records:
            raise ValueError(f"research cache record limit exceeded: {len(evidence.records)}")
        payload = {
            "cache_key": {"domain": domain, "target": target, "query_version": query_version},
            "evidence": evidence.to_dict(),
        }
        if _contains_sensitive_key(payload):
            raise ValueError("sensitive keys cannot be persisted in research cache")
        encoded = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        if len(encoded) > self.max_bytes:
            raise ValueError(f"research cache size limit exceeded: {len(encoded)} bytes")
        destination = self.path_for(domain, target, query_version)
        destination.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return destination

    def get(
        self,
        domain: str,
        target: str,
        query_version: str,
        *,
        ttl_seconds: int,
        allow_stale: bool = False,
    ) -> CacheRead:
        path = self.path_for(domain, target, query_version)
        if not path.exists():
            return CacheRead("miss", reason="cache entry missing")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            evidence = DomainEvidence.from_dict(payload["evidence"])
        except Exception as exc:
            suffix = self.now_fn().strftime("%Y%m%d%H%M%S")
            quarantine = path.with_name(path.name + f".corrupt.{suffix}")
            try:
                os.replace(path, quarantine)
            except OSError:
                pass
            return CacheRead("corrupt", reason=f"corrupt cache quarantined: {type(exc).__name__}")
        try:
            fetched = datetime.fromisoformat(evidence.fetched_at.replace("Z", "+00:00"))
            if fetched.tzinfo is None:
                fetched = fetched.replace(tzinfo=timezone.utc)
            now = self.now_fn()
            if now.tzinfo is None:
                now = now.replace(tzinfo=timezone.utc)
            age_seconds = max(0.0, (now.astimezone(timezone.utc) - fetched.astimezone(timezone.utc)).total_seconds())
        except ValueError:
            age_seconds = float("inf")
        if age_seconds <= max(0, int(ttl_seconds)):
            return CacheRead("fresh", replace(evidence, cache_hit=True, stale=False))
        if allow_stale:
            flags = sorted(set(evidence.quality_flags) | {"stale_cache"})
            return CacheRead("stale", replace(evidence, cache_hit=True, stale=True, quality_flags=flags))
        return CacheRead("expired", reason=f"cache age {age_seconds:.0f}s exceeds TTL")
