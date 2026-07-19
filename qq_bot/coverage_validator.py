"""Coverage checks for multi-question QQ research replies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from qq_bot.query_contract import FINAL_STATUSES, QueryContract


@dataclass(frozen=True)
class CoverageValidation:
    valid: bool
    total_count: int
    covered_count: int
    answered_count: int
    degraded_count: int
    clarification_count: int
    missing_unit_ids: tuple[str, ...]
    invalid_unit_ids: tuple[str, ...]
    missing_requirement_ids: tuple[str, ...]
    subject_mismatch_unit_ids: tuple[str, ...]
    missing_evidence_unit_ids: tuple[str, ...]


def validate_coverage(
    contract: QueryContract,
    outcomes: Mapping[str, Any],
) -> CoverageValidation:
    """Validate terminal status and optional semantic answer metadata."""

    statuses: dict[str, str] = {}
    missing_requirements: list[str] = []
    subject_mismatches: list[str] = []
    missing_evidence: list[str] = []
    for unit in contract.query_units:
        raw_outcome = outcomes.get(unit.id)
        structured = isinstance(raw_outcome, Mapping)
        status = (
            str(raw_outcome.get("status") or "")
            if structured
            else str(raw_outcome or "")
        )
        if not status and unit.status == "clarification_required":
            status = "clarification_required"
        statuses[unit.id] = status

        if not structured or status != "answered":
            continue
        expected_subjects = {
            subject.canonical_id or subject.code or subject.name
            for subject in unit.comparison_subjects
        } or {unit.subject.canonical_id or unit.subject.code or unit.subject.name}
        actual_subjects = {
            str(item)
            for item in (raw_outcome.get("subject_ids") or [])
            if str(item)
        }
        subject_id = str(raw_outcome.get("subject_id") or "")
        if subject_id:
            actual_subjects.add(subject_id)
        if expected_subjects - actual_subjects:
            subject_mismatches.append(unit.id)

        answered_intents = {
            str(item)
            for item in (raw_outcome.get("answered_intents") or [])
            if str(item)
        }
        requirements = unit.answer_requirements or unit.intents
        missing_requirements.extend(
            f"{unit.id}:{requirement}"
            for requirement in requirements
            if requirement not in answered_intents
        )
        if unit.required_evidence and not tuple(raw_outcome.get("evidence_ids") or ()):
            missing_evidence.append(unit.id)

    missing = tuple(unit_id for unit_id, status in statuses.items() if not status)
    status_invalid = {
        unit_id
        for unit_id, status in statuses.items()
        if status and status not in FINAL_STATUSES
    }
    semantic_invalid = set(subject_mismatches) | set(missing_evidence) | {
        item.split(":", 1)[0]
        for item in missing_requirements
    }
    invalid = tuple(
        unit.id
        for unit in contract.query_units
        if unit.id in status_invalid or unit.id in semantic_invalid
    )
    answered = sum(status == "answered" for status in statuses.values())
    degraded = sum(status == "degraded" for status in statuses.values())
    clarification = sum(status == "clarification_required" for status in statuses.values())
    covered = answered + degraded + clarification
    total = len(contract.query_units)
    valid = not missing and not invalid and covered == total
    return CoverageValidation(
        valid=valid,
        total_count=total,
        covered_count=covered,
        answered_count=answered,
        degraded_count=degraded,
        clarification_count=clarification,
        missing_unit_ids=missing,
        invalid_unit_ids=invalid,
        missing_requirement_ids=tuple(missing_requirements),
        subject_mismatch_unit_ids=tuple(subject_mismatches),
        missing_evidence_unit_ids=tuple(missing_evidence),
    )
