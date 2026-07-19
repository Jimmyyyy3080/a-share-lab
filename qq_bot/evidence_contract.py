"""Normalize heterogeneous tool payloads into traceable metric evidence."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from qq_bot.tools import ToolResult


@dataclass(frozen=True)
class NormalizedEvidence:
    metric: str
    value: Any
    unit: str
    as_of: str
    trade_date: str
    report_period: str
    source: str
    status: str
    quality: str
    raw_field: str
    unavailable_reason: str
    lineage: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


FIELD_CONTRACT: dict[str, tuple[str, str]] = {
    "price": ("price", "yuan"),
    "change": ("price_change", "yuan"),
    "change_pct": ("change_pct", "percent"),
    "pct_chg": ("change_pct", "percent"),
    "open": ("open", "yuan"),
    "high": ("high", "yuan"),
    "low": ("low", "yuan"),
    "previous_close": ("previous_close", "yuan"),
    "pre_close": ("previous_close", "yuan"),
    "amount": ("amount", "yuan"),
    "amount_yi": ("amount", "yi_yuan"),
    "volume": ("volume", "shares"),
    "turnover": ("turnover", "percent"),
    "turnover_pct": ("turnover", "percent"),
    "volume_ratio": ("volume_ratio", "ratio"),
    "pe_ttm": ("pe_ttm", "ratio"),
    "pb": ("pb", "ratio"),
    "market_cap": ("market_cap", "yuan"),
    "main_net_yuan": ("main_net_flow", "yuan"),
    "main_net_inflow": ("main_net_flow", "yuan"),
    "main_net_inflow_yi": ("main_net_flow", "yi_yuan"),
    "small_net_yuan": ("small_order_net_flow", "yuan"),
    "mid_net_yuan": ("medium_order_net_flow", "yuan"),
    "large_net_yuan": ("large_order_net_flow", "yuan"),
    "super_net_yuan": ("super_order_net_flow", "yuan"),
    "revenue": ("revenue", "yuan"),
    "revenue_yuan": ("revenue", "yuan"),
    "net_profit": ("net_profit", "yuan"),
    "net_profit_yuan": ("net_profit", "yuan"),
    "roe_pct": ("roe", "percent"),
    "eps": ("eps", "yuan_per_share"),
    "gross_margin": ("gross_margin", "percent"),
    "gross_margin_pct": ("gross_margin", "percent"),
    "cash_flow": ("operating_cash_flow", "yuan"),
    "operating_cash_flow_yuan": ("operating_cash_flow", "yuan"),
    "revenue_yoy_pct": ("revenue_yoy", "percent"),
    "net_profit_yoy_pct": ("net_profit_yoy", "percent"),
    "up_count": ("up_count", "stocks"),
    "down_count": ("down_count", "stocks"),
}

_META_FIELDS = {
    "record_type",
    "code",
    "name",
    "source",
    "date",
    "as_of",
    "quote_time",
    "latest_quote_time",
    "publish_date",
    "publication_date",
    "report_period",
    "fetched_at",
    "stale",
    "cache_hit",
}


def _result_dict(value: ToolResult | dict[str, Any]) -> dict[str, Any]:
    return value.to_dict() if isinstance(value, ToolResult) else dict(value)


def _records(data: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    for key in ("records", "items", "boards"):
        values = data.get(key)
        if isinstance(values, list):
            return [dict(item) for item in values if isinstance(item, dict)], key
    quotes = data.get("quotes")
    if isinstance(quotes, dict):
        return [dict(item) for item in quotes.values() if isinstance(item, dict)], "quotes"
    return ([data] if data else []), "data"


def _quality(status: str, *, stale: bool) -> str:
    if status == "ok" and not stale:
        return "high"
    if status in {"ok", "degraded", "empty"}:
        return "medium"
    return "low"


def _time_fields(record: dict[str, Any], result: dict[str, Any]) -> tuple[str, str, str]:
    report_period = str(record.get("report_period") or "")
    as_of = str(
        record.get("latest_quote_time")
        or record.get("quote_time")
        or record.get("as_of")
        or record.get("date")
        or record.get("publish_date")
        or result.get("latest_trade_date")
        or ""
    )
    trade_date = str(record.get("date") or result.get("latest_trade_date") or as_of)[:10]
    return as_of, trade_date, report_period


def normalize_tool_result(value: ToolResult | dict[str, Any]) -> list[dict[str, Any]]:
    result = _result_dict(value)
    tool_name = str(result.get("tool_name") or "")
    status = str(result.get("status") or "empty")
    data = result.get("data") if isinstance(result.get("data"), dict) else {}
    sources = result.get("sources") if isinstance(result.get("sources"), list) else []
    source = str((sources or [data.get("source") or ""])[0])
    stale = bool(data.get("stale"))
    quality = _quality(status, stale=stale)
    reason = str(result.get("reason") or "")

    if status not in {"ok", "degraded"}:
        return [
            NormalizedEvidence(
                metric=tool_name,
                value=None,
                unit="",
                as_of=str(result.get("latest_trade_date") or ""),
                trade_date=str(result.get("latest_trade_date") or "")[:10],
                report_period="",
                source=source,
                status=status,
                quality=quality,
                raw_field="",
                unavailable_reason=reason or "来源未返回可用数据。",
                lineage=tool_name,
            ).to_dict()
        ]

    records, container = _records(data)
    normalized: list[dict[str, Any]] = []
    for record in records:
        as_of, trade_date, report_period = _time_fields(record, result)
        mapped_fields: set[str] = set()
        for raw_field, (metric, unit) in FIELD_CONTRACT.items():
            if raw_field not in record:
                continue
            mapped_fields.add(raw_field)
            raw_value = record.get(raw_field)
            normalized.append(
                NormalizedEvidence(
                    metric=metric,
                    value=raw_value,
                    unit=unit,
                    as_of=as_of,
                    trade_date=trade_date,
                    report_period=report_period,
                    source=source,
                    status=status if raw_value is not None else "unavailable",
                    quality=quality if raw_value is not None else "low",
                    raw_field=raw_field,
                    unavailable_reason="" if raw_value is not None else "来源字段为空。",
                    lineage=f"{tool_name}.{container}.{raw_field}",
                ).to_dict()
            )
        for raw_field, raw_value in record.items():
            if raw_field in mapped_fields or raw_field in _META_FIELDS:
                continue
            if not isinstance(raw_value, (str, int, float, bool)) and raw_value is not None:
                continue
            normalized.append(
                NormalizedEvidence(
                    metric=raw_field,
                    value=raw_value,
                    unit="",
                    as_of=as_of,
                    trade_date=trade_date,
                    report_period=report_period,
                    source=source,
                    status=status if raw_value is not None else "unavailable",
                    quality=quality if raw_value is not None else "low",
                    raw_field=raw_field,
                    unavailable_reason="" if raw_value is not None else "来源字段为空。",
                    lineage=f"{tool_name}.{container}.{raw_field}",
                ).to_dict()
            )
    return normalized


def normalize_tool_results(values: list[ToolResult | dict[str, Any]]) -> list[dict[str, Any]]:
    return [item for value in values for item in normalize_tool_result(value)]
