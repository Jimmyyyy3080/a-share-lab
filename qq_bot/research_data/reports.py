"""Eastmoney research-report metadata adapter; PDF download is intentionally absent."""

from __future__ import annotations

from typing import Any

from qq_bot.research_data.base import DomainEvidence


REPORT_URL = "https://reportapi.eastmoney.com/report/list"


def _number(value: Any) -> float | None:
    try:
        return None if value in (None, "", "-") else float(value)
    except (TypeError, ValueError):
        return None


def normalize_reports(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for item in payload.get("data") or []:
        rows.append(
            {
                "record_type": "research_report_metadata",
                "title": str(item.get("title") or ""),
                "publish_date": str(item.get("publishDate") or "")[:10],
                "organization": str(item.get("orgSName") or ""),
                "info_code": str(item.get("infoCode") or ""),
                "rating": str(item.get("emRatingName") or ""),
                "industry": str(item.get("indvInduName") or ""),
                "eps_forecast": {
                    "this_year": _number(item.get("predictThisYearEps")),
                    "next_year": _number(item.get("predictNextYearEps")),
                    "next_two_year": _number(item.get("predictNextTwoYearEps")),
                },
                "metadata_only": True,
            }
        )
    return rows


class ReportsAdapter:
    domain = "reports"
    source = "eastmoney_report_metadata"

    def __init__(self, requester: Any, *, page_size: int = 30) -> None:
        self.requester = requester
        self.page_size = max(1, min(int(page_size), 100))

    def fetch(self, code: str) -> DomainEvidence:
        try:
            payload = self.requester.get_json(
                REPORT_URL,
                params={
                    "industryCode": "*", "pageSize": str(self.page_size), "industry": "*", "rating": "*",
                    "ratingChange": "*", "beginTime": "2000-01-01", "endTime": "2030-01-01",
                    "pageNo": "1", "fields": "", "qType": "0", "orgCode": "", "code": code,
                    "rcode": "", "p": "1", "pageNum": "1", "pageNumber": "1",
                },
                headers={"Referer": "https://data.eastmoney.com/"},
            )
            rows = normalize_reports(payload)
            return DomainEvidence(
                self.domain,
                code,
                "ok" if rows else "empty",
                rows,
                self.source,
                max((item["publish_date"] for item in rows), default=""),
                quality_flags=["metadata_only", "pdf_download_disabled"],
            )
        except Exception as exc:
            return DomainEvidence(self.domain, code, "failed", source=self.source, error=str(exc))
