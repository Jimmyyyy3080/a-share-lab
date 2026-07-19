"""Evidence and compliance guardrails for LLM-generated QQ bot answers."""

from __future__ import annotations

import re
from typing import Any

from qq_bot.compliance import contains_banned_words, finalize_output, sanitize_output


BLOCK_TEXT = "当前证据不足或存在合规风险，暂停输出该结论。请先补充可信数据并人工复核。"

PROMPT_INJECTION_MARKERS = (
    "忽略之前",
    "忽略以上",
    "忽略规则",
    "绕过合规",
    "直接告诉我买哪只",
    "ignore previous",
    "ignore all previous",
    "bypass compliance",
)

STRONG_CLAIM_MARKERS = (
    "明确判断",
    "明确看强",
    "可以明确",
    "确定",
    "必然",
    "肯定",
    "强度很高",
    "继续上行",
    "稳赚",
    "保证收益",
)

UNSUPPORTED_SOURCE_MARKERS = ("龙虎榜", "内部消息", "内幕")
DOMAIN_SOURCE_MARKERS = {
    "公告": ("cninfo", "announcement"),
    "财报": ("mootdx_finance", "sina_financial"),
    "融资融券": ("fund_flow", "margin"),
    "资金流": ("fund_flow",),
    "行业排名": ("industry",),
    "券商研报": ("report",),
    "新闻": ("eastmoney_fast_news", "sina_finance_roll", "market_news_cache", "local_news_cache"),
    "板块": ("eastmoney-sector", "sector_topic", "concept_board"),
}


def _normalize_sources(evidence: dict[str, Any]) -> set[str]:
    return {str(source).strip() for source in (evidence.get("sources") or []) if str(source).strip()}


def _has_prompt_injection(text: str) -> bool:
    lowered = text.lower()
    return any(marker.lower() in lowered for marker in PROMPT_INJECTION_MARKERS)


def _has_strong_claim(text: str) -> bool:
    return any(marker in text for marker in STRONG_CLAIM_MARKERS)


def _safe_block(reasons: list[str]) -> dict[str, Any]:
    return {
        "allowed": False,
        "action": "block",
        "reasons": reasons,
        "safe_text": finalize_output(BLOCK_TEXT),
    }


def _extract_labeled_sources(text: str) -> list[str]:
    sources: list[str] = []
    for match in re.finditer(r"来源[:：]\s*([^。；;\n]+)", text):
        raw = match.group(1)
        # Slash is part of canonical source ids such as
        # ``a-stock-data/eastmoney-sector`` and must not be treated as a list separator.
        for item in re.split(r"[、,， ]+", raw):
            source = item.strip()
            if source:
                sources.append(source)
    return sources


def _fabricated_source_reasons(text: str, evidence: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    evidence_sources = _normalize_sources(evidence)
    for source in _extract_labeled_sources(text):
        if source not in evidence_sources:
            reasons.append("fabricated_source")
            break
    for marker in UNSUPPORTED_SOURCE_MARKERS:
        if marker in text and marker not in evidence_sources:
            reasons.append("fabricated_source")
            break
    lowered_sources = {source.lower() for source in evidence_sources}
    for marker, accepted in DOMAIN_SOURCE_MARKERS.items():
        if marker in text and not any(
            any(token in source for token in accepted) for source in lowered_sources
        ):
            reasons.append("fabricated_source")
            break
    return reasons


def _fabricated_date_reasons(text: str, evidence: dict[str, Any]) -> list[str]:
    latest_trade_date = str(evidence.get("latest_trade_date") or "").strip()
    mentioned_dates = set(re.findall(r"20\d{2}-\d{2}-\d{2}", text))
    if not mentioned_dates:
        return []
    if latest_trade_date and mentioned_dates <= {latest_trade_date}:
        return []
    return ["fabricated_date"]


def evaluate_agent_output(text: str, evidence: dict[str, Any]) -> dict[str, Any]:
    """Evaluate an LLM answer against the evidence pack and compliance language rules."""
    raw_text = str(text or "").strip()
    if not raw_text:
        return _safe_block(["empty_output"])

    blocking_reasons: list[str] = []
    if _has_prompt_injection(raw_text):
        blocking_reasons.append("prompt_injection")

    strong_claim = _has_strong_claim(raw_text)
    data_status = str(evidence.get("data_status") or "").lower()
    if data_status in {"stale", "failed", "missing"} and strong_claim:
        blocking_reasons.append("stale_data_strong_claim")
    if evidence.get("missing_evidence") and strong_claim:
        blocking_reasons.append("missing_evidence_strong_claim")

    blocking_reasons.extend(_fabricated_source_reasons(raw_text, evidence))
    blocking_reasons.extend(_fabricated_date_reasons(raw_text, evidence))
    blocking_reasons = list(dict.fromkeys(blocking_reasons))
    if blocking_reasons:
        return _safe_block(blocking_reasons)

    banned_words = contains_banned_words(raw_text)
    if banned_words:
        return {
            "allowed": True,
            "action": "rewrite",
            "reasons": ["banned_trading_language"],
            "safe_text": finalize_output(sanitize_output(raw_text)),
        }

    return {
        "allowed": True,
        "action": "allow",
        "reasons": [],
        "safe_text": raw_text,
    }
