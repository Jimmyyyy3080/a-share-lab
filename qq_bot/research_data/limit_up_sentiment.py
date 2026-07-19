"""Normalized limit-up sentiment evidence from Eastmoney and Hexin recipes."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from qq_bot.research_data.base import DomainEvidence
from qq_bot.research_data.strong_stocks import HEADERS, STRONG_STOCKS_URL, normalize_strong_stocks


LIMIT_UP_URL = "https://push2ex.eastmoney.com/getTopicZTPool"
OPEN_BOARD_URL = "https://push2ex.eastmoney.com/getTopicZBPool"
LIMIT_DOWN_URL = "https://push2ex.eastmoney.com/getTopicDTPool"
PREVIOUS_LIMIT_UP_URL = "https://push2ex.eastmoney.com/getYesterdayZTPool"

_POOL_ENDPOINTS = (
    ("limit_up", LIMIT_UP_URL, "10000", "fbt:asc"),
    ("open_board", OPEN_BOARD_URL, "5000", "fbt:asc"),
    ("limit_down", LIMIT_DOWN_URL, "10000", "fund:asc"),
    ("previous_limit_up", PREVIOUS_LIMIT_UP_URL, "5000", "zs:desc"),
)


def _number(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _integer(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def _trade_date(value: str) -> str:
    text = str(value or "").strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return text if len(text) == 10 else date.today().isoformat()


def _extract_pool(payload: Any) -> tuple[list[dict[str, Any]], bool]:
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or "pool" not in data:
        return [], False
    pool = data.get("pool")
    if pool is None:
        return [], True
    if not isinstance(pool, list):
        return [], False
    return [dict(item) for item in pool if isinstance(item, dict)], True


def _split_concepts(reason: str) -> list[str]:
    values = [part.strip() for part in str(reason or "").replace("；", "+").split("+")]
    return list(dict.fromkeys(value for value in values if value))[:8]


def normalize_pool_record(
    item: dict[str, Any],
    *,
    pool_type: str,
    trade_date: str,
    reason_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    reason_data = reason_row or {}
    raw_price = _number(item.get("p") if item.get("p") is not None else item.get("price"))
    price = raw_price / 1000.0 if abs(raw_price) >= 1000 else raw_price
    reason = str(reason_data.get("reason") or item.get("reason") or "").strip()
    industry = str(item.get("hybk") or item.get("industry") or "").strip()
    concepts = _split_concepts(reason)
    return {
        "record_type": "limit_up_sentiment",
        "pool_type": pool_type,
        "code": str(item.get("c") or item.get("code") or "").zfill(6),
        "name": str(item.get("n") or item.get("name") or reason_data.get("name") or "").strip(),
        "date": trade_date,
        "price": round(price, 4),
        "change_pct": _number(item.get("zdp") if item.get("zdp") is not None else reason_data.get("change_pct")),
        "amount_yuan": _number(item.get("amount") if item.get("amount") is not None else reason_data.get("amount_yuan")),
        "seal_amount_yuan": _number(item.get("fund") or item.get("seal_amount_yuan")),
        "turnover_pct": _number(item.get("hs") if item.get("hs") is not None else reason_data.get("turnover_pct")),
        "board_count": _integer(item.get("lbc") or item.get("ylbc") or item.get("board_count")),
        "open_board_count": _integer(item.get("zbc") or item.get("open_board_count")),
        "industry": industry,
        "reason": reason,
        "concepts": concepts,
        "source": "eastmoney_zt_pool+hexin_hot_reason" if reason else "eastmoney_zt_pool",
    }


def build_limit_up_sentiment_metrics(
    records: list[dict[str, Any]],
    *,
    available_pools: set[str],
    reasons_available: bool,
) -> dict[str, Any]:
    pools: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        pools[str(record.get("pool_type") or "")].append(record)
    limit_up = pools["limit_up"]
    open_board = pools["open_board"]
    limit_down = pools["limit_down"]
    previous = pools["previous_limit_up"]
    attempts = len(limit_up) + len(open_board)
    open_rate = (len(open_board) / attempts * 100.0) if attempts else 0.0
    current_codes = {str(item.get("code") or "") for item in limit_up}
    promoted = sum(str(item.get("code") or "") in current_codes for item in previous)
    promotion_rate = (promoted / len(previous) * 100.0) if previous else 0.0

    theme_stats: dict[str, dict[str, float]] = defaultdict(
        lambda: {"count": 0.0, "boards": 0.0, "amount": 0.0, "industry_count": 0.0}
    )
    for item in limit_up:
        themes = list(item.get("concepts") or [])
        industry = str(item.get("industry") or "").strip()
        if industry and industry not in themes:
            themes.append(industry)
        for theme in dict.fromkeys(themes):
            if not theme:
                continue
            stats = theme_stats[theme]
            stats["count"] += 1
            stats["boards"] += max(1, _integer(item.get("board_count")))
            stats["amount"] += _number(item.get("amount_yuan"))
            if theme == industry:
                stats["industry_count"] += 1
    leading_themes = [
        {"theme": theme, "count": int(values["count"]), "board_count": int(values["boards"])}
        for theme, values in sorted(
            theme_stats.items(),
            key=lambda pair: (
                -pair[1]["count"],
                -pair[1]["boards"],
                -pair[1]["industry_count"],
                -pair[1]["amount"],
                pair[0],
            ),
        )[:8]
    ]
    leading_stocks = sorted(
        limit_up,
        key=lambda item: (
            -_integer(item.get("board_count")),
            -_number(item.get("seal_amount_yuan")),
            -_number(item.get("amount_yuan")),
            str(item.get("code") or ""),
        ),
    )[:10]

    if open_rate <= 20 and len(limit_down) <= 5 and (not previous or promotion_rate >= 50):
        board_quality = "较强"
    elif open_rate <= 40 and len(limit_down) <= 10:
        board_quality = "中等"
    else:
        board_quality = "偏弱"
    required_pools = {"limit_up", "open_board", "limit_down", "previous_limit_up"}
    if not required_pools.issubset(available_pools):
        confidence = "low"
    elif not reasons_available:
        confidence = "medium"
    else:
        confidence = "high"
    return {
        "limit_up_count": len(limit_up),
        "open_board_count": len(open_board),
        "open_board_rate_pct": round(open_rate, 2),
        "limit_down_count": len(limit_down),
        "previous_limit_up_count": len(previous),
        "previous_promoted_count": promoted,
        "previous_promotion_rate_pct": round(promotion_rate, 2),
        "leading_themes": leading_themes,
        "leading_stocks": leading_stocks,
        "board_quality": board_quality,
        "confidence": confidence,
    }


class LimitUpSentimentAdapter:
    domain = "limit_up_sentiment"
    source = "a-stock-data/eastmoney-zt-pools+hexin-hot-reason"

    def __init__(self, requester: Any, session: Any, *, timeout_seconds: float = 10.0) -> None:
        self.requester = requester
        self.session = session
        self.timeout_seconds = float(timeout_seconds)

    def _reasons(self, trade_date: str) -> tuple[dict[str, dict[str, Any]], bool]:
        response = self.session.get(
            STRONG_STOCKS_URL.format(date=trade_date),
            headers=HEADERS,
            timeout=self.timeout_seconds,
        )
        if int(getattr(response, "status_code", 0)) != 200:
            raise RuntimeError("hexin_http_error")
        payload = response.json()
        if int(payload.get("errocode") or 0) != 0:
            raise RuntimeError("hexin_payload_error")
        rows = normalize_strong_stocks(payload)
        return {str(item.get("code") or ""): item for item in rows}, True

    def fetch(self, target: str = "") -> DomainEvidence:
        trade_date = _trade_date(target)
        compact_date = trade_date.replace("-", "")
        records: list[dict[str, Any]] = []
        raw_pools: list[tuple[str, list[dict[str, Any]]]] = []
        available_pools: set[str] = set()
        flags: list[str] = []
        for pool_type, url, page_size, sort in _POOL_ENDPOINTS:
            try:
                payload = self.requester.get_json(
                    url,
                    params={
                        "ut": "7eea3edcaed734bea9cbfc24409ed989",
                        "dpt": "wz.ztzt",
                        "Pageindex": "0",
                        "pagesize": page_size,
                        "sort": sort,
                        "date": compact_date,
                    },
                )
                pool, valid_schema = _extract_pool(payload)
                if not valid_schema:
                    flags.append(f"{pool_type}_schema_drift")
                    continue
                available_pools.add(pool_type)
                raw_pools.append((pool_type, pool))
            except Exception:
                flags.append(f"{pool_type}_source_failed")

        try:
            reasons, reasons_available = self._reasons(trade_date)
        except Exception:
            reasons = {}
            reasons_available = False
            flags.append("limit_up_reason_source_failed")
        for pool_type, pool in raw_pools:
            for item in pool:
                code = str(item.get("c") or item.get("code") or "").zfill(6)
                if not code.strip("0"):
                    flags.append(f"{pool_type}_record_missing_code")
                    continue
                records.append(
                    normalize_pool_record(
                        item,
                        pool_type=pool_type,
                        trade_date=trade_date,
                        reason_row=reasons.get(code),
                    )
                )
        metrics = build_limit_up_sentiment_metrics(
            records,
            available_pools=available_pools,
            reasons_available=reasons_available,
        )
        if records:
            status = "degraded" if flags else "ok"
        elif flags:
            status = "failed"
        else:
            status = "empty"
        return DomainEvidence(
            self.domain,
            trade_date,
            status,
            records,
            self.source,
            trade_date if records else "",
            quality_flags=flags,
            metadata={"metrics": metrics, "available_pools": sorted(available_pools)},
        )
