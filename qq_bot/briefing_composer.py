"""Date-consistent evidence and narratives for scheduled QQ briefings."""

from __future__ import annotations

from datetime import datetime
import json
import re
from typing import Any

from qq_bot.compliance import contains_banned_words
from qq_bot.config import OUTPUTS_DIR
from qq_bot.data_service import query_current_watchlist


_NUMBER_RE = re.compile(r"(?<![A-Za-z])[-+]?\d+(?:\.\d+)?")
_REQUIRED_DOMAINS = (
    "market_structure",
    "market_sentiment",
    "sector_flows",
    "strong_stocks",
    "watchlist",
    "freshness",
)


class DefaultBriefingServices:
    def __init__(self, *, calendar: Any, registry: Any) -> None:
        self.calendar = calendar
        self.registry = registry

    @staticmethod
    def _dated(value: dict[str, Any], target: str) -> dict[str, Any]:
        return {**value, "as_of": str(value.get("as_of") or value.get("latest_trade_date") or target)[:10]}

    def _tool(self, name: str, target: str = "") -> tuple[dict[str, Any], str]:
        try:
            result = self.registry.run(name, target)
        except Exception:
            return {}, ""
        if str(getattr(result, "status", "")) not in {"ok", "degraded"}:
            return {}, ""
        data = getattr(result, "data", {}) or {}
        return (dict(data) if isinstance(data, dict) else {}), str(getattr(result, "latest_trade_date", "") or "")[:10]

    def market_structure(self, target: str) -> dict[str, Any]:
        from qq_bot.data_service import query_market_index

        return self._dated(query_market_index(), target)

    def market_sentiment(self, target: str) -> dict[str, Any]:
        data, as_of = self._tool("market_sentiment")
        return self._dated({**data, "as_of": as_of or target}, target)

    def sector_flows(self, target: str) -> list[dict[str, Any]]:
        from qq_bot.data_service import query_sector_ranking

        data, as_of = self._tool("sector_flow")
        records = data.get("records") or []
        rows = [
            {
                "name": item.get("sector") or item.get("name"),
                "change_pct": item.get("change_pct"),
                "main_flow_1d_yi": (
                    float(item.get("main_net_yuan")) / 100_000_000
                    if item.get("main_net_yuan") is not None
                    else item.get("main_flow_1d_yi")
                ),
                "as_of": str(item.get("as_of") or as_of or target)[:10],
            }
            for item in records
            if isinstance(item, dict) and (item.get("sector") or item.get("name"))
        ]
        if not rows:
            rows = [
                {**item, "as_of": target}
                for item in query_sector_ranking(8, target_date=target)
            ]
        return rows[:8]

    def strong_stocks(self, target: str) -> list[dict[str, Any]]:
        from qq_bot.data_service import query_close_review_snapshot

        data, as_of = self._tool("strong_stocks", target)
        records = data.get("records") or []
        rows = [
            {**dict(item), "as_of": str(item.get("as_of") or as_of or target)[:10]}
            for item in records
            if isinstance(item, dict)
        ]
        if not rows:
            snapshot = query_close_review_snapshot(target_date=target)
            rows = [
                {**item, "theme": item.get("theme") or item.get("sector"), "as_of": target}
                for item in snapshot.get("picks") or []
                if isinstance(item, dict)
            ]
        return rows[:8]

    def northbound(self, target: str) -> dict[str, Any]:
        data, as_of = self._tool("northbound_flow", target)
        records = data.get("records") or []
        row = dict(records[-1]) if records and isinstance(records[-1], dict) else {}
        return self._dated({**row, "as_of": as_of or target}, target)

    def dragon_tiger(self, target: str) -> list[dict[str, Any]]:
        data, as_of = self._tool("dragon_tiger", target)
        return [
            {**dict(item), "as_of": str(item.get("as_of") or as_of or target)[:10]}
            for item in data.get("records") or []
            if isinstance(item, dict)
        ][:8]

    def watchlist_changes(self, target: str) -> dict[str, Any]:
        rows = query_current_watchlist(target)
        diagnostics_path = OUTPUTS_DIR / "watchlist_refresh_diagnostics.json"
        diagnostics: dict[str, Any] = {}
        if diagnostics_path.exists():
            try:
                loaded = json.loads(diagnostics_path.read_text(encoding="utf-8"))
            except Exception:
                loaded = {}
            if isinstance(loaded, dict) and str(loaded.get("target_date") or "")[:10] == target:
                diagnostics = {
                    "unchanged_top_core_days": int(loaded.get("unchanged_top_core_days") or 0),
                    "warnings": [str(item) for item in loaded.get("warnings") or []],
                    "top_core": loaded.get("top_core") or [],
                }
        return {
            "as_of": target,
            "added": [item.get("name") or item.get("code") for item in rows],
            "removed": [],
            "diagnostics": diagnostics,
        }

    def freshness(self, target: str) -> dict[str, Any]:
        from qq_bot.data_service import query_data_trust_status

        trust = query_data_trust_status()
        status = "fresh" if trust.get("status") == "fresh" and str(trust.get("latest_trade_date") or "")[:10] == target else "stale"
        return {"as_of": target, "status": status}

    def overnight_catalysts(self, target: str) -> list[dict[str, Any]]:
        return []


def _domain_as_of(value: Any) -> set[str]:
    if isinstance(value, dict):
        return {str(value.get("as_of") or value.get("target_date") or "")[:10]} - {""}
    if isinstance(value, list):
        return {
            str(item.get("as_of") or item.get("target_date") or "")[:10]
            for item in value
            if isinstance(item, dict) and (item.get("as_of") or item.get("target_date"))
        }
    return set()


def _stale_domains(evidence: dict[str, Any]) -> list[str]:
    target = str(evidence.get("target_date") or "")[:10]
    stale: list[str] = []
    for name in _REQUIRED_DOMAINS:
        value = evidence.get(name)
        dates = _domain_as_of(value)
        if name == "freshness" and isinstance(value, dict) and value.get("status") != "fresh":
            stale.append(name)
        elif dates and dates != {target}:
            stale.append(name)
    return stale


def build_daily_briefing_evidence(*, target_date: str, services: Any) -> dict[str, Any]:
    target = str(target_date)[:10]
    evidence = {
        "message_kind": "daily_close",
        "target_date": target,
        "market_structure": services.market_structure(target),
        "market_sentiment": services.market_sentiment(target),
        "sector_flows": services.sector_flows(target),
        "strong_stocks": services.strong_stocks(target),
        "northbound": services.northbound(target),
        "dragon_tiger": services.dragon_tiger(target),
        "watchlist": services.watchlist_changes(target),
        "freshness": services.freshness(target),
    }
    evidence["stale_domains"] = _stale_domains(evidence)
    evidence["delivery_allowed"] = not evidence["stale_domains"]
    return evidence


def build_premarket_briefing_evidence(*, now: datetime, services: Any) -> dict[str, Any]:
    target = services.calendar.latest_completed_session(now).isoformat()
    evidence = build_daily_briefing_evidence(target_date=target, services=services)
    evidence["message_kind"] = "premarket"
    evidence["overnight_catalysts"] = services.overnight_catalysts(target)
    return evidence


def _numbers(value: Any) -> set[float]:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return {float(token) for token in _NUMBER_RE.findall(text)}


def _text_numbers_supported(value: Any, allowed: set[float]) -> bool:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return all(any(abs(float(token) - item) < 1e-9 for item in allowed) for token in _NUMBER_RE.findall(text))


def _fallback(evidence: dict[str, Any]) -> dict[str, Any]:
    market = evidence.get("market_structure") or {}
    sentiment = evidence.get("market_sentiment") or {}
    sectors = evidence.get("sector_flows") or []
    up = int(market.get("up_count") or 0)
    down = int(market.get("down_count") or 0)
    leading = "、".join(str(row.get("name") or "") for row in sectors[:3] if isinstance(row, dict))
    summary = (
        f"上涨家数 {up} 家、下跌家数 {down} 家，{leading or '强势方向'}承担主要盘面活跃度。"
    )
    failed = int(sentiment.get("failed_limit_count") or 0)
    judgment = "市场结构偏强，但仍要观察资金持续性。" if up >= down else "市场承接偏弱，结构性机会仍需精选。"
    if failed:
        judgment += f" 炸板 {failed} 家，说明分歧仍在。"
    return {
        "summary": summary,
        "market_judgment": judgment,
        "sector_attribution": [
            f"{row.get('name')}的涨幅、扩散与资金表现值得继续核验。"
            for row in sectors[:3]
            if isinstance(row, dict) and row.get("name")
        ],
        "watch_points": ["观察强势方向资金能否延续", "观察涨跌家数与炸板数量是否改善"],
        "fallback_used": True,
    }


def compose_briefing(evidence: dict[str, Any], *, provider: Any) -> dict[str, Any]:
    if evidence.get("stale_domains"):
        return _fallback(evidence)
    try:
        response = provider.summarize(
            {
                "question": "生成QQ每日投研简报",
                "intent": "daily_briefing" if evidence.get("message_kind") == "daily_close" else "premarket_briefing",
                "target": evidence.get("target_date"),
                "briefing": evidence,
            }
        )
        if not response.get("ok"):
            return _fallback(evidence)
        payload = json.loads(str(response.get("text") or ""))
    except (AttributeError, TypeError, ValueError, json.JSONDecodeError):
        return _fallback(evidence)
    required = ("summary", "market_judgment", "sector_attribution", "watch_points")
    if not isinstance(payload, dict) or any(not payload.get(name) for name in required):
        return _fallback(evidence)
    allowed = _numbers(evidence)
    if not _text_numbers_supported(payload, allowed):
        return _fallback(evidence)
    visible = json.dumps(payload, ensure_ascii=False)
    if contains_banned_words(visible):
        return _fallback(evidence)
    return {
        "summary": str(payload["summary"]).strip(),
        "market_judgment": str(payload["market_judgment"]).strip(),
        "sector_attribution": [str(item).strip() for item in payload["sector_attribution"] if str(item).strip()][:5],
        "watch_points": [str(item).strip() for item in payload["watch_points"] if str(item).strip()][:5],
        "fallback_used": False,
    }
