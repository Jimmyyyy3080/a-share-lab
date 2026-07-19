"""Eastmoney popularity ranking normalized as attention evidence."""

from __future__ import annotations

from datetime import date
from typing import Any

from qq_bot.research_data.base import DomainEvidence


RANK_ALL_URL = "https://emappdata.eastmoney.com/stockrank/getAllCurrentList"
RANK_LATEST_URL = "https://emappdata.eastmoney.com/stockrank/getCurrentLatest"
HOT_KEYWORD_URL = "https://emappdata.eastmoney.com/stockrank/getHotStockRankList"
QUOTE_URL = "https://push2.eastmoney.com/api/qt/ulist.np/get"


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


def _code(value: Any) -> str:
    digits = "".join(character for character in str(value or "") if character.isdigit())
    return digits[-6:] if len(digits) >= 6 else digits.zfill(6) if digits else ""


def _security_code(code: str) -> str:
    return ("SH" if code.startswith(("5", "6", "9")) else "SZ") + code


def _secid(code: str) -> str:
    return ("1." if code.startswith(("5", "6", "9")) else "0.") + code


def _post_json(session: Any, url: str, payload: dict[str, Any], timeout_seconds: float) -> dict[str, Any]:
    response = session.post(url, json=payload, timeout=timeout_seconds)
    if int(getattr(response, "status_code", 0)) != 200:
        raise RuntimeError("http_error")
    value = response.json()
    if not isinstance(value, dict):
        raise RuntimeError("payload_schema_error")
    return value


class MarketHeatAdapter:
    domain = "market_heat"
    source = "a-stock-data/eastmoney-popularity"

    def __init__(self, requester: Any, session: Any, *, timeout_seconds: float = 10.0) -> None:
        self.requester = requester
        self.session = session
        self.timeout_seconds = float(timeout_seconds)

    @staticmethod
    def _base_payload() -> dict[str, Any]:
        return {
            "appId": "appId01",
            "globalId": "786e4c21-70dc-435a-93bb-38",
            "marketType": "",
        }

    def _quote_map(self, codes: list[str]) -> dict[str, dict[str, Any]]:
        if not codes:
            return {}
        payload = self.requester.get_json(
            QUOTE_URL,
            params={
                "ut": "f057cbcbce2a86e2866ab8877db1d059",
                "fltt": "2",
                "invt": "2",
                "fields": "f14,f3,f12,f2",
                "secids": ",".join(_secid(code) for code in codes),
            },
        )
        items = ((payload.get("data") or {}).get("diff") or []) if isinstance(payload, dict) else []
        if isinstance(items, dict):
            items = list(items.values())
        return {
            _code(item.get("f12")): {
                "name": str(item.get("f14") or ""),
                "price": _number(item.get("f2")),
                "change_pct": _number(item.get("f3")),
            }
            for item in items
            if isinstance(item, dict) and _code(item.get("f12"))
        }

    def _keywords(self, code: str) -> tuple[list[dict[str, Any]], str]:
        payload = _post_json(
            self.session,
            HOT_KEYWORD_URL,
            {**self._base_payload(), "srcSecurityCode": _security_code(code)},
            self.timeout_seconds,
        )
        items = payload.get("data") or []
        rows = [
            {
                "name": str(item.get("conceptName") or "").strip(),
                "code": str(item.get("conceptId") or "").strip(),
                "heat": _integer(item.get("hitCount")),
            }
            for item in items
            if isinstance(item, dict) and item.get("conceptName")
        ]
        as_of = max((str(item.get("calcTime") or "")[:10] for item in items if isinstance(item, dict)), default="")
        return rows, as_of

    def fetch(self, target: str = "") -> DomainEvidence:
        code = _code(target)
        flags = ["attention_not_causality"]
        try:
            if code:
                rank_payload = _post_json(
                    self.session,
                    RANK_LATEST_URL,
                    {**self._base_payload(), "srcSecurityCode": _security_code(code)},
                    self.timeout_seconds,
                )
                rank_items = [rank_payload.get("data") or {}]
            else:
                rank_payload = _post_json(
                    self.session,
                    RANK_ALL_URL,
                    {**self._base_payload(), "pageNo": 1, "pageSize": 100},
                    self.timeout_seconds,
                )
                rank_items = rank_payload.get("data") or []
            codes = [_code(item.get("srcSecurityCode") or item.get("sc") or item.get("innerCode")) for item in rank_items]
            codes = [item for item in codes if item]
            try:
                quotes = self._quote_map(codes)
            except Exception:
                quotes = {}
                flags.append("quote_enrichment_unavailable")
            keywords: list[dict[str, Any]] = []
            keyword_date = ""
            if code:
                try:
                    keywords, keyword_date = self._keywords(code)
                except Exception:
                    flags.append("hot_keyword_unavailable")
            rows: list[dict[str, Any]] = []
            for item in rank_items:
                if not isinstance(item, dict):
                    continue
                item_code = _code(item.get("srcSecurityCode") or item.get("sc") or item.get("innerCode"))
                if not item_code:
                    continue
                rank = _integer(item.get("rank") if item.get("rank") is not None else item.get("rk"))
                total = _integer(item.get("marketAllCount")) or 5500
                quote = quotes.get(item_code, {})
                calc_time = str(item.get("calcTime") or keyword_date or "")
                rows.append(
                    {
                        "record_type": "market_heat",
                        "code": item_code,
                        "name": str(quote.get("name") or ""),
                        "rank": rank,
                        "rank_change": _integer(item.get("rankChange") if item.get("rankChange") is not None else item.get("rc")),
                        "popularity_score": round(max(0.0, min(100.0, (total - rank + 1) / total * 100.0)), 2),
                        "price": _number(quote.get("price")),
                        "change_pct": _number(quote.get("change_pct")),
                        "concept_labels": [entry["name"] for entry in keywords],
                        "concept_heat": keywords,
                        "source_date": calc_time[:10] or date.today().isoformat(),
                        "evidence_role": "attention",
                    }
                )
        except Exception as exc:
            return DomainEvidence(self.domain, code or "all", "failed", source=self.source, error=type(exc).__name__)
        as_of = max((str(row.get("source_date") or "") for row in rows), default="")
        return DomainEvidence(
            self.domain,
            code or "all",
            "ok" if rows else "empty",
            rows,
            self.source,
            as_of,
            quality_flags=flags,
        )
