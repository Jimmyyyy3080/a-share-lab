"""Parse market movement questions and resolve stock/sector subjects."""

from __future__ import annotations

from dataclasses import dataclass
import re

from qq_bot.entity_resolver import EntityCandidate, EntityResolution, EntityResolver


@dataclass(frozen=True)
class MovementQuestion:
    raw: str
    subject: str
    movement: str
    explicit_kind: str = ""


@dataclass(frozen=True)
class MovementSubjectResolution:
    status: str
    kind: str = ""
    canonical_id: str = ""
    name: str = ""
    confidence: float = 0.0
    candidates: tuple[EntityCandidate, ...] = ()


_MOVEMENT = r"涨停|跌停|大涨|大跌|上涨|下跌|拉升|跳水"
_QUESTION_PATTERNS = (
    re.compile(
        rf"^(?:为什么|为何|因为什么|什么原因(?:导致|使得)?)(?P<subject>.+?)"
        rf"(?:会|能)?(?P<move>{_MOVEMENT})(?:了|呢|啊|呀|怎么回事)?$"
    ),
    re.compile(
        rf"^(?P<subject>.+?)(?:为什么|为何|因为什么|什么原因|怎么会)"
        rf"(?:会|能)?(?P<move>{_MOVEMENT})(?:了|呢|啊|呀|怎么回事)?$"
    ),
    re.compile(
        rf"^(?P<subject>.+?)(?P<move>{_MOVEMENT})"
        r"(?:的?原因(?:是什么|是啥)?|(?:是)?什么原因|(?:是)?为什么|"
        r"是怎么回事|怎么回事|为何)(?:呢|啊|呀)?$"
    ),
)
_KIND_MARKER = re.compile(r"(?P<marker>板块|行业|概念|方向|股票)$")
_TERMINAL_PUNCTUATION = re.compile(r"[?？!！。．.]+$")


def parse_movement_question(value: str) -> MovementQuestion | None:
    """Extract a causal movement question without choosing an entity kind."""
    raw = str(value or "").strip()
    text = re.sub(r"\s+", "", raw)
    text = _TERMINAL_PUNCTUATION.sub("", text)
    text = re.sub(r"^(?:今天|今日)", "", text)
    for pattern in _QUESTION_PATTERNS:
        match = pattern.fullmatch(text)
        if not match:
            continue
        subject = match.group("subject").strip()
        marker_match = _KIND_MARKER.search(subject)
        explicit_kind = ""
        if marker_match:
            explicit_kind = (
                "stock" if marker_match.group("marker") == "股票" else "sector"
            )
            subject = _KIND_MARKER.sub("", subject).strip()
        if subject:
            return MovementQuestion(
                raw=raw,
                subject=subject,
                movement=match.group("move"),
                explicit_kind=explicit_kind,
            )
    return None


def _from_candidate(candidate: EntityCandidate) -> MovementSubjectResolution:
    return MovementSubjectResolution(
        status="resolved",
        kind=candidate.kind,
        canonical_id=candidate.canonical_id,
        name=candidate.name,
        confidence=candidate.confidence,
        candidates=(candidate,),
    )


def _from_expected(
    resolution: EntityResolution, kind: str
) -> MovementSubjectResolution:
    if resolution.status == "resolved" and resolution.selected:
        return _from_candidate(resolution.selected)
    return MovementSubjectResolution(
        status=resolution.status,
        kind=kind,
        candidates=resolution.candidates,
    )


def resolve_movement_subject(
    question: MovementQuestion, resolver: EntityResolver
) -> MovementSubjectResolution:
    """Resolve stock and sector interpretations before applying selection rules."""
    stock = resolver.resolve(question.subject, expected_kind="stock")
    sector = resolver.resolve(question.subject, expected_kind="sector")

    if question.explicit_kind == "stock":
        return _from_expected(stock, "stock")
    if question.explicit_kind == "sector":
        return _from_expected(sector, "sector")

    resolved = tuple(
        resolution.selected
        for resolution in (stock, sector)
        if resolution.status == "resolved" and resolution.selected is not None
    )
    ambiguous_candidates = tuple(
        candidate
        for resolution in (stock, sector)
        if resolution.status == "ambiguous" and len(resolution.candidates) > 1
        for candidate in resolution.candidates
    )
    if (
        len(resolved) == 1
        and resolved[0].kind == "sector"
        and resolved[0].match_type == "exact_name"
        and ambiguous_candidates
        and all(
            candidate.match_type == "fuzzy" and candidate.confidence < 0.86
            for candidate in ambiguous_candidates
        )
    ):
        return _from_candidate(resolved[0])
    if ambiguous_candidates:
        return MovementSubjectResolution(
            status="ambiguous", candidates=resolved + ambiguous_candidates
        )
    if len(resolved) == 1:
        return _from_candidate(resolved[0])
    if len(resolved) > 1:
        return MovementSubjectResolution(status="ambiguous", candidates=resolved)

    candidates = stock.candidates + sector.candidates
    return MovementSubjectResolution(status="unknown", candidates=candidates)
