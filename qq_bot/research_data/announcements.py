"""CNINFO announcement metadata adapter."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from qq_bot.research_data.base import DomainEvidence


ORG_MAP_URL = "http://www.cninfo.com.cn/new/data/szse_stock.json"
ANNOUNCEMENT_URL = "https://www.cninfo.com.cn/new/hisAnnouncement/query"


def normalize_org_map(payload: dict[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in payload.get("stockList") or []:
        code = str(item.get("code") or "").strip()
        org_id = str(item.get("orgId") or "").strip()
        if len(code) == 6 and code.isdigit() and org_id:
            result[code] = org_id
    return result


def _date(value: Any) -> str:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value) / 1000).strftime("%Y-%m-%d")
    return str(value or "")[:10]


def normalize_announcements(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in payload.get("announcements") or []:
        announcement_id = str(item.get("announcementId") or "")
        rows.append(
            {
                "announcement_id": announcement_id,
                "title": str(item.get("announcementTitle") or ""),
                "type": str(item.get("announcementTypeName") or ""),
                "date": _date(item.get("announcementTime")),
                "url": f"https://www.cninfo.com.cn/new/disclosure/detail?annoId={announcement_id}",
                "metadata_only": True,
            }
        )
    return rows


class AnnouncementsAdapter:
    domain = "announcements"
    source = "cninfo"

    def __init__(self, session: Any, *, timeout_seconds: float = 10.0, page_size: int = 30) -> None:
        self.session = session
        self.timeout_seconds = timeout_seconds
        self.page_size = max(1, min(int(page_size), 100))
        self._org_map: dict[str, str] = {}

    def _org_id(self, code: str) -> tuple[str, bool]:
        if not self._org_map:
            response = self.session.get(
                ORG_MAP_URL,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=self.timeout_seconds,
            )
            self._org_map = normalize_org_map(response.json())
        if code in self._org_map:
            return self._org_map[code], False
        prefix = "gssh0" if code.startswith("6") else "gsbj0" if code.startswith(("4", "8")) else "gssz0"
        return f"{prefix}{code}", True

    def fetch(self, code: str) -> DomainEvidence:
        try:
            org_id, fallback = self._org_id(code)
            response = self.session.post(
                ANNOUNCEMENT_URL,
                data={
                    "stock": f"{code},{org_id}",
                    "tabName": "fulltext",
                    "pageSize": str(self.page_size),
                    "pageNum": "1",
                    "column": "",
                    "category": "",
                    "plate": "",
                    "seDate": "",
                    "searchkey": "",
                    "secid": "",
                    "sortName": "",
                    "sortType": "",
                    "isHLtitle": "true",
                },
                headers={
                    "User-Agent": "Mozilla/5.0",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Referer": "https://www.cninfo.com.cn/new/disclosure",
                    "Origin": "https://www.cninfo.com.cn",
                },
                timeout=self.timeout_seconds,
            )
            rows = normalize_announcements(response.json())
            flags = ["metadata_only"] + (["org_id_fallback"] if fallback else [])
            return DomainEvidence(
                self.domain,
                code,
                "ok" if rows else "empty",
                rows,
                self.source,
                max((item["date"] for item in rows), default=""),
                quality_flags=flags,
            )
        except Exception as exc:
            return DomainEvidence(self.domain, code, "failed", source=self.source, error=str(exc))
