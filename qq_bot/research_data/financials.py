"""mootdx financial snapshot with Sina statement fallback."""

from __future__ import annotations

from typing import Any, Callable

from qq_bot.research_data.base import DomainEvidence


SINA_URL = "https://quotes.sina.cn/cn/api/openapi.php/CompanyFinanceService.getFinanceReport2022"


def _period(value: Any) -> str:
    digits = "".join(character for character in str(value or "") if character.isdigit())
    if len(digits) >= 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return str(value or "")[:10]


def _period_from_updated_date(value: Any) -> str:
    normalized = _period(value)
    try:
        year = int(normalized[:4])
        month = int(normalized[5:7])
    except (TypeError, ValueError):
        return ""
    if 4 <= month <= 7:
        return f"{year:04d}-03-31"
    if 8 <= month <= 9:
        return f"{year:04d}-06-30"
    if 10 <= month <= 11:
        return f"{year:04d}-09-30"
    return f"{year if month == 12 else year - 1:04d}-12-31"


def _number(value: Any) -> float | None:
    try:
        if value in (None, "", "-"):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_mootdx_finance(payload: Any) -> list[dict[str, Any]]:
    if hasattr(payload, "to_dict"):
        try:
            values = payload.to_dict("records")
        except TypeError:
            values = []
    else:
        values = payload if isinstance(payload, list) else [payload] if isinstance(payload, dict) else []
    rows: list[dict[str, Any]] = []
    for item in values:
        explicit_period = item.get("report_period") or item.get("report_date") or item.get("date")
        report_period = _period(explicit_period) if explicit_period else _period_from_updated_date(item.get("updated_date"))
        report_period_basis = "reported" if explicit_period else "inferred_from_updated_date"
        net_profit = _number(item.get("profit") if item.get("profit") is not None else item.get("jinglirun"))
        revenue = _number(item.get("income") if item.get("income") is not None else item.get("zhuyingshouru"))
        total_shares = _number(item.get("zongguben"))
        net_assets = _number(item.get("jingzichan"))
        eps = _number(item.get("eps"))
        roe = _number(item.get("roe"))
        if eps is None and net_profit is not None and total_shares:
            eps = net_profit / total_shares
        if roe is None and net_profit is not None and net_assets:
            roe = net_profit / net_assets * 100
        row = {
            "record_type": "financial_snapshot",
            "report_period": report_period,
            "report_period_basis": report_period_basis,
            "eps": eps,
            "roe_pct": roe,
            "net_profit_yuan": net_profit,
            "revenue_yuan": revenue,
            "total_shares": total_shares,
            "float_shares": _number(item.get("liutongguben")),
            "book_value_per_share": _number(item.get("bvps") or item.get("meigujingzichan")),
        }
        if any(value is not None for key, value in row.items() if key not in {"record_type", "report_period"}):
            rows.append(row)
    return rows


def normalize_sina_statements(payload: dict[str, Any], *, statement_type: str) -> list[dict[str, Any]]:
    report_list = (((payload.get("result") or {}).get("data") or {}).get("report_list") or {})
    rows: list[dict[str, Any]] = []
    for period_key in sorted(report_list, reverse=True):
        items: dict[str, Any] = {}
        for item in (report_list.get(period_key) or {}).get("data") or []:
            title = str(item.get("item_title") or "").strip()
            if not title or item.get("item_value") is None:
                continue
            items[title] = _number(item.get("item_value"))
            if item.get("item_tongbi") not in (None, ""):
                items[f"{title}_yoy"] = _number(item.get("item_tongbi"))
        if items:
            rows.append(
                {
                    "record_type": "financial_statement",
                    "statement_type": statement_type,
                    "report_period": _period(period_key),
                    "items": items,
                }
            )
    return rows


class FinancialsAdapter:
    domain = "financials"

    def __init__(
        self,
        session: Any,
        *,
        mootdx_factory: Callable[[], Any] | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.session = session
        self.mootdx_factory = mootdx_factory or self._default_mootdx
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def _default_mootdx() -> Any:
        from mootdx.quotes import Quotes

        return Quotes.factory(market="std")

    def fetch(self, code: str) -> DomainEvidence:
        errors: list[str] = []
        try:
            records = normalize_mootdx_finance(self.mootdx_factory().finance(symbol=code))
            if records:
                as_of = max((item.get("report_period") or "" for item in records), default="")
                flags = [] if as_of else ["missing_report_period"]
                if any(item.get("report_period_basis") == "inferred_from_updated_date" for item in records):
                    flags.append("report_period_inferred")
                return DomainEvidence(self.domain, code, "ok", records, "mootdx_finance", as_of, quality_flags=flags)
        except Exception as exc:
            errors.append(type(exc).__name__)
        records: list[dict[str, Any]] = []
        prefix = "sh" if code.startswith("6") else "sz"
        for source_type, statement_type in (("fzb", "balance"), ("lrb", "income"), ("llb", "cashflow")):
            try:
                response = self.session.get(
                    SINA_URL,
                    params={"paperCode": f"{prefix}{code}", "source": source_type, "type": "0", "page": "1", "num": "8"},
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=self.timeout_seconds,
                )
                records.extend(normalize_sina_statements(response.json(), statement_type=statement_type))
            except Exception as exc:
                errors.append(type(exc).__name__)
        as_of = max((item.get("report_period") or "" for item in records), default="")
        return DomainEvidence(
            self.domain,
            code,
            "degraded" if records else "failed",
            records,
            "sina_financial_statements",
            as_of,
            quality_flags=["mootdx_fallback"] if records else [],
            error=",".join(errors),
        )
