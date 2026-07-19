"""Eastmoney all-market Dragon-Tiger List normalization and adapter."""

from __future__ import annotations

from datetime import date
from typing import Any

from qq_bot.research_data.base import DomainEvidence


DRAGON_TIGER_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"


def _number(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def normalize_dragon_tiger(payload: dict[str, Any]) -> list[dict[str, Any]]:
    items = ((payload.get("result") or {}).get("data") or [])
    return [
        {
            "record_type": "dragon_tiger",
            "code": str(item.get("SECURITY_CODE") or ""),
            "name": str(item.get("SECURITY_NAME_ABBR") or ""),
            "date": str(item.get("TRADE_DATE") or "")[:10],
            "reason": str(item.get("EXPLANATION") or ""),
            "close": _number(item.get("CLOSE_PRICE")),
            "change_pct": _number(item.get("CHANGE_RATE")),
            "net_buy_yuan": _number(item.get("BILLBOARD_NET_AMT")),
            "buy_yuan": _number(item.get("BILLBOARD_BUY_AMT")),
            "sell_yuan": _number(item.get("BILLBOARD_SELL_AMT")),
            "turnover_pct": _number(item.get("TURNOVERRATE")),
        }
        for item in items
        if isinstance(item, dict) and item.get("SECURITY_CODE")
    ]


class DragonTigerAdapter:
    domain = "dragon_tiger"
    source = "a-stock-data/eastmoney-dragon-tiger"

    def __init__(self, requester: Any, *, limit: int = 500) -> None:
        self.requester = requester
        self.limit = max(1, min(int(limit), 500))

    def fetch(self, target: str = "") -> DomainEvidence:
        trade_date = target if len(str(target)) == 10 else date.today().isoformat()
        try:
            payload = self.requester.get_json(
                DRAGON_TIGER_URL,
                params={
                    "reportName": "RPT_DAILYBILLBOARD_DETAILSNEW",
                    "columns": "ALL",
                    "filter": f"(TRADE_DATE>='{trade_date}')(TRADE_DATE<='{trade_date}')",
                    "pageNumber": "1",
                    "pageSize": str(self.limit),
                    "sortColumns": "BILLBOARD_NET_AMT",
                    "sortTypes": "-1",
                    "source": "WEB",
                    "client": "WEB",
                },
            )
            rows = normalize_dragon_tiger(payload)
        except Exception as exc:
            return DomainEvidence(self.domain, trade_date, "failed", source=self.source, error=type(exc).__name__)
        as_of = max((row["date"] for row in rows), default="")
        return DomainEvidence(
            self.domain,
            trade_date,
            "ok" if rows else "empty",
            rows,
            self.source,
            as_of,
        )
