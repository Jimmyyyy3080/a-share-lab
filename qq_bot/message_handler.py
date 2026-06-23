"""Rule-based message routing for the Phase 1 QQ bot."""

from __future__ import annotations

import re
from typing import Any

import httpx

from qq_bot.config import NAPCAT_HTTP_URL
from qq_bot.data_service import (
    query_deep_analysis,
    query_limit_up_down,
    query_market_index,
    query_rocket_candidates,
    query_sector_ranking,
    query_stock,
)
from qq_bot.response_templates import (
    format_daily_review,
    format_deep_analysis,
    format_help_reply,
    format_market_index,
    format_rocket_alert,
    format_sector_ranking,
    format_stock_quote,
)


Intent = dict[str, str]


def parse_intent(message: str) -> Intent:
    """Parse user text into a simple rule-based intent."""
    text = str(message or "").strip()
    compact = re.sub(r"\s+", "", text)
    if not compact:
        return {"type": "help", "target": "", "raw": text}

    if re.match(r"^(帮助|菜单|功能|help|\?)$", compact, flags=re.IGNORECASE):
        return {"type": "help", "target": "", "raw": text}
    if re.match(r"^(大盘|指数|市场|上证|今天大盘)", compact):
        return {"type": "market", "target": "", "raw": text}
    if re.match(r"^(板块|概念|行业|热点)", compact):
        return {"type": "sector", "target": "", "raw": text}
    if re.match(r"^(涨停|跌停|封板|连板)", compact):
        return {"type": "limit", "target": "", "raw": text}
    match = re.match(r"^(分析|深度|详细|报告)(.+)$", compact)
    if match:
        return {"type": "deep_analysis", "target": match.group(2), "raw": text}
    if re.match(r"^(选股|关注|观察|信号)", compact):
        return {"type": "daily_picks", "target": "", "raw": text}
    if re.match(r"^(6|0|3|4|8)\d{5}$", compact):
        return {"type": "stock", "target": compact, "raw": text}
    if re.match(r"^[\u4e00-\u9fa5]{2,6}$", compact):  # 中文名称不分先后，直接交给 query_stock
        return {"type": "stock", "target": compact, "raw": text}
    return {"type": "help", "target": "", "raw": text}


def check_permission(user_id: int, feature: str) -> tuple[bool, str]:
    """Phase 1 keeps all local read-only features open."""
    return True, ""


def handle_stock_query(target: str) -> str:
    return format_stock_quote(query_stock(target) or {})


def handle_index_query() -> str:
    return format_market_index(query_market_index())


def handle_sector_query() -> str:
    return format_sector_ranking(query_sector_ranking(10))


def handle_limit_query() -> str:
    payload = query_limit_up_down()
    note = payload.get("note") or "当前暂无涨跌停明细。"
    return format_daily_review(
        {
            "latest_trade_date": payload.get("latest_trade_date"),
            "market": query_market_index(),
            "sectors": query_sector_ranking(3),
            "picks": [],
            "signal_summary": note,
        }
    )


def handle_deep_analysis(target: str) -> str:
    return format_deep_analysis(query_deep_analysis(target))


def handle_daily_picks() -> str:
    rockets = query_rocket_candidates()[:3]
    return format_daily_review(
        {
            "latest_trade_date": query_market_index().get("latest_trade_date"),
            "market": query_market_index(),
            "sectors": query_sector_ranking(3),
            "picks": rockets,
            "signal_summary": f"本地观察池候选 {len(rockets)} 条，具体以标准股票池和人工复核为准。",
        }
    )


def build_reply(intent: Intent) -> str:
    kind = intent.get("type", "help")
    target = intent.get("target", "")
    if kind == "stock":
        return handle_stock_query(target)
    if kind == "market":
        return handle_index_query()
    if kind == "sector":
        return handle_sector_query()
    if kind == "limit":
        return handle_limit_query()
    if kind == "deep_analysis":
        return handle_deep_analysis(target)
    if kind == "daily_picks":
        return handle_daily_picks()
    return format_help_reply()


def send_message(target_type: str, target_id: int, message: str, *, debug: bool = True, timeout: float = 5.0) -> bool:
    """Send a message through NapCat HTTP API.

    In debug mode this only validates the target and prints a compact log line.
    """
    if target_type not in {"group", "private"}:
        return False
    if debug:
        print(f"[qq_bot.debug] {target_type}:{target_id} {message[:80]}")
        return True
    endpoint = "send_group_msg" if target_type == "group" else "send_private_msg"
    payload_key = "group_id" if target_type == "group" else "user_id"
    try:
        response = httpx.post(
            f"{NAPCAT_HTTP_URL.rstrip('/')}/{endpoint}",
            json={payload_key: int(target_id), "message": message},
            timeout=timeout,
        )
        return response.status_code == 200
    except Exception:
        return False


def _event_target(event: dict[str, Any]) -> tuple[str, int] | None:
    message_type = event.get("message_type")
    if message_type == "group" and event.get("group_id") is not None:
        return "group", int(event["group_id"])
    if message_type == "private" and event.get("user_id") is not None:
        return "private", int(event["user_id"])
    return None


def handle_message(event: dict[str, Any], *, send: bool = True, debug: bool = True) -> dict[str, Any]:
    """Handle one NapCat message event and optionally send the reply."""
    raw_message = str(event.get("raw_message") or event.get("message") or "")
    user_id = int(event.get("user_id") or 0)
    intent = parse_intent(raw_message)
    allowed, reason = check_permission(user_id, intent.get("type", ""))
    reply = build_reply(intent) if allowed else reason
    sent = False
    target = _event_target(event)
    if send and target:
        sent = send_message(target[0], target[1], reply, debug=debug)
    return {
        "intent": intent,
        "reply": reply,
        "sent": sent,
        "target": {"type": target[0], "id": target[1]} if target else None,
    }
