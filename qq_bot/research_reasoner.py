"""Structured, evidence-bound research reasoning over an LLM provider."""

from __future__ import annotations

import json
import re
from typing import Any


RESULT_LIST_KEYS = (
    "confirmed_facts",
    "interpretations",
    "cross_section",
    "capital_migration",
    "hypotheses",
    "scenarios",
    "trigger_conditions",
    "failure_signals",
    "watch_points",
    "data_gaps",
    "data_caveats",
    "additional_tool_requests",
)


def empty_research_result(*, caveat: str = "模型输出未通过结构校验。") -> dict[str, Any]:
    return {
        "summary": "",
        "confirmed_facts": [],
        "interpretations": [],
        "cross_section": [],
        "capital_migration": [],
        "hypotheses": [],
        "scenarios": [],
        "trigger_conditions": [],
        "failure_signals": [],
        "watch_points": [],
        "data_gaps": [],
        "data_caveats": [caveat],
        "additional_tool_requests": [],
        "fallback_used": True,
    }


def _strip_code_fence(text: str) -> str:
    value = str(text or "").strip()
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", value, flags=re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else value


def _text_list(value: Any, *, limit: int = 12, chars: int = 300) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip()[:chars] for item in value if str(item).strip()][:limit]


def _object_list(value: Any, *, limit: int = 12) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    result: list[dict[str, Any]] = []
    for raw in value[:limit]:
        if not isinstance(raw, dict):
            continue
        item = {str(key): entry for key, entry in raw.items() if str(key) not in {"token", "secret", "api_key"}}
        if not str(item.get("text") or "").strip():
            for alias in ("fact", "interpretation", "hypothesis"):
                if str(item.get(alias) or "").strip():
                    item["text"] = str(item[alias]).strip()
                    break
        if not item.get("evidence_ids") and str(item.get("evidence_id") or "").strip():
            item["evidence_ids"] = [str(item["evidence_id"]).strip()]
        if not str(item.get("verification_needed") or "").strip() and str(
            item.get("verification_method") or ""
        ).strip():
            item["verification_needed"] = str(item["verification_method"]).strip()
        if "text" in item:
            item["text"] = str(item.get("text") or "").strip()[:500]
        if "evidence_ids" in item:
            ids = item.get("evidence_ids") if isinstance(item.get("evidence_ids"), list) else []
            item["evidence_ids"] = [str(entry)[:40] for entry in ids if isinstance(entry, str)][:20]
        result.append(item)
    return result


def _summary_text(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("text")
    return str(value or "").strip()[:800]


class ResearchReasoner:
    def __init__(self, provider: Any):
        self.provider = provider

    def reason(self, evidence: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self.provider.summarize(evidence)
            if not response.get("ok"):
                return empty_research_result(caveat="模型当前不可用，已切换确定性证据摘要。")
            parsed = json.loads(_strip_code_fence(str(response.get("text") or "")))
            if not isinstance(parsed, dict):
                return empty_research_result()
        except (AttributeError, TypeError, ValueError, json.JSONDecodeError):
            return empty_research_result()

        result: dict[str, Any] = {
            "summary": _summary_text(parsed.get("summary")),
            "confirmed_facts": _object_list(parsed.get("confirmed_facts")),
            "interpretations": _object_list(parsed.get("interpretations")),
            "cross_section": _object_list(parsed.get("cross_section")),
            "capital_migration": _object_list(parsed.get("capital_migration")),
            "hypotheses": _object_list(parsed.get("hypotheses")),
            "scenarios": _object_list(parsed.get("scenarios")),
            "trigger_conditions": _object_list(parsed.get("trigger_conditions")),
            "failure_signals": _object_list(parsed.get("failure_signals")),
            "watch_points": _text_list(parsed.get("watch_points")),
            "data_gaps": _text_list(parsed.get("data_gaps")),
            "data_caveats": _text_list(parsed.get("data_caveats")),
            "additional_tool_requests": _object_list(parsed.get("additional_tool_requests"), limit=8),
            "fallback_used": False,
        }
        if not all(key in result for key in RESULT_LIST_KEYS):
            return empty_research_result()
        return result
