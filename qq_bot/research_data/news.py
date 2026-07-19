"""Eastmoney stock-news and fast-news adapters."""

from __future__ import annotations

import html
import json
import re
import uuid
from typing import Any

from qq_bot.research_data.base import DomainEvidence


STOCK_NEWS_URL = "https://search-api-web.eastmoney.com/search/jsonp"
GLOBAL_NEWS_URL = "https://np-weblist.eastmoney.com/comm/web/getFastNewsList"


def _strip_html(value: Any) -> str:
    text = html.unescape(str(value or ""))
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text)).strip()


def _parse_jsonp(text: str) -> dict[str, Any]:
    body = str(text or "").strip()
    match = re.match(r"^[^(]*\((.*)\)\s*;?$", body, re.S)
    if match:
        body = match.group(1)
    return json.loads(body)


def normalize_stock_news(payload: dict[str, Any]) -> list[dict[str, Any]]:
    result = payload.get("result") or {}
    items = result.get("cmsArticleWebOld") or []
    if isinstance(items, dict):
        items = items.get("data") or items.get("list") or []
    rows: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = _strip_html(item.get("title"))
        if not title:
            continue
        rows.append(
            {
                "record_type": "stock_news",
                "title": title,
                "summary": _strip_html(item.get("content") or item.get("summary")),
                "date": str(item.get("date") or item.get("showTime") or item.get("publishTime") or "")[:19],
                "media": str(item.get("mediaName") or item.get("source") or ""),
                "url": str(item.get("url") or item.get("articleUrl") or ""),
            }
        )
    return rows


def normalize_stock_news_jsonp(text: str) -> list[dict[str, Any]]:
    return normalize_stock_news(_parse_jsonp(text))


def normalize_global_news(payload: dict[str, Any]) -> list[dict[str, Any]]:
    items = ((payload.get("data") or {}).get("fastNewsList") or [])
    rows: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = _strip_html(item.get("title"))
        if not title:
            continue
        rows.append(
            {
                "record_type": "global_fast_news",
                "title": title,
                "summary": _strip_html(item.get("summary") or item.get("content")),
                "date": str(item.get("showTime") or item.get("publishTime") or "")[:19],
                "url": str(item.get("url") or item.get("shareUrl") or ""),
            }
        )
    return rows


class StockNewsAdapter:
    domain = "stock_news"
    source = "a-stock-data/eastmoney-stock-news"

    def __init__(self, requester: Any, *, page_size: int = 10) -> None:
        self.requester = requester
        self.page_size = max(1, min(int(page_size), 30))

    def fetch(self, code: str) -> DomainEvidence:
        code = str(code or "").strip()
        try:
            text = self.requester.get_text(
                STOCK_NEWS_URL,
                params={
                    "cb": "jQuery_news",
                    "param": json.dumps(
                        {
                            "uid": "",
                            "keyword": code,
                            "type": ["cmsArticleWebOld"],
                            "client": "web",
                            "clientType": "web",
                            "clientVersion": "curr",
                            "param": {
                                "cmsArticleWebOld": {
                                    "searchScope": "default",
                                    "sort": "default",
                                    "pageIndex": 1,
                                    "pageSize": self.page_size,
                                    "preTag": "",
                                    "postTag": "",
                                }
                            },
                        },
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                },
                headers={"Referer": "https://so.eastmoney.com/"},
            )
            rows = normalize_stock_news_jsonp(text)
        except Exception as exc:
            return DomainEvidence(self.domain, code, "failed", source=self.source, error=type(exc).__name__)
        as_of = max((str(item.get("date") or "") for item in rows), default="")
        return DomainEvidence(self.domain, code, "ok" if rows else "empty", rows, self.source, as_of)


class GlobalNewsAdapter:
    domain = "global_news"
    source = "a-stock-data/eastmoney-global-news"

    def __init__(self, requester: Any, *, page_size: int = 20) -> None:
        self.requester = requester
        self.page_size = max(1, min(int(page_size), 100))

    def fetch(self, target: str = "") -> DomainEvidence:
        topic = str(target or "global").strip() or "global"
        try:
            payload = self.requester.get_json(
                GLOBAL_NEWS_URL,
                params={
                    "client": "web",
                    "biz": "web_724",
                    "fastColumn": "102",
                    "sortEnd": "",
                    "pageSize": str(self.page_size),
                    "req_trace": uuid.uuid4().hex,
                },
                headers={"Referer": "https://kuaixun.eastmoney.com/"},
            )
            rows = normalize_global_news(payload)
        except Exception as exc:
            return DomainEvidence(self.domain, topic, "failed", source=self.source, error=type(exc).__name__)
        as_of = max((str(item.get("date") or "") for item in rows), default="")
        return DomainEvidence(self.domain, topic, "ok" if rows else "empty", rows, self.source, as_of)
