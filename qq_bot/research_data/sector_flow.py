"""Eastmoney sector flow normalization and read-only adapter."""

from __future__ import annotations

from datetime import date
import re
from typing import Any

from qq_bot.research_data.base import DomainEvidence


SECTOR_FLOW_URL = "https://push2.eastmoney.com/api/qt/clist/get"
SECTOR_FLOW_URLS = (
    SECTOR_FLOW_URL,
    "https://82.push2.eastmoney.com/api/qt/clist/get",
    "https://push2delay.eastmoney.com/api/qt/clist/get",
    "http://82.push2.eastmoney.com/api/qt/clist/get",
    "http://push2.eastmoney.com/api/qt/clist/get",
)
SECTOR_PAGE_SIZE = 100
MAX_SECTOR_PAGES = 20


def _number(value: Any) -> float | None:
    if value in (None, "", "--"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_sector_flow(payload: dict[str, Any], *, board_type: str = "") -> list[dict[str, Any]]:
    items = ((payload.get("data") or {}).get("diff") or [])
    if isinstance(items, dict):
        items = list(items.values())
    return [
        {
            "record_type": "sector_flow",
            "board_type": board_type,
            "board_code": str(item.get("f12") or ""),
            "sector": str(item.get("f14") or ""),
            "change_pct": _number(item.get("f3")),
            "main_net_yuan": _number(item.get("f62")),
            "advancing_count": int(_number(item.get("f104")) or 0),
            "declining_count": int(_number(item.get("f105")) or 0),
            "leader": str(item.get("f140") or item.get("f128") or ""),
        }
        for item in items
        if isinstance(item, dict) and item.get("f14")
    ]


def _normalized_board_name(value: Any) -> str:
    text = re.sub(r"\s+", "", str(value or ""))
    return re.sub(r"(?:概念|板块|行业)$", "", text)


def _matches_target(row: dict[str, Any], target: str) -> bool:
    raw = str(target or "").strip()
    if not raw:
        return True
    if raw == str(row.get("board_code") or ""):
        return True
    wanted = _normalized_board_name(raw)
    candidate = _normalized_board_name(row.get("sector"))
    return bool(wanted and candidate and (wanted in candidate or candidate in wanted))


def filter_sector_flow_records(
    records: list[dict[str, Any]],
    target: str,
) -> list[dict[str, Any]]:
    """Filter a cached all-sector snapshot for one canonical sector query."""
    return [
        dict(row)
        for row in records
        if isinstance(row, dict) and _matches_target(row, target)
    ]


def _fetch_page(requester: Any, params: dict[str, Any]) -> dict[str, Any]:
    failures: list[str] = []
    for url in SECTOR_FLOW_URLS:
        try:
            payload = requester.get_json(url, params=params)
            return payload if isinstance(payload, dict) else {}
        except Exception as exc:
            failures.append(f"{url.split('/')[2]}:{type(exc).__name__}")
    raise RuntimeError("all Eastmoney sector hosts unavailable: " + ";".join(failures))


class SectorFlowAdapter:
    domain = "sector_flow"
    source = "a-stock-data/eastmoney-sector"

    def __init__(self, requester: Any) -> None:
        self.requester = requester

    def fetch(self, target: str = "") -> DomainEvidence:
        rows: list[dict[str, Any]] = []
        failures: list[str] = []
        for board_type, board_filter in (("industry", "m:90+t:2"), ("concept", "m:90+t:3")):
            board_rows: dict[str, dict[str, Any]] = {}
            for page in range(1, MAX_SECTOR_PAGES + 1):
                try:
                    payload = _fetch_page(
                        self.requester,
                        {
                            "pn": str(page),
                            "pz": str(SECTOR_PAGE_SIZE),
                            "po": "1",
                            "np": "1",
                            "fltt": "2",
                            "invt": "2",
                            "fs": board_filter,
                            "fields": "f3,f12,f14,f62,f104,f105,f128,f140",
                        },
                    )
                except Exception as exc:
                    failures.append(f"{board_type}:page_{page}:{type(exc).__name__}")
                    break
                page_rows = normalize_sector_flow(payload, board_type=board_type)
                previous_count = len(board_rows)
                for row in page_rows:
                    key = str(row.get("board_code") or row.get("sector") or "")
                    if key:
                        board_rows[key] = row
                data = payload.get("data") or {}
                try:
                    total = int(data.get("total"))
                except (TypeError, ValueError):
                    total = 0
                if total <= 0 or len(board_rows) >= total:
                    break
                if not page_rows or len(board_rows) == previous_count:
                    failures.append(f"{board_type}:page_{page}:pagination_stalled")
                    break
            else:
                failures.append(f"{board_type}:pagination_limit")
            rows.extend(board_rows.values())
        deduplicated: dict[str, dict[str, Any]] = {}
        for row in rows:
            key = str(row.get("board_code") or row.get("sector") or "")
            if key:
                deduplicated[key] = row
        rows = list(deduplicated.values())
        if target:
            rows = filter_sector_flow_records(rows, target)
        if failures and not rows:
            return DomainEvidence(
                self.domain,
                target or "all",
                "failed",
                source=self.source,
                error=";".join(failures),
            )
        status = "degraded" if failures else "ok" if rows else "empty"
        flags = ["as_of_fetch_date"] if rows else []
        if failures:
            flags.append("partial_board_universe")
        return DomainEvidence(
            self.domain,
            target or "all",
            status,
            rows,
            self.source,
            date.today().isoformat() if rows else "",
            quality_flags=flags,
            error=";".join(failures),
        )
