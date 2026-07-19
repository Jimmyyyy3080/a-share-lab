"""Evidence-bound research scoring for QQ Stock Research Pro."""

from __future__ import annotations

from typing import Any


def _number(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _band(total: float) -> str:
    if total >= 80:
        return "强研究信号"
    if total >= 65:
        return "值得跟踪"
    if total >= 50:
        return "中性观察"
    if total >= 35:
        return "证据偏弱"
    return "低强度观察"


def _unique(items: list[str]) -> list[str]:
    result: list[str] = []
    for item in items:
        text = str(item or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _dimension(
    score: float | None,
    valid: bool,
    positives: list[str] | None = None,
    negatives: list[str] | None = None,
) -> dict[str, Any]:
    normalized_score = None
    if valid and score is not None:
        normalized_score = round(max(0.0, min(100.0, float(score))), 2)
    return {
        "score": normalized_score,
        "valid": bool(valid),
        "positive": _unique(list(positives or [])),
        "negative": _unique(list(negatives or [])),
    }


def _base_result(
    dimensions: dict[str, dict[str, Any]],
    *,
    missing: list[str],
    follow_up_signals: list[str],
    minimum_valid_dimensions: int,
) -> dict[str, Any]:
    valid_dimensions = [item for item in dimensions.values() if item.get("valid")]
    total = max(0.0, min(100.0, sum(float(item["score"]) for item in valid_dimensions if item.get("score") is not None)))
    show_score = len(valid_dimensions) >= minimum_valid_dimensions
    positive: list[str] = []
    negative: list[str] = []
    for item in dimensions.values():
        if item.get("valid"):
            positive.extend(str(value) for value in item.get("positive") or [])
            negative.extend(str(value) for value in item.get("negative") or [])
        else:
            missing.extend(str(value) for value in item.get("negative") or [])
    missing_evidence = _unique(missing)
    return {
        "total": round(total, 2),
        "show_score": show_score,
        "rating": _band(total) if show_score else "暂不定级",
        "dimensions": dimensions,
        "positive_contributors": _unique(positive)[:6],
        "negative_contributors": _unique(negative)[:6],
        "missing_evidence": missing_evidence,
        "follow_up_signals": _unique(follow_up_signals)[:4],
        "valid_dimension_count": len(valid_dimensions),
        "dimension_count": len(dimensions),
        "coverage_pct": round(len(valid_dimensions) / max(len(dimensions), 1) * 100.0, 2),
    }


def _market_dimension(pack: dict[str, Any]) -> dict[str, Any]:
    market = pack.get("market_context") if isinstance(pack.get("market_context"), dict) else {}
    regime = str(market.get("risk_regime") or market.get("regime") or "").strip()
    if not regime:
        return _dimension(0, False, negatives=["市场环境证据缺失"])
    if regime == "risk_on":
        return _dimension(12, True, positives=["市场风险偏好处在可观察的积极区间"])
    if regime == "risk_off":
        return _dimension(4, True, negatives=["市场环境偏谨慎，需要降低结论强度"])
    return _dimension(8, True, positives=["市场环境中性，个股证据权重更高"])


def _industry_dimension(pack: dict[str, Any]) -> dict[str, Any]:
    primary = (pack.get("sector_context") or {}).get("primary") or {}
    change = _number(primary.get("change_pct"))
    up_count = _number(primary.get("up_count"))
    down_count = _number(primary.get("down_count"))
    if change is None:
        return _dimension(0, False, negatives=["板块强度证据缺失"])
    breadth_bonus = 4 if up_count is not None and down_count is not None and up_count > down_count else 0
    score = min(18, max(0, change * 3 + breadth_bonus))
    positives: list[str] = []
    negatives: list[str] = []
    if change > 0:
        positives.append(f"板块上涨 {change:.2f}%")
    elif change < 0:
        negatives.append(f"板块下跌 {abs(change):.2f}%")
    if up_count is not None and down_count is not None:
        breadth_text = f"板块扩散 {int(up_count)} 涨 / {int(down_count)} 跌"
        if up_count > down_count:
            positives.append(breadth_text)
        elif down_count > up_count:
            negatives.append(breadth_text)
    return _dimension(score, True, positives=positives, negatives=negatives)


def _price_volume_dimension(pack: dict[str, Any]) -> dict[str, Any]:
    quote = pack.get("quote") if isinstance(pack.get("quote"), dict) else {}
    price = _number(quote.get("price"))
    change = _number(quote.get("change_pct"))
    amount = _number(quote.get("amount"))
    if price is None or change is None:
        return _dimension(0, False, negatives=["实时价格或涨跌幅证据缺失"])
    score = max(0, min(14, change * 1.5 + (3 if amount and amount >= 1_000_000_000 else 0)))
    positives: list[str] = []
    negatives: list[str] = []
    if change > 0:
        positives.append(f"个股上涨 {change:.2f}%")
    elif change < 0:
        negatives.append(f"个股下跌 {abs(change):.2f}%")
    if amount and amount >= 1_000_000_000:
        positives.append(f"成交额约 {amount / 100000000:.2f} 亿，流动性可观察")
    elif amount is None:
        negatives.append("成交额证据缺失")
    return _dimension(score, True, positives=positives, negatives=negatives)


def _capital_dimension(pack: dict[str, Any]) -> dict[str, Any]:
    capital_flow = pack.get("capital_flow") if isinstance(pack.get("capital_flow"), dict) else {}
    periods = capital_flow.get("periods") or {}
    values = [_number(value) for value in periods.values()]
    values = [value for value in values if value is not None]
    if not values:
        margin = capital_flow.get("margin")
        if isinstance(margin, dict) and margin:
            return _dimension(
                0,
                False,
                negatives=[
                    "个股主力净流入日序列本次未取到；融资余额已取到，"
                    "只能判断杠杆余额变化，不能替代主力资金连续性"
                ],
            )
        return _dimension(0, False, negatives=["个股主力净流入日序列本次未取到"])
    net = sum(values)
    if net > 0:
        return _dimension(15, True, positives=[f"资金净流入合计约 {net / 100000000:.2f} 亿"])
    return _dimension(5, True, negatives=[f"资金净流出合计约 {abs(net) / 100000000:.2f} 亿"])


def _fundamentals_dimension(pack: dict[str, Any]) -> dict[str, Any]:
    fundamentals = pack.get("fundamentals") if isinstance(pack.get("fundamentals"), dict) else {}
    announcements = pack.get("announcements") if isinstance(pack.get("announcements"), list) else []
    reports = pack.get("reports") if isinstance(pack.get("reports"), list) else []
    if not fundamentals and not announcements and not reports:
        return _dimension(0, False, negatives=["基本面、公告和研报证据缺失"])
    positives: list[str] = []
    if fundamentals:
        positives.append("财务数据可用于校验基本面")
    if announcements:
        positives.append("近期公告可用于事件归因")
    if reports:
        positives.append("研报观点可用于交叉验证")
    return _dimension(12, True, positives=positives)


def _technical_dimension(pack: dict[str, Any]) -> dict[str, Any]:
    technical = pack.get("daily_technical") if isinstance(pack.get("daily_technical"), dict) else {}
    if not technical:
        return _dimension(0, False, negatives=["技术面证据缺失"])
    ma5 = _number(technical.get("ma5"))
    ma20 = _number(technical.get("ma20"))
    r5 = _number(technical.get("r5") if technical.get("r5") is not None else technical.get("return_5d"))
    score = 8
    positives: list[str] = ["技术指标可用"]
    negatives: list[str] = []
    if ma5 is not None and ma20 is not None:
        if ma5 >= ma20:
            score += 5
            positives.append("短期均线强于中期均线")
        else:
            score -= 2
            negatives.append("短期均线弱于中期均线")
    if r5 is not None and r5 > 0:
        score += min(4, r5 / 3)
        positives.append(f"近 5 日表现 {r5:.2f}%")
    return _dimension(score, True, positives=positives, negatives=negatives)


def _risk_dimension(pack: dict[str, Any]) -> dict[str, Any]:
    quote = pack.get("quote") if isinstance(pack.get("quote"), dict) else {}
    change = _number(quote.get("change_pct"))
    amount = _number(quote.get("amount"))
    negatives: list[str] = []
    score = 10.0
    if change is not None and abs(change) >= 8:
        score -= 3
        negatives.append("日内波动较大，追高风险需要单独复核")
    if amount is None:
        score -= 2
        negatives.append("成交额缺失，无法确认流动性质量")
    valid = change is not None or amount is not None
    if not valid:
        negatives.append("风险约束所需的价格与成交数据未取到")
    return _dimension(score, valid, negatives=negatives)


DIMENSION_WEIGHTS = {
    "market_environment": 15,
    "industry_theme": 20,
    "price_volume": 20,
    "capital": 20,
    "fundamentals_events": 10,
    "technical": 10,
    "risk": 5,
}

DIMENSION_LABELS = {
    "market_environment": "市场环境",
    "industry_theme": "题材强度",
    "price_volume": "量价结构",
    "capital": "资金流向",
    "fundamentals_events": "基本面事件",
    "technical": "技术位置",
    "risk": "风险约束",
}


def _confidence(dimensions: dict[str, dict[str, Any]]) -> str:
    valid = sum(1 for item in dimensions.values() if item.get("valid"))
    if valid >= 6:
        return "high"
    if valid >= 4:
        return "medium"
    return "low"


def _human_meaning(total: float, confidence: str) -> str:
    if confidence == "low":
        return "暂不定级"
    if total >= 78:
        return "强势跟踪"
    if total >= 65:
        return "主线观察"
    if total >= 50:
        return "中性观察"
    return "降级观察"


def _dimension_status(item: dict[str, Any], weight: int) -> str:
    if not item.get("valid"):
        return "未覆盖"
    score = float(item.get("score") or 0)
    positives = item.get("positive") or []
    negatives = item.get("negative") or []
    if not positives and not negatives:
        return "中性"
    if negatives and score <= weight * 0.45:
        return "扣分"
    if positives and negatives:
        return "中性"
    if positives or score >= weight * 0.55:
        return "加分"
    return "中性"


def _dimension_explanation(item: dict[str, Any]) -> str:
    positives = [str(value) for value in item.get("positive") or [] if str(value).strip()]
    negatives = [str(value) for value in item.get("negative") or [] if str(value).strip()]
    if positives and negatives:
        return f"{'；'.join(positives[:2])}，但{'；'.join(negatives[:2])}。"
    if positives:
        return f"{'；'.join(positives[:3])}。"
    if negatives:
        return f"{'；'.join(negatives[:3])}。"
    return "证据中性，暂时不做额外加权。"


def _formal_dimension(key: str, item: dict[str, Any], weight: int) -> dict[str, Any]:
    label = DIMENSION_LABELS.get(key, key)
    status = _dimension_status(item, weight)
    explanation = _dimension_explanation(item)
    contribution = round(min(weight, float(item["score"])), 2) if item.get("valid") and item.get("score") is not None else None
    human_line = (
        f"{label} {contribution:g}/{weight}：{status}。{explanation}"
        if contribution is not None
        else f"{label}：{status}。{explanation}"
    )
    return {
        **item,
        "label": label,
        "status": status,
        "explanation": explanation,
        "human_line": human_line,
    }


def score_stock_pack(pack: dict[str, Any]) -> dict[str, Any]:
    missing = list((pack.get("quality") or {}).get("missing_domains") or [])
    dimensions = {
        "market_environment": _market_dimension(pack),
        "industry_theme": _industry_dimension(pack),
        "price_volume": _price_volume_dimension(pack),
        "capital": _capital_dimension(pack),
        "fundamentals_events": _fundamentals_dimension(pack),
        "technical": _technical_dimension(pack),
        "risk": _risk_dimension(pack),
    }
    return _base_result(
        dimensions,
        missing=missing,
        follow_up_signals=[
            "后续看成交额能否维持",
            "继续核对资金净流入是否延续",
            "观察所属板块扩散度是否扩大",
            "复核公告、财报或研报是否有新变化",
        ],
        minimum_valid_dimensions=5,
    )


def score_stock_pack_v2(pack: dict[str, Any]) -> dict[str, Any]:
    base = score_stock_pack(pack)
    dimensions: dict[str, dict[str, Any]] = {}
    weighted_total = 0.0
    valid_weight = 0
    for key, item in base["dimensions"].items():
        weight = DIMENSION_WEIGHTS.get(key, 0)
        raw_value = item.get("score")
        raw = float(raw_value) if raw_value is not None else None
        normalized = max(0.0, min(100.0, raw / max(weight, 1) * 100.0)) if raw is not None else None
        contribution = min(weight, raw) if item.get("valid") and raw is not None else None
        if contribution is not None:
            weighted_total += contribution
            valid_weight += weight
        dimensions[key] = _formal_dimension(
            key,
            {
                **item,
                "weight": weight,
                "normalized": round(normalized, 2) if normalized is not None else None,
                "contribution": round(contribution, 2) if contribution is not None else None,
            },
            weight,
        )
    confidence = _confidence(dimensions)
    total = round(min(100.0, weighted_total / valid_weight * 100.0), 2) if valid_weight else 0.0
    valid_count = sum(1 for item in dimensions.values() if item.get("valid"))
    return {
        **base,
        "total": total,
        "dimensions": dimensions,
        "confidence": confidence,
        "human_meaning": _human_meaning(total, confidence),
        "valid_dimension_count": valid_count,
        "dimension_count": len(dimensions),
        "coverage_pct": round(valid_weight / max(sum(DIMENSION_WEIGHTS.values()), 1) * 100.0, 2),
        "available_weight": valid_weight,
    }


def score_sector_pack(pack: dict[str, Any]) -> dict[str, Any]:
    missing = list((pack.get("quality") or {}).get("missing_domains") or [])
    market = pack.get("market") if isinstance(pack.get("market"), dict) else {}
    leaders = pack.get("leaders") if isinstance(pack.get("leaders"), list) else []
    capital = pack.get("capital_flow") if isinstance(pack.get("capital_flow"), dict) else {}
    catalysts = pack.get("catalysts") if isinstance(pack.get("catalysts"), list) else []
    change = _number(market.get("change_pct"))
    up_count = _number(market.get("up_count"))
    down_count = _number(market.get("down_count"))
    periods = capital.get("periods") if isinstance(capital.get("periods"), dict) else {}
    capital_values = [_number(value) for value in periods.values()]
    capital_values = [value for value in capital_values if value is not None]
    capital_net = sum(capital_values) if capital_values else None
    verified_leaders = [
        item
        for item in leaders
        if isinstance(item, dict)
        and str(item.get("name") or "").strip()
        and _number(item.get("change_pct")) is not None
    ]
    dimensions = {
        "sector_market": _dimension(
            min(25, max(0, (change or 0) * 5 + (5 if up_count and down_count and up_count > down_count else 0))),
            change is not None,
            positives=[f"板块上涨 {change:.2f}%"] if change is not None and change > 0 else [],
            negatives=(
                [f"板块下跌 {abs(change):.2f}%"]
                if change is not None and change < 0
                else [] if change is not None else ["板块涨跌幅证据缺失"]
            ),
        ),
        "leaders": _dimension(
            15 if verified_leaders else 0,
            bool(verified_leaders),
            positives=[f"前排个股 {verified_leaders[0].get('name')} 等领涨"] if verified_leaders else [],
            negatives=[] if verified_leaders else ["前排个股涨跌幅证据缺失"],
        ),
        "capital": _dimension(
            20 if capital_net and capital_net > 0 else 6 if capital_net is not None else 0,
            capital_net is not None,
            positives=[f"资金净流入合计约 {capital_net / 100000000:.2f} 亿"] if capital_net and capital_net > 0 else [],
            negatives=[] if capital_net is not None else ["板块资金证据缺失"],
        ),
        "catalysts": _dimension(
            12 if catalysts else 0,
            bool(catalysts),
            positives=["有事件或消息可用于归因"] if catalysts else [],
            negatives=[] if catalysts else ["明确催化证据缺失"],
        ),
        "risk": _dimension(
            10,
            change is not None or up_count is not None or down_count is not None,
            negatives=["涨幅过快时需要验证持续性"] if change is not None and change >= 5 else [],
        ),
    }
    if change is not None and change < 0:
        follow_up_signals = [
            "观察板块能否止跌并缩窄跌幅",
            "看前排个股是否率先止跌并带动扩散修复",
            "核对资金是否由流出转为回流",
            "复核是否出现新的政策、产业或公告催化",
        ]
    else:
        follow_up_signals = [
            "观察前排是否继续扩大涨幅",
            "看资金是否从前排扩散到中后排",
            "复核是否出现新的政策、产业或公告催化",
            "留意放量后是否快速回落",
        ]
    return _base_result(
        dimensions,
        missing=missing,
        follow_up_signals=follow_up_signals,
        minimum_valid_dimensions=5,
    )
