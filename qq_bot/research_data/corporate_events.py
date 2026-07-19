"""Eastmoney corporate-event endpoints from the a-stock-data skill."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Callable

from qq_bot.research_data.base import DomainEvidence


DATACENTER_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"


def _number(value: Any) -> float:
    try:
        return 0.0 if value in (None, "", "-") else float(value)
    except (TypeError, ValueError):
        return 0.0


def _date(value: Any) -> str:
    return str(value or "")[:10]


def _rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = ((payload.get("result") or {}).get("data") or [])
    if isinstance(data, dict):
        data = list(data.values())
    return [dict(item) for item in data if isinstance(item, dict)]


def normalize_block_trades(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in _rows(payload):
        close = _number(item.get("CLOSE_PRICE"))
        deal = _number(item.get("DEAL_PRICE"))
        premium = round((deal / close - 1) * 100, 2) if close and deal else 0.0
        rows.append(
            {
                "record_type": "block_trade",
                "date": _date(item.get("TRADE_DATE")),
                "close": close,
                "deal_price": deal,
                "premium_pct": premium,
                "volume": _number(item.get("DEAL_VOLUME")),
                "amount_yuan": _number(item.get("DEAL_AMT")),
                "buyer": str(item.get("BUYER_NAME") or ""),
                "seller": str(item.get("SELLER_NAME") or ""),
            }
        )
    return rows


def normalize_shareholders(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in _rows(payload):
        rows.append(
            {
                "record_type": "shareholder_count",
                "date": _date(item.get("END_DATE")),
                "holder_num": _number(item.get("HOLDER_NUM")),
                "holder_num_change": _number(item.get("HOLDER_NUM_CHANGE")),
                "holder_num_change_pct": _number(item.get("HOLDER_NUM_RATIO")),
                "avg_free_shares": _number(item.get("AVG_FREE_SHARES")),
            }
        )
    return rows


def normalize_dividends(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in _rows(payload):
        rows.append(
            {
                "record_type": "dividend",
                "date": _date(item.get("EX_DIVIDEND_DATE") or item.get("EQUITY_RECORD_DATE")),
                "pretax_bonus_rmb": _number(item.get("PRETAX_BONUS_RMB")),
                "transfer_ratio": _number(item.get("TRANSFER_RATIO")),
                "bonus_ratio": _number(item.get("BONUS_RATIO")),
                "progress": str(item.get("ASSIGN_PROGRESS") or item.get("IMPL_PLAN_PROFILE") or ""),
            }
        )
    return rows


def normalize_unlocks(payload: dict[str, Any], *, upcoming: bool = False) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in _rows(payload):
        rows.append(
            {
                "record_type": "unlock_upcoming" if upcoming else "unlock_history",
                "date": _date(item.get("FREE_DATE")),
                "unlock_type": str(item.get("FREE_TYPE") or item.get("LIMITED_TYPE") or ""),
                "shares": _number(item.get("FREE_SHARES") or item.get("FREE_AMOUNT")),
                "market_value_yuan": _number(item.get("FREE_MARKET_CAP")),
                "total_share_ratio_pct": _number(item.get("FREE_RATIO")),
                "is_upcoming": upcoming,
            }
        )
    return rows


class CorporateEventsAdapter:
    domain = "stock_events"
    source = "a-stock-data/eastmoney-corporate-events"

    def __init__(
        self,
        requester: Any,
        *,
        page_size: int = 20,
        upcoming_days: int = 90,
    ) -> None:
        self.requester = requester
        self.page_size = max(1, min(int(page_size), 100))
        self.upcoming_days = max(1, min(int(upcoming_days), 365))

    def _datacenter(
        self,
        *,
        report_name: str,
        filter_value: str,
        sort_columns: str,
        sort_types: str = "-1",
    ) -> dict[str, Any]:
        return self.requester.get_json(
            DATACENTER_URL,
            params={
                "reportName": report_name,
                "columns": "ALL",
                "filter": filter_value,
                "pageNumber": "1",
                "pageSize": str(self.page_size),
                "sortColumns": sort_columns,
                "sortTypes": sort_types,
                "source": "WEB",
                "client": "WEB",
            },
        )

    def fetch(self, code: str) -> DomainEvidence:
        code = str(code or "").strip()
        today = date.today()
        end = today + timedelta(days=self.upcoming_days)
        tasks: list[tuple[str, Callable[[dict[str, Any]], list[dict[str, Any]]], dict[str, str]]] = [
            (
                "block_trade",
                normalize_block_trades,
                {
                    "reportName": "RPT_DATA_BLOCKTRADE",
                    "filter": f'(SECURITY_CODE="{code}")',
                    "sortColumns": "TRADE_DATE",
                    "sortTypes": "-1",
                },
            ),
            (
                "shareholder_count",
                normalize_shareholders,
                {
                    "reportName": "RPT_HOLDERNUMLATEST",
                    "filter": f'(SECURITY_CODE="{code}")',
                    "sortColumns": "END_DATE",
                    "sortTypes": "-1",
                },
            ),
            (
                "dividend",
                normalize_dividends,
                {
                    "reportName": "RPT_SHAREBONUS_DET",
                    "filter": f'(SECURITY_CODE="{code}")',
                    "sortColumns": "EX_DIVIDEND_DATE",
                    "sortTypes": "-1",
                },
            ),
            (
                "unlock_history",
                lambda payload: normalize_unlocks(payload, upcoming=False),
                {
                    "reportName": "RPT_LIFT_STAGE",
                    "filter": f'(SECURITY_CODE="{code}")',
                    "sortColumns": "FREE_DATE",
                    "sortTypes": "-1",
                },
            ),
            (
                "unlock_upcoming",
                lambda payload: normalize_unlocks(payload, upcoming=True),
                {
                    "reportName": "RPT_LIFT_STAGE",
                    "filter": (
                        f'(SECURITY_CODE="{code}")(FREE_DATE>="{today.isoformat()}")'
                        f'(FREE_DATE<="{end.isoformat()}")'
                    ),
                    "sortColumns": "FREE_DATE",
                    "sortTypes": "1",
                },
            ),
        ]
        records: list[dict[str, Any]] = []
        errors: list[str] = []
        for name, normalizer, spec in tasks:
            try:
                payload = self._datacenter(
                    report_name=spec["reportName"],
                    filter_value=spec["filter"],
                    sort_columns=spec["sortColumns"],
                    sort_types=spec["sortTypes"],
                )
                records.extend(normalizer(payload))
            except Exception as exc:
                errors.append(f"{name}:{type(exc).__name__}")
        as_of = max((str(item.get("date") or "") for item in records), default="")
        status = "ok" if records and not errors else "degraded" if records else "failed" if errors else "empty"
        flags = ["partial_endpoint_failure"] if errors and records else []
        return DomainEvidence(
            self.domain,
            code,
            status,
            records,
            self.source,
            as_of,
            error=",".join(errors),
            quality_flags=flags,
        )
