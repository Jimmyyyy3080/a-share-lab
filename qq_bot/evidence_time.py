"""Temporal compatibility rules for multi-source research evidence."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from itertools import combinations
from typing import Any


_REALTIME_DOMAINS = {
    "realtime_quote",
    "order_book",
    "sector_realtime_snapshot",
    "stock_capital_flow",
    "sector_flow",
    "northbound",
    "market_heat",
}
_HISTORICAL_DOMAINS = {"daily_basis", "historical_daily", "technical_history"}
_PUBLICATION_DOMAINS = {
    "stock_announcements",
    "announcements",
    "stock_reports",
    "reports",
    "stock_financials",
    "financials",
    "investor_interaction",
}


def infer_evidence_kind(domain: str) -> str:
    normalized = str(domain or "").strip().lower()
    if normalized in _REALTIME_DOMAINS:
        return "realtime"
    if normalized in _HISTORICAL_DOMAINS:
        return "historical"
    if normalized in _PUBLICATION_DOMAINS:
        return "publication"
    return "snapshot"


def _parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


@dataclass(frozen=True)
class TemporalAssessment:
    mode: str
    compatible: bool
    blocked_claim_types: tuple[str, ...] = ()
    incompatible_evidence_ids: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        for key in ("blocked_claim_types", "incompatible_evidence_ids", "warnings"):
            value[key] = list(value[key])
        return value


def assess_temporal_compatibility(
    items: list[dict[str, Any]],
    *,
    realtime_tolerance_seconds: int = 900,
) -> TemporalAssessment:
    normalized: list[dict[str, Any]] = []
    kinds: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        domain = str(item.get("domain") or item.get("tool_name") or "")
        kind = str(item.get("evidence_kind") or infer_evidence_kind(domain))
        kinds.add(kind)
        normalized.append(
            {
                "evidence_id": str(item.get("evidence_id") or ""),
                "domain": domain,
                "kind": kind,
                "as_of": str(item.get("as_of") or ""),
                "parsed": _parse_time(item.get("as_of")),
            }
        )

    if "historical" in kinds and "realtime" in kinds:
        mode = "historical_plus_intraday"
    elif "realtime" in kinds:
        mode = "intraday"
    elif "historical" in kinds:
        mode = "historical_only"
    else:
        mode = "multi_source_snapshot" if normalized else "unavailable"

    incompatible: set[str] = set()
    realtime = [item for item in normalized if item["kind"] == "realtime"]
    tolerance = max(0, int(realtime_tolerance_seconds))
    for left, right in combinations(realtime, 2):
        if left["domain"] == right["domain"]:
            continue
        left_time = left["parsed"]
        right_time = right["parsed"]
        if left_time is None or right_time is None:
            incompatible.update(filter(None, (left["evidence_id"], right["evidence_id"])))
            continue
        if abs((left_time - right_time).total_seconds()) > tolerance:
            incompatible.update(filter(None, (left["evidence_id"], right["evidence_id"])))

    blocked = ("simultaneous_flow",) if incompatible else ()
    warnings = (
        "价格与资金数据时间不一致，不能作为同一时点的同步证据。",
    ) if incompatible else ()
    return TemporalAssessment(
        mode=mode,
        compatible=not incompatible,
        blocked_claim_types=blocked,
        incompatible_evidence_ids=tuple(sorted(incompatible)),
        warnings=warnings,
    )
