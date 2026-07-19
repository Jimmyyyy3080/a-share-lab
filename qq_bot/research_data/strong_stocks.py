"""Hexin strong-stock reason tags normalization and read-only adapter."""

from __future__ import annotations

from datetime import date
from typing import Any

from qq_bot.research_data.base import DomainEvidence


STRONG_STOCKS_URL = "http://zx.10jqka.com.cn/event/api/getharden/date/{date}/orderby/date/orderway/desc/charset/GBK/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/117.0.0.0 Safari/537.36"
}


def _number(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def normalize_strong_stocks(payload: dict[str, Any]) -> list[dict[str, Any]]:
    items = payload.get("data") or []
    rows: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict) or not item.get("code"):
            continue
        reason = str(item.get("reason") or "").strip()
        theme = str(item.get("theme") or "").strip()
        if not theme and reason:
            theme = reason.split("+", 1)[0].strip()
        rows.append(
            {
                "record_type": "strong_stock",
                "code": str(item.get("code") or "").zfill(6),
                "name": str(item.get("name") or ""),
                "reason": reason,
                "theme": theme,
                "close": _number(item.get("close")),
                "change_pct": _number(item.get("zhangfu")),
                "turnover_pct": _number(item.get("huanshou")),
                "amount_yuan": _number(item.get("chengjiaoe")),
                "large_order_net": _number(item.get("ddejingliang")),
            }
        )
    return rows


class StrongStocksAdapter:
    domain = "strong_stocks"
    source = "a-stock-data/hexin-hot-stock"

    def __init__(self, session: Any, *, timeout_seconds: float = 10.0) -> None:
        self.session = session
        self.timeout_seconds = float(timeout_seconds)

    def fetch(self, target: str = "") -> DomainEvidence:
        trade_date = target if len(str(target)) == 10 else date.today().isoformat()
        try:
            response = self.session.get(
                STRONG_STOCKS_URL.format(date=trade_date),
                headers=HEADERS,
                timeout=self.timeout_seconds,
            )
            if int(getattr(response, "status_code", 0)) != 200:
                raise RuntimeError(f"http_{getattr(response, 'status_code', 0)}")
            payload = response.json()
            if int(payload.get("errocode") or 0) != 0:
                raise RuntimeError("hexin_payload_error")
            rows = normalize_strong_stocks(payload)
        except Exception as exc:
            return DomainEvidence(self.domain, trade_date, "failed", source=self.source, error=type(exc).__name__)
        return DomainEvidence(
            self.domain,
            trade_date,
            "ok" if rows else "empty",
            rows,
            self.source,
            trade_date if rows else "",
        )
