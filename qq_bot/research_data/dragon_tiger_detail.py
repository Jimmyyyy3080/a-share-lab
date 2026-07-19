"""Stock-level Dragon-Tiger records and seat details."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from qq_bot.research_data.base import DomainEvidence
from qq_bot.research_data.dragon_tiger import DRAGON_TIGER_URL, normalize_dragon_tiger


def _number(value: Any) -> float:
    try:
        return 0.0 if value in (None, "", "-") else float(value)
    except (TypeError, ValueError):
        return 0.0


def _rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = ((payload.get("result") or {}).get("data") or [])
    if isinstance(data, dict):
        data = list(data.values())
    return [dict(item) for item in data if isinstance(item, dict)]


def normalize_dragon_tiger_seats(payload: dict[str, Any], *, side: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for item in _rows(payload):
        records.append(
            {
                "record_type": "dragon_tiger_seat",
                "seat_side": side,
                "date": str(item.get("TRADE_DATE") or "")[:10],
                "code": str(item.get("SECURITY_CODE") or ""),
                "name": str(item.get("SECURITY_NAME_ABBR") or ""),
                "department": str(item.get("OPERATEDEPT_NAME") or item.get("OPERATEDEPT") or ""),
                "buy_yuan": _number(item.get("BUY")) or _number(item.get("BUY_AMT")),
                "sell_yuan": _number(item.get("SELL")) or _number(item.get("SELL_AMT")),
                "net_yuan": _number(item.get("NET")) or _number(item.get("NET_AMT")),
                "is_institution": str(item.get("OPERATEDEPT_CODE") or "") == "0"
                or "机构" in str(item.get("OPERATEDEPT_NAME") or ""),
            }
        )
    return records


class DragonTigerDetailAdapter:
    domain = "dragon_tiger_detail"
    source = "a-stock-data/eastmoney-dragon-tiger-detail"

    def __init__(self, requester: Any, *, lookback_days: int = 60, page_size: int = 50) -> None:
        self.requester = requester
        self.lookback_days = max(1, min(int(lookback_days), 365))
        self.page_size = max(1, min(int(page_size), 100))

    def _get(self, *, report_name: str, filter_value: str, sort_columns: str, sort_types: str = "-1") -> dict[str, Any]:
        return self.requester.get_json(
            DRAGON_TIGER_URL,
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
        end = date.today()
        start = end - timedelta(days=self.lookback_days)
        errors: list[str] = []
        records: list[dict[str, Any]] = []
        try:
            payload = self._get(
                report_name="RPT_DAILYBILLBOARD_DETAILSNEW",
                filter_value=(
                    f'(SECURITY_CODE="{code}")(TRADE_DATE>="{start.isoformat()}")'
                    f'(TRADE_DATE<="{end.isoformat()}")'
                ),
                sort_columns="TRADE_DATE",
                sort_types="-1",
            )
            records.extend(normalize_dragon_tiger(payload))
        except Exception as exc:
            errors.append(f"records:{type(exc).__name__}")
        latest_date = max((str(item.get("date") or "") for item in records), default="")
        if latest_date:
            for side, report_name in (
                ("buy", "RPT_BILLBOARD_DAILYDETAILSBUY"),
                ("sell", "RPT_BILLBOARD_DAILYDETAILSSELL"),
            ):
                try:
                    payload = self._get(
                        report_name=report_name,
                        filter_value=f'(SECURITY_CODE="{code}")(TRADE_DATE="{latest_date}")',
                        sort_columns=side.upper(),
                        sort_types="-1",
                    )
                    records.extend(normalize_dragon_tiger_seats(payload, side=side))
                except Exception as exc:
                    errors.append(f"{side}_seats:{type(exc).__name__}")
        as_of = max((str(item.get("date") or "") for item in records), default="")
        status = "ok" if records and not errors else "degraded" if records else "failed" if errors else "empty"
        flags = ["seat_detail_partial"] if errors and records else []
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
