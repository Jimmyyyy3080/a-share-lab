"""Verify structured LLM research claims against deterministic evidence."""

from __future__ import annotations

import json
import re
from typing import Any

from qq_bot.compliance import contains_banned_words


NUMBER_PATTERN = re.compile(r"(?<![A-Za-z])[-+]?\d+(?:\.\d+)?")
DATE_PATTERN = re.compile(r"20\d{2}-\d{2}-\d{2}")
PROBABILITY_PATTERN = re.compile(r"(?:概率|可能性)[^。；\n]{0,12}\d+(?:\.\d+)?%|\d+(?:\.\d+)?%[^。；\n]{0,12}(?:概率|可能性)")


def _numeric_values(value: Any) -> set[float]:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    values: set[float] = set()
    for token in NUMBER_PATTERN.findall(text):
        try:
            values.add(float(token))
        except ValueError:
            continue
    return values


def _numbers_supported(text: str, allowed: set[float]) -> bool:
    for token in NUMBER_PATTERN.findall(text):
        try:
            number = float(token)
        except ValueError:
            continue
        if not any(
            abs(number - value) <= max(0.01, abs(value) * 0.0005)
            for value in allowed
        ):
            return False
    return True


def _has_calibrated_probability(evidence: dict[str, Any]) -> bool:
    return any(
        str(item.get("observation_type") or (item.get("record") or {}).get("observation_type") or "")
        == "calibrated_probability"
        for item in evidence.get("evidence_items") or []
        if isinstance(item, dict)
    )


def _claim_is_supported(
    claim: dict[str, Any],
    *,
    valid_ids: set[str],
    allowed_numbers: set[float],
    evidence_text: str,
    calibrated_probability: bool,
) -> tuple[bool, str]:
    text = str(claim.get("text") or "").strip()
    ids = [str(item) for item in claim.get("evidence_ids") or []]
    if not text:
        return False, "empty_claim"
    if not ids or any(item not in valid_ids for item in ids):
        return False, "unknown_evidence_id"
    policy_tokens = ("政策", "监管", "国常会", "部委")
    if any(token in text for token in policy_tokens) and not any(token in evidence_text for token in policy_tokens):
        return False, "unsupported_policy_catalyst"
    overseas_tokens = ("海外", "美股", "映射", "外盘")
    if any(token in text for token in overseas_tokens) and not any(token in evidence_text for token in overseas_tokens):
        return False, "unsupported_overseas_catalyst"
    if PROBABILITY_PATTERN.search(text) and not calibrated_probability:
        return False, "unsupported_probability"
    if not _numbers_supported(text, allowed_numbers):
        return False, "unsupported_number"
    if any(date not in evidence_text for date in DATE_PATTERN.findall(text)):
        return False, "unsupported_date"
    if contains_banned_words(text):
        return False, "trading_language"
    return True, ""


def _temporally_blocked_claim(claim: dict[str, Any], evidence: dict[str, Any]) -> bool:
    if "simultaneous_flow" not in set(evidence.get("blocked_claim_types") or []):
        return False
    incompatible = {str(value) for value in evidence.get("incompatible_evidence") or []}
    claim_ids = {str(value) for value in claim.get("evidence_ids") or []}
    if len(claim_ids & incompatible) < 2:
        return False
    text = str(claim.get("text") or "")
    return any(
        token in text
        for token in (
            "同步",
            "同时",
            "资金与价格",
            "资金推动",
            "资金流入推动",
            "量价共振",
        )
    )


def verify_research_result(
    research_result: dict[str, Any],
    evidence: dict[str, Any],
) -> dict[str, Any]:
    """Drop unsupported claims while preserving a deterministic audit reason."""
    result = dict(research_result or {})
    items = [item for item in evidence.get("evidence_items") or [] if isinstance(item, dict)]
    valid_ids = {str(item.get("evidence_id")) for item in items if item.get("evidence_id")}
    allowed_numbers = _numeric_values({"evidence_items": items, "metrics": evidence.get("metrics") or {}})
    evidence_text = json.dumps(evidence, ensure_ascii=False, sort_keys=True)
    available_tools = {
        str(item.get("tool_name") or "")
        for item in items
        if str(item.get("tool_name") or "")
    }
    overlay = evidence.get("intraday_overlay") if isinstance(evidence.get("intraday_overlay"), dict) else {}
    realtime_available = "realtime_quote" in available_tools or overlay.get("status") in {"ok", "stale"}
    capital_available = "stock_capital_flow" in available_tools
    calibrated = _has_calibrated_probability(evidence)
    reasons: list[str] = []

    for key in (
        "confirmed_facts",
        "interpretations",
        "cross_section",
        "capital_migration",
        "scenarios",
        "trigger_conditions",
        "failure_signals",
    ):
        kept: list[dict[str, Any]] = []
        for claim in result.get(key) or []:
            if not isinstance(claim, dict):
                reasons.append("invalid_claim")
                continue
            supported, reason = _claim_is_supported(
                claim,
                valid_ids=valid_ids,
                allowed_numbers=allowed_numbers,
                evidence_text=evidence_text,
                calibrated_probability=calibrated,
            )
            if supported and _temporally_blocked_claim(claim, evidence):
                supported = False
                reason = "temporally_incompatible_claim"
            if supported:
                item = dict(claim)
                if key == "scenarios":
                    for field in ("trigger", "failure_signal"):
                        extra_text = str(item.get(field) or "").strip()
                        if extra_text and (
                            not _numbers_supported(extra_text, allowed_numbers)
                            or contains_banned_words(extra_text)
                        ):
                            reasons.append("unsupported_scenario_condition")
                            item[field] = ""
                kept.append(item)
            else:
                reasons.append(reason)
        result[key] = kept

    hypotheses: list[dict[str, Any]] = []
    for hypothesis in result.get("hypotheses") or []:
        if not isinstance(hypothesis, dict) or not str(hypothesis.get("text") or "").strip():
            reasons.append("invalid_hypothesis")
            continue
        verification = str(
            hypothesis.get("verification_needed") or hypothesis.get("needs_evidence") or ""
        ).strip()
        if not verification:
            reasons.append("missing_hypothesis_verification")
            continue
        if contains_banned_words(str(hypothesis.get("text") or "")):
            reasons.append("trading_language")
            continue
        hypotheses.append(dict(hypothesis))
    result["hypotheses"] = hypotheses

    summary = str(result.get("summary") or "").strip()
    policy_tokens = ("政策", "监管", "国常会", "部委")
    overseas_tokens = ("海外", "美股", "映射", "外盘")
    if any(token in summary for token in policy_tokens) and not any(token in evidence_text for token in policy_tokens):
        summary = ""
        reasons.append("unsupported_policy_catalyst")
    elif any(token in summary for token in overseas_tokens) and not any(token in evidence_text for token in overseas_tokens):
        summary = ""
        reasons.append("unsupported_overseas_catalyst")
    elif PROBABILITY_PATTERN.search(summary) and not calibrated:
        summary = ""
        reasons.append("unsupported_probability")
    elif not _numbers_supported(summary, allowed_numbers):
        summary = ""
        reasons.append("unsupported_number")
    elif any(date not in evidence_text for date in DATE_PATTERN.findall(summary)):
        summary = ""
        reasons.append("unsupported_date")
    elif contains_banned_words(summary):
        summary = ""
        reasons.append("trading_language")
    result["summary"] = summary

    for key in ("watch_points", "data_gaps", "data_caveats"):
        kept_text: list[str] = []
        for raw in result.get(key) or []:
            text = str(raw or "").strip()
            if not text:
                continue
            if key == "data_gaps" and (
                (realtime_available and any(token in text for token in ("盘中实时", "实时行情", "盘中数据")))
                or (capital_available and any(token in text for token in ("资金流向", "主力净流", "资金数据")))
            ):
                reasons.append("contradictory_data_gap")
                continue
            if not _numbers_supported(text, allowed_numbers):
                reasons.append("unsupported_number")
                continue
            if contains_banned_words(text):
                reasons.append("trading_language")
                continue
            kept_text.append(text)
        result[key] = kept_text

    if result.get("additional_tool_requests"):
        result["additional_tool_requests"] = []
        reasons.append("unconsumed_tool_request")
    else:
        result["additional_tool_requests"] = []

    result["verification_reasons"] = list(dict.fromkeys(reason for reason in reasons if reason))
    result["verification_action"] = "rewrite" if result["verification_reasons"] else "allow"
    return result
