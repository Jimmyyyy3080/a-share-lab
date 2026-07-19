"""CNINFO investor-interaction evidence with personal identifiers removed."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any
from zoneinfo import ZoneInfo

from qq_bot.research_data.base import DomainEvidence


ORG_URL = "https://irm.cninfo.com.cn/newircs/index/queryKeyboardInfo"
QUESTION_URL = "https://irm.cninfo.com.cn/newircs/company/question"
DETAIL_URL = "https://irm.cninfo.com.cn/ircs/question/questionDetail?questionId={question_id}"
_EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")


def _redact(value: Any) -> str:
    text = str(value or "").strip()
    return _PHONE_RE.sub("[已脱敏]", _EMAIL_RE.sub("[已脱敏]", text))


def _timestamp(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value or "")[:19]
    if number > 10_000_000_000:
        number /= 1000.0
    return datetime.fromtimestamp(number, tz=ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S")


class InvestorInteractionAdapter:
    domain = "investor_interaction"
    source = "a-stock-data/cninfo-interaction"

    def __init__(self, session: Any, *, timeout_seconds: float = 10.0, limit: int = 50) -> None:
        self.session = session
        self.timeout_seconds = float(timeout_seconds)
        self.limit = max(1, min(int(limit), 100))

    def _post(self, url: str, **kwargs) -> dict[str, Any]:
        response = self.session.post(url, timeout=self.timeout_seconds, **kwargs)
        if int(getattr(response, "status_code", 0)) != 200:
            raise RuntimeError("http_error")
        payload = response.json()
        if not isinstance(payload, dict):
            raise RuntimeError("payload_schema_error")
        return payload

    def fetch(self, target: str = "") -> DomainEvidence:
        code = "".join(character for character in str(target or "") if character.isdigit())[-6:]
        if len(code) != 6:
            return DomainEvidence(self.domain, target, "empty", source=self.source, quality_flags=["stock_code_required"])
        try:
            org_payload = self._post(ORG_URL, params={"_t": "1"}, data={"keyWord": code})
            org_rows = org_payload.get("data") or []
            org_id = str(org_rows[0].get("secid") or "") if org_rows and isinstance(org_rows[0], dict) else ""
            if not org_id:
                return DomainEvidence(self.domain, code, "empty", source=self.source)
            question_payload = self._post(
                QUESTION_URL,
                params={
                    "_t": "1",
                    "stockcode": code,
                    "orgId": org_id,
                    "pageSize": str(self.limit),
                    "pageNum": "1",
                    "keyWord": "",
                    "startDay": "",
                    "endDay": "",
                },
            )
            rows = []
            for item in question_payload.get("rows") or []:
                if not isinstance(item, dict):
                    continue
                question_id = str(item.get("indexId") or "")
                question = _redact(item.get("mainContent"))
                answer = _redact(item.get("attachedContent"))
                if not question and not answer:
                    continue
                rows.append(
                    {
                        "record_type": "investor_interaction",
                        "code": str(item.get("stockCode") or code).zfill(6),
                        "name": str(item.get("companyShortName") or ""),
                        "question": question,
                        "answer": answer,
                        "answered": bool(answer),
                        "question_date": _timestamp(item.get("pubDate")),
                        "answer_date": _timestamp(item.get("attachedPubDate") or item.get("updateDate")),
                        "source_link": DETAIL_URL.format(question_id=question_id) if question_id else "",
                    }
                )
        except Exception as exc:
            return DomainEvidence(self.domain, code, "failed", source=self.source, error=type(exc).__name__)
        as_of = max((str(row.get("answer_date") or row.get("question_date") or "")[:10] for row in rows), default="")
        return DomainEvidence(
            self.domain,
            code,
            "ok" if rows else "empty",
            rows,
            self.source,
            as_of,
            quality_flags=["company_context_not_causality"],
        )
