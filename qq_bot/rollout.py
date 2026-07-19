"""Privacy-safe rollout decisions for the QQ research agent V2."""

from __future__ import annotations

from dataclasses import dataclass
from typing import AbstractSet


@dataclass(frozen=True)
class RolloutDecision:
    run_v2: bool
    send_v2: bool
    reason: str


def choose_research_path(
    mode: str,
    actor_key: str,
    canary_actors: AbstractSet[str],
) -> RolloutDecision:
    normalized = str(mode or "off").strip().lower()
    actor = str(actor_key or "").strip()
    allowlist = {str(item).strip() for item in canary_actors if str(item).strip()}
    if normalized == "on":
        return RolloutDecision(True, True, "rollout_on")
    if normalized == "shadow":
        return RolloutDecision(True, False, "shadow_v1_visible")
    if normalized == "canary":
        allowed = bool(actor and actor in allowlist)
        return RolloutDecision(True, allowed, "canary_allowed" if allowed else "canary_v1_visible")
    return RolloutDecision(False, False, "rollout_off")
