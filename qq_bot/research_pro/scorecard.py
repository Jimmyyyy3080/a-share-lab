"""Formal scorecard model for Research Pro."""

from __future__ import annotations

from typing import Any


DIMENSION_MAP = {
    "market": ("market_environment", "市场", 15),
    "theme": ("industry_theme", "题材", 20),
    "price_volume": ("price_volume", "量价", 20),
    "capital_continuity": ("capital", "资金连续性", 20),
    "fundamentals_events": ("fundamentals_events", "基本面事件", 10),
    "technical": ("technical", "技术", 10),
    "risk": ("risk", "风险", 5),
}

GRADE_LABELS = {
    "strong_tracking": "强势跟踪",
    "mainline_watch": "主线观察",
    "neutral_watch": "中性观察",
    "weak_evidence": "证据偏弱",
    "insufficient": "暂不定级",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _grade(total: float, valid_count: int) -> str:
    if valid_count < 4:
        return "insufficient"
    if total >= 80:
        return "strong_tracking"
    if total >= 65:
        return "mainline_watch"
    if total >= 50:
        return "neutral_watch"
    if total >= 35:
        return "weak_evidence"
    return "insufficient"


def _confidence(valid: bool, missing: list[str], base_confidence: str = "") -> str:
    if not valid:
        return "low"
    if base_confidence in {"high", "medium", "low"}:
        return base_confidence
    return "medium" if missing else "high"


def _catalyst_summaries(pack: dict[str, Any]) -> list[str]:
    catalyst_pack = pack.get("catalyst_pack") if isinstance(pack.get("catalyst_pack"), dict) else {}
    items = catalyst_pack.get("items") if isinstance(catalyst_pack.get("items"), list) else []
    return [
        _text(item.get("summary"))
        for item in items[:3]
        if isinstance(item, dict) and _text(item.get("summary")) and item.get("evidence_status") == "verified"
    ]


def _capital_explanation(pack: dict[str, Any]) -> tuple[str, str]:
    timeline = pack.get("capital_timeline") if isinstance(pack.get("capital_timeline"), dict) else {}
    continuity = timeline.get("continuity") if isinstance(timeline.get("continuity"), dict) else {}
    explanation = _text(continuity.get("explanation"))
    confidence = _text(timeline.get("confidence") or continuity.get("confidence"))
    return explanation, confidence


def _dimension(
    pack: dict[str, Any],
    score_v2: dict[str, Any],
    public_key: str,
    source_key: str,
    label: str,
    weight: int,
) -> dict[str, Any]:
    source_dimensions = score_v2.get("dimensions") if isinstance(score_v2.get("dimensions"), dict) else {}
    source = source_dimensions.get(source_key) if isinstance(source_dimensions.get(source_key), dict) else {}
    valid = bool(source.get("valid", source))
    score = source.get("contribution")
    if score is None:
        score = source.get("score", 0)
    try:
        score_value = round(min(float(weight), max(0.0, float(score))), 2) if valid and score is not None else None
    except (TypeError, ValueError):
        score_value = None
    positive = [_text(value) for value in source.get("positive") or [] if _text(value)]
    negative = [_text(value) for value in source.get("negative") or [] if _text(value)]
    missing: list[str] = [] if valid else [f"{label}证据缺失"]
    explanation = _text(source.get("explanation") or "")
    status = _text(source.get("status") or ("加分" if positive else "未覆盖" if not valid else "中性"))

    if public_key == "capital_continuity":
        capital_explanation, capital_confidence = _capital_explanation(pack)
        if capital_explanation:
            explanation = capital_explanation
            if "净流入" in capital_explanation:
                positive.append(capital_explanation)
            elif "流出" in capital_explanation:
                negative.append(capital_explanation)
            base_confidence = capital_confidence
        else:
            missing.append("缺少多日资金时间线")
            base_confidence = ""
    elif public_key == "theme":
        conviction = pack.get("catalyst_conviction") if isinstance(pack.get("catalyst_conviction"), dict) else {}
        conviction_summary = _text(conviction.get("summary"))
        if conviction_summary and conviction.get("level") != "none":
            explanation = conviction_summary
            verified = conviction.get("verified_drivers") if isinstance(conviction.get("verified_drivers"), list) else []
            positive.extend(
                _text(item.get("summary") or item.get("label"))
                for item in verified[:3]
                if isinstance(item, dict) and _text(item.get("summary") or item.get("label"))
            )
            if not positive:
                positive.append(conviction_summary)
            base_confidence = _text(conviction.get("confidence") or "medium")
        else:
            catalysts = _catalyst_summaries(pack)
            if catalysts:
                explanation = "；".join(catalysts[:2])
                positive.extend(catalysts[:2])
                base_confidence = "high"
            else:
                missing.append("缺少已验证催化证据")
                base_confidence = ""
    else:
        base_confidence = ""

    if not explanation:
        if positive:
            explanation = "；".join(positive[:2])
        elif negative:
            explanation = "；".join(negative[:2])
        else:
            explanation = f"{label}维度暂未形成明确加减分。"
    return {
        "label": label,
        "weight": weight,
        "score": score_value,
        "valid": valid,
        "status": status,
        "positive": positive[:4],
        "negative": negative[:4],
        "missing": missing[:4],
        "confidence": _confidence(valid, missing, base_confidence),
        "explanation": explanation,
    }


def build_formal_scorecard(pack: dict[str, Any], score_v2: dict[str, Any]) -> dict[str, Any]:
    dimensions = {
        public_key: _dimension(pack, score_v2, public_key, source_key, label, weight)
        for public_key, (source_key, label, weight) in DIMENSION_MAP.items()
    }
    raw_total = round(sum(float(item["score"]) for item in dimensions.values() if item.get("score") is not None), 2)
    available_weight = sum(
        float(item.get("weight") or 0)
        for item in dimensions.values()
        if item.get("score") is not None
    )
    total_weight = sum(weight for _, _, weight in DIMENSION_MAP.values())
    total = round(raw_total / available_weight * 100.0, 2) if available_weight else 0.0
    valid_count = sum(1 for item in dimensions.values() if item.get("valid"))
    grade = _grade(total, valid_count)
    missing_domains = list((pack.get("quality") or {}).get("missing_domains") or [])
    major_drivers: list[str] = []
    major_risks: list[str] = []
    for item in dimensions.values():
        if item.get("positive") and item.get("score") is not None and float(item["score"]) >= float(item.get("weight") or 0) * 0.5:
            major_drivers.extend(str(value) for value in item.get("positive") or [])
        major_risks.extend(str(value) for value in item.get("negative") or [])
        major_risks.extend(str(value) for value in item.get("missing") or [])
    confidence = "high" if sum(1 for item in dimensions.values() if item.get("confidence") == "high") >= 4 else "medium"
    if grade == "insufficient":
        confidence = "low"
    return {
        "dimensions": dimensions,
        "total": total,
        "raw_total": raw_total,
        "available_weight": available_weight,
        "coverage_pct": round(available_weight / total_weight * 100.0, 2) if total_weight else 0.0,
        "valid_dimension_count": valid_count,
        "dimension_count": len(dimensions),
        "grade": grade,
        "grade_label": GRADE_LABELS[grade],
        "major_drivers": list(dict.fromkeys(major_drivers))[:6],
        "major_risks": list(dict.fromkeys(major_risks))[:6],
        "missing_domains": missing_domains,
        "confidence": confidence,
    }
