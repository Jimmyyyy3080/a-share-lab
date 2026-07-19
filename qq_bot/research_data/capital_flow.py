"""On-demand Eastmoney daily fund-flow and margin evidence."""

from __future__ import annotations

from typing import Any

from qq_bot.research_data.base import DomainEvidence


FUND_FLOW_URL = "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get"
FUND_FLOW_URLS = (
    FUND_FLOW_URL,
    "http://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get",
    "https://push2.eastmoney.com/api/qt/stock/fflow/daykline/get",
    "https://push2delay.eastmoney.com/api/qt/stock/fflow/daykline/get",
)
DATACENTER_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"


def _number(value: Any) -> float | None:
    try:
        return None if value in (None, "", "-") else float(value)
    except (TypeError, ValueError):
        return None


def normalize_fund_flow(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in ((payload.get("data") or {}).get("klines") or []):
        parts = str(line).split(",")
        if len(parts) < 6:
            continue
        rows.append(
            {
                "record_type": "daily_fund_flow",
                "date": parts[0][:10],
                "main_net_yuan": _number(parts[1]),
                "small_net_yuan": _number(parts[2]),
                "mid_net_yuan": _number(parts[3]),
                "large_net_yuan": _number(parts[4]),
                "super_net_yuan": _number(parts[5]),
            }
        )
    return rows


def normalize_margin(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = ((payload.get("result") or {}).get("data") or [])
    rows: list[dict[str, Any]] = []
    for item in data:
        rows.append(
            {
                "record_type": "margin_detail",
                "date": str(item.get("DATE") or "")[:10],
                "margin_balance_yuan": _number(item.get("RZYE")),
                "margin_buy_yuan": _number(item.get("RZMRE")),
                "margin_repay_yuan": _number(item.get("RZCHE")),
                "short_balance_yuan": _number(item.get("RQYE")),
                "short_sell_volume": _number(item.get("RQMCL")),
                "short_repay_volume": _number(item.get("RQCHL")),
                "margin_short_balance_yuan": _number(item.get("RZRQYE")),
            }
        )
    return rows


def _fetch_fund_flow(requester: Any, params: dict[str, Any]) -> dict[str, Any]:
    failures: list[str] = []
    headers = {"Referer": "https://quote.eastmoney.com/", "Origin": "https://quote.eastmoney.com"}
    for url in FUND_FLOW_URLS:
        try:
            payload = requester.get_json(url, params=params, headers=headers)
            return payload if isinstance(payload, dict) else {}
        except Exception as exc:
            failures.append(f"{url.split('/')[2]}:{type(exc).__name__}")
    raise RuntimeError("all Eastmoney fund-flow hosts unavailable: " + ";".join(failures))


class CapitalFlowAdapter:
    domain = "capital_flow"
    source = "eastmoney_fund_flow_and_margin"

    def __init__(self, requester: Any, *, limit: int = 120, margin_limit: int = 30) -> None:
        self.requester = requester
        self.limit = max(1, min(int(limit), 120))
        self.margin_limit = max(1, min(int(margin_limit), 60))

    def fetch(self, code: str) -> DomainEvidence:
        market = 1 if code.startswith("6") else 0
        rows: list[dict[str, Any]] = []
        errors: list[str] = []
        try:
            payload = _fetch_fund_flow(
                self.requester,
                {
                    "secid": f"{market}.{code}",
                    "fields1": "f1,f2,f3,f7",
                    "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65",
                    "lmt": str(self.limit),
                    "klt": "101",
                },
            )
            rows.extend(normalize_fund_flow(payload))
        except Exception as exc:
            errors.append(type(exc).__name__)
        try:
            payload = self.requester.get_json(
                DATACENTER_URL,
                params={
                    "reportName": "RPTA_WEB_RZRQ_GGMX",
                    "columns": "ALL",
                    "filter": f'(SCODE="{code}")',
                    "pageNumber": "1",
                    "pageSize": str(self.margin_limit),
                    "sortColumns": "DATE",
                    "sortTypes": "-1",
                    "source": "WEB",
                    "client": "WEB",
                },
            )
            rows.extend(normalize_margin(payload))
        except Exception as exc:
            errors.append(type(exc).__name__)
        as_of = max((str(item.get("date") or "") for item in rows), default="")
        status = "ok" if rows and not errors else "degraded" if rows else "failed"
        return DomainEvidence(self.domain, code, status, rows, self.source, as_of, error=",".join(errors))
