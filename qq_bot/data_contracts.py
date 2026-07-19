"""Canonical trust metadata for QQ research observations."""

from __future__ import annotations

from dataclasses import asdict, dataclass


CANONICAL_TRUST_STATES = frozenset({"verified", "degraded", "stale", "unavailable"})


def normalize_trust_state(status: str, *, stale: bool = False) -> str:
    """Map legacy source statuses into the canonical four-state contract."""
    if stale:
        return "stale"
    value = str(status or "").strip().lower()
    if value in {"ok", "fresh", "verified"}:
        return "verified"
    if value == "degraded":
        return "degraded"
    if value == "stale":
        return "stale"
    return "unavailable"


@dataclass(frozen=True)
class ObservationMeta:
    source: str
    as_of: str
    fetched_at: str = ""
    market_session: str = ""
    trust_state: str = "unavailable"
    freshness: str = "unknown"
    completeness: float = 0.0
    fallback_used: bool = False

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def can_support_current_claim(meta: ObservationMeta) -> bool:
    """Return whether an observation may support a current-market claim."""
    return meta.trust_state in {"verified", "degraded"}
