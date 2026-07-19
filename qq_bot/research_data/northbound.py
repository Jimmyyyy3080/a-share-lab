"""Hexin northbound minute-flow normalization and read-only adapter."""

from __future__ import annotations

from datetime import date
from typing import Any

from qq_bot.research_data.base import DomainEvidence


NORTHBOUND_URL = "https://data.hexin.cn/market/hsgtApi/method/dayChart/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/117.0.0.0 Safari/537.36",
    "Host": "data.hexin.cn",
    "Referer": "https://data.hexin.cn/",
}


def _number(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def normalize_northbound_minutes(
    payload: dict[str, Any],
    *,
    trade_date: str,
) -> list[dict[str, Any]]:
    times = list(payload.get("time") or [])
    hgt = list(payload.get("hgt") or [])
    sgt = list(payload.get("sgt") or [])
    rows: list[dict[str, Any]] = []
    for index, time_text in enumerate(times):
        hgt_yi = _number(hgt[index] if index < len(hgt) else 0.0)
        sgt_yi = _number(sgt[index] if index < len(sgt) else 0.0)
        rows.append(
            {
                "record_type": "northbound_minute",
                "time": f"{trade_date} {str(time_text)[:5]}",
                "hgt_yuan": hgt_yi * 100_000_000,
                "sgt_yuan": sgt_yi * 100_000_000,
                "net_yuan": (hgt_yi + sgt_yi) * 100_000_000,
            }
        )
    return rows


class NorthboundAdapter:
    domain = "northbound"
    source = "a-stock-data/hexin-hsgt"

    def __init__(self, session: Any, *, timeout_seconds: float = 10.0) -> None:
        self.session = session
        self.timeout_seconds = float(timeout_seconds)

    def fetch(self, target: str = "") -> DomainEvidence:
        trade_date = target if len(str(target)) == 10 else date.today().isoformat()
        try:
            response = self.session.get(NORTHBOUND_URL, headers=HEADERS, timeout=self.timeout_seconds)
            if int(getattr(response, "status_code", 0)) != 200:
                raise RuntimeError(f"http_{getattr(response, 'status_code', 0)}")
            rows = normalize_northbound_minutes(response.json(), trade_date=trade_date)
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
