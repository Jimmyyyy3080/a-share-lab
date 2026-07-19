"""Rule-based message routing for the Phase 1 QQ bot."""

from __future__ import annotations

import re
from typing import Any

try:
    import httpx
    _HTTPX_AVAILABLE = True
except ModuleNotFoundError:  # pragma: no cover - exercised by environments without httpx installed
    _HTTPX_AVAILABLE = False

    class _MissingHttpx:
        @staticmethod
        def post(*_: object, **__: object) -> object:
            raise RuntimeError("httpx is not installed")

    httpx = _MissingHttpx()

from qq_bot.agent_query import ConversationContext, build_structured_query, derive_actor_key
from qq_bot.compliance import finalize_output, finalize_paid_output
from qq_bot.config import (
    NAPCAT_HTTP_URL,
    QQ_BOT_AI_QA_ENABLED,
    QQ_BOT_RESEARCH_AGENT_V2_CANARY_ACTORS,
    QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT,
)
from qq_bot.data_service import (
    query_daily_report_status,
    query_data_trust_status,
    query_deep_analysis,
    query_last_push_status,
    query_market_sync_status,
    query_limit_up_down,
    query_market_index,
    query_realtime_source_health,
    query_rocket_candidates,
    query_sector_ranking,
    query_sector_topic,
    query_stock,
    query_today_alert_summary,
    query_watch_pool_explanation,
    query_watch_pool_trend,
    query_alert_evaluation_status,
    record_alert_feedback,
    query_alert_threshold_recommendation,
    apply_alert_threshold_recommendation,
    rollback_alert_threshold,
)
from qq_bot.entitlements import (
    EntitlementStore,
    TIER_FEATURES,
    build_access_denied_message,
    feature_for_intent,
    is_paid_tier,
    load_entitlement_store,
    record_audit,
)
from qq_bot.llm_summarizer import build_agent_reply
from qq_bot.movement_query import parse_movement_question
from qq_bot.preferences import set_report_mode
from qq_bot.query_contract import build_query_contract
from qq_bot.query_executor import build_contract_reply
from qq_bot.rollout import choose_research_path
from qq_bot.runtime_info import runtime_status
from qq_bot.response_templates import (
    format_daily_review,
    format_daily_report_status,
    format_data_unavailable_response,
    format_data_trust_status,
    format_deep_analysis,
    format_help_reply,
    format_last_push_status,
    format_market_sync_status,
    format_market_index,
    format_permission_status,
    format_realtime_source_health,
    format_report_preference,
    format_runtime_status,
    format_sector_ranking,
    format_sector_topic,
    format_stock_quote,
    format_today_alert_summary,
    format_watch_pool_explanation,
    format_watch_pool_trend,
    format_alert_evaluation_status,
    format_alert_feedback,
    format_alert_threshold_recommendation,
    format_alert_threshold_change,
    format_agent_clarification,
)


Intent = dict[str, Any]
MARKET_SENSITIVE_INTENTS = {"stock", "market", "sector", "sector_topic", "limit", "deep_analysis", "daily_picks", "research"}
AGENT_QA_FEATURES = {"qa_stock", "qa_market", "qa_sector", "qa_sector_topic", "qa_daily_picks", "qa_deep_analysis"}
_CONVERSATION_CONTEXT = ConversationContext()


def _extract_sector_topic(compact: str) -> str:
    text = re.sub(r"^(今天|今日)", "", compact)
    text = re.sub(r"(怎么看|怎么样|如何|咋样)$", "", text)
    text = re.sub(r"(板块|概念|方向|行情)$", "", text)
    return text.strip()


def parse_intent(message: str, *, resolver: Any | None = None) -> Intent:
    """Parse user text into a simple rule-based intent."""
    text = str(message or "").strip()
    compact = re.sub(r"\s+", "", text)
    if not compact:
        return {"type": "help", "target": "", "raw": text}

    if re.match(r"^(帮助|菜单|功能|help|\?)$", compact, flags=re.IGNORECASE):
        return {"type": "help", "target": "", "raw": text}
    if compact in {"我的权限", "权限", "当前权限"}:
        return {"type": "permission_status", "target": "", "raw": text}
    if compact in {"版本状态", "运行版本", "机器人版本"}:
        return {"type": "runtime_status", "target": "", "raw": text}
    if compact in {"数据状态", "数据可信", "数据可信状态"}:
        return {"type": "data_status", "target": "", "raw": text}
    if compact in {"今日报告状态", "日报状态", "报告状态"}:
        return {"type": "daily_report_status", "target": "", "raw": text}
    if compact in {"今日预警摘要", "预警摘要", "今天预警摘要"}:
        return {"type": "today_alert_summary", "target": "", "raw": text}
    if compact in {"最近一次推送状态", "最近推送状态", "推送状态"}:
        return {"type": "last_push_status", "target": "", "raw": text}
    if compact in {"最近同步状态", "收盘同步状态", "行情同步状态"}:
        return {"type": "market_sync_status", "target": "", "raw": text}
    if compact in {"观察池变化趋势", "观察池趋势", "观察池变化"}:
        return {"type": "watch_pool_trend", "target": "", "raw": text}
    if compact in {"数据源健康状态", "数据源状态", "实时数据源状态", "数据源新鲜度", "数据新鲜度"}:
        return {"type": "realtime_source_health", "target": "", "raw": text}
    feedback_match = re.match(r"^预警(有用|无效)([0-9a-fA-F]{16})$", compact)
    if feedback_match:
        return {
            "type": "alert_feedback",
            "target": feedback_match.group(2).lower(),
            "label": "useful" if feedback_match.group(1) == "有用" else "invalid",
            "raw": text,
        }
    if compact == "预警评测状态":
        return {"type": "alert_evaluation_status", "target": "", "raw": text}
    if compact == "预警阈值建议":
        return {"type": "alert_threshold_recommendation", "target": "", "raw": text}
    apply_match = re.match(r"^应用预警阈值建议([0-9a-fA-F]{12})$", compact)
    if apply_match:
        return {"type": "alert_threshold_apply", "target": apply_match.group(1).lower(), "raw": text}
    if compact == "回滚预警阈值":
        return {"type": "alert_threshold_rollback", "target": "", "raw": text}
    if compact in {"报告摘要版", "日报摘要版"}:
        return {"type": "report_preference", "target": "summary", "raw": text}
    if compact in {"报告完整版", "日报完整版"}:
        return {"type": "report_preference", "target": "full", "raw": text}
    if re.match(r"^(财报|公告|资金|行业|研报)(呢|怎么看|怎么样)?$", compact):
        return {"type": "deep_analysis", "target": "", "raw": text}
    if re.match(r"^跟.+比呢$", compact) or re.search(r"(它|这个|该股|这只).*(公告|财报|资金|行业|研报)", compact):
        return {"type": "deep_analysis", "target": "", "raw": text}
    if re.match(r"^(全面分析|综合分析).+$", compact) or re.search(r".+(公告|财报|资金|行业|研报)(怎么看|怎么样|如何|咋样|呢)?$", compact):
        return {"type": "deep_analysis", "target": "", "raw": text}
    realtime_match = re.match(r"^(?:实时|行情)((?:6|0|3|4|8)\d{5})$", compact)
    if realtime_match:
        return {"type": "realtime_quote", "target": realtime_match.group(1), "raw": text}
    realtime_suffix_match = re.match(r"^((?:6|0|3|4|8)\d{5})(?:现在多少钱|实时行情|实时股价|现价|价格)$", compact)
    if realtime_suffix_match:
        return {"type": "realtime_quote", "target": realtime_suffix_match.group(1), "raw": text}
    realtime_name_match = re.match(r"^(?:实时|行情)(.+)$", compact) or re.match(
        r"^(.+?)(?:现在多少钱|实时行情|实时股价|现价|价格)$", compact
    )
    if realtime_name_match:
        preview = build_structured_query(text)
        return {
            "type": "realtime_quote",
            "target": str(preview.get("target") or realtime_name_match.group(1)),
            "raw": text,
        }
    order_book_match = re.match(r"^盘口((?:6|0|3|4|8)\d{5})$", compact)
    if order_book_match:
        return {"type": "order_book", "target": order_book_match.group(1), "raw": text}
    explain_match = re.match(r"^(解释|为什么进观察池)(.+)$", compact)
    if explain_match:
        return {"type": "watch_pool_explain", "target": explain_match.group(2), "raw": text}
    if compact == "观察池解释":
        return {"type": "watch_pool_explain", "target": "", "raw": text}
    if compact not in {"板块", "概念", "行业", "热点"}:
        contract = build_query_contract(text, resolver=resolver)
        contract_required = len(contract.query_units) > 1 or any(
            {
                "comparison",
                "leader_identification",
                "buyability",
                "invalidation",
                "catalyst",
                "capital_flow",
            }
            & set(unit.intents)
            for unit in contract.query_units
        )
        if contract_required:
            unit = contract.query_units[0]
            movement_question = parse_movement_question(compact)
            if (
                movement_question
                and len(contract.query_units) == 1
                and not (
                    {"comparison", "leader_identification", "buyability", "invalidation"}
                    & set(unit.intents)
                )
            ):
                return {
                    "type": "deep_analysis",
                    "target": movement_question.subject,
                    "raw": text,
                    "query_contract": contract.to_dict(),
                }
            return {
                "type": "research",
                "target": unit.subject.code or unit.subject.canonical_id or unit.subject.name,
                "raw": text,
                "query_contract": contract.to_dict(),
            }
    movement_question = parse_movement_question(compact)
    if movement_question:
        return {"type": "deep_analysis", "target": movement_question.subject, "raw": text}
    if re.search(r"(大盘|指数|市场|上证)", compact):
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
    if "观察池" in compact:
        return {"type": "daily_picks", "target": "", "raw": text}
    if re.match(r"^(6|0|3|4|8)\d{5}$", compact):
        return {"type": "stock", "target": compact, "raw": text}
    stock_q = re.match(r"^((?:6|0|3|4|8)\d{5})(怎么看|怎么样|如何|咋样|风险大吗|今天怎么样|呢)$", compact)
    if stock_q:
        return {"type": "stock", "target": stock_q.group(1), "raw": text}
    verify_q = re.match(r"^((?:6|0|3|4|8)\d{5})是(.+?)吗?$", compact)
    if verify_q:
        return {"type": "stock", "target": verify_q.group(1), "raw": text}
    what_q = re.match(r"^((?:6|0|3|4|8)\d{5})是什(么股票|么股|么)$", compact)
    if what_q:
        return {"type": "stock", "target": what_q.group(1), "raw": text}
    if re.match(r"^[\u4e00-\u9fa5]{2,6}$", compact) and query_stock(compact):
        return {"type": "stock", "target": compact, "raw": text}
    if re.search(r"(怎么看|怎么样|如何|咋样)$", compact):
        topic = _extract_sector_topic(compact)
        if topic and not query_stock(topic):
            return {"type": "sector_topic", "target": topic, "raw": text}
    preview = build_structured_query(text)
    if preview.get("intent") == "stock_deep_analysis":
        return {
            "type": "deep_analysis",
            "target": str(preview.get("target") or compact),
            "raw": text,
        }
    if preview.get("intent") == "clarification":
        return {"type": "deep_analysis", "target": compact, "raw": text}
    if preview.get("intent") == "sector_topic":
        return {"type": "sector_topic", "target": str(preview.get("topic") or compact), "raw": text}
    return {"type": "help", "target": "", "raw": text}


def check_permission(
    user_id: int,
    feature: str,
    *,
    target_type: str | None = None,
    target_id: int | None = None,
    entitlement_store: EntitlementStore | None = None,
) -> tuple[bool, str]:
    """Check feature access.

    Calls without a target keep the historical local-read compatibility path.
    Runtime message handling passes a target and uses the entitlement store.
    """
    if target_type is None or target_id is None:
        return True, ""
    store = entitlement_store or load_entitlement_store()
    feature_name = feature_for_intent(feature)
    tier = store.tier_for(target_type, target_id)
    if store.is_allowed(target_type, target_id, feature_name):
        return True, ""
    return False, finalize_output(build_access_denied_message(feature_name, tier))


def handle_stock_query(target: str) -> str:
    """查个股行情 — Phase 2 问答优先走本地可信 artifacts。"""
    trust = query_data_trust_status()
    data = query_stock(target) or {}
    if data:
        data["data_trust_status"] = trust
    return format_stock_quote(data)


def handle_index_query() -> str:
    data = query_market_index()
    data["data_trust_status"] = query_data_trust_status()
    return format_market_index(data)


def handle_sector_query() -> str:
    """板块排名 — Phase 2 问答优先走本地可信 artifacts。"""
    trust = query_data_trust_status()
    return format_sector_ranking(query_sector_ranking(10), trust)


def handle_sector_topic_query(topic: str) -> str:
    trust = query_data_trust_status()
    data = query_sector_topic(topic)
    data["data_trust_status"] = trust
    return format_sector_topic(data)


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
            "data_trust_status": query_data_trust_status(),
        }
    )


def handle_deep_analysis(target: str) -> str:
    data = query_deep_analysis(target)
    if data:
        data["data_trust_status"] = query_data_trust_status()
    return format_deep_analysis(data)


def handle_daily_picks() -> str:
    """今日观察 — Phase 2 问答优先走本地可信 artifacts。"""
    trust = query_data_trust_status()
    rockets = query_rocket_candidates()[:3]
    return format_daily_review(
        {
            "latest_trade_date": query_market_index().get("latest_trade_date"),
            "market": query_market_index(),
            "sectors": query_sector_ranking(3),
            "picks": rockets,
            "signal_summary": f"本地观察池候选 {len(rockets)} 条，具体以标准股票池和人工复核为准。",
            "data_trust_status": trust,
        }
    )


def build_reply(intent: Intent) -> str:
    kind = intent.get("type", "help")
    target = intent.get("target", "")
    if kind in MARKET_SENSITIVE_INTENTS:
        trust = query_data_trust_status()
        if trust.get("status") in {"stale", "failed"} or not trust.get("official_push_allowed", False):
            title = {
                "stock": "个股查询",
                "market": "市场问答",
                "sector": "板块问答",
                "sector_topic": f"{target or '主题'}方向问答",
                "limit": "涨跌停问答",
                "deep_analysis": "个股深度观察",
                "daily_picks": "观察池问答",
            }.get(kind, "数据状态提示")
            return format_data_unavailable_response(title, trust)
    if kind == "stock":
        return handle_stock_query(target)
    if kind == "market":
        return handle_index_query()
    if kind == "sector":
        return handle_sector_query()
    if kind == "sector_topic":
        return handle_sector_topic_query(target)
    if kind == "limit":
        return handle_limit_query()
    if kind == "deep_analysis":
        return handle_deep_analysis(target)
    if kind == "daily_picks":
        return handle_daily_picks()
    return format_help_reply()


def _feature_labels_for_tier(tier: str) -> list[str]:
    features = TIER_FEATURES.get(tier, set())
    if "*" in features:
        return ["全部当前功能"]
    return sorted(str(feature) for feature in features)


def send_message(
    target_type: str,
    target_id: int,
    message: str,
    *,
    debug: bool = True,
    timeout: float = 5.0,
    feature_name: str = "unknown",
    tier: str = "free_trial",
    data_status: str = "",
    audit_log_path: str | None = None,
    guardrail_action: str = "",
    guardrail_reasons: list[str] | None = None,
) -> bool:
    """Send a message through NapCat HTTP API.

    In debug mode this only validates the target and prints a compact log line.
    """
    if target_type not in {"group", "private"}:
        return False
    sent = False
    if debug:
        print(f"[qq_bot.debug] {target_type}:{target_id} {message[:80]}")
        sent = True
    else:
        if not _HTTPX_AVAILABLE:
            record_audit(
                target_type=target_type,
                target_id=int(target_id),
                feature_name=feature_name,
                tier=tier,
                data_status=data_status,
                send_result=False,
                audit_log_path=audit_log_path,
                guardrail_action=guardrail_action,
                guardrail_reasons=guardrail_reasons,
            )
            return False
        endpoint = "send_group_msg" if target_type == "group" else "send_private_msg"
        payload_key = "group_id" if target_type == "group" else "user_id"
        try:
            response = httpx.post(
                f"{NAPCAT_HTTP_URL.rstrip('/')}/{endpoint}",
                json={payload_key: int(target_id), "message": message},
                timeout=timeout,
            )
            sent = response.status_code == 200
        except Exception:
            sent = False
    record_audit(
        target_type=target_type,
        target_id=int(target_id),
        feature_name=feature_name,
        tier=tier,
        data_status=data_status,
        send_result=sent,
        audit_log_path=audit_log_path,
        guardrail_action=guardrail_action,
        guardrail_reasons=guardrail_reasons,
    )
    return sent


def _audit_data_status(kind: str) -> str:
    if kind not in MARKET_SENSITIVE_INTENTS and kind not in {
        "data_status",
        "daily_report_status",
        "watch_pool_explain",
        "today_alert_summary",
        "watch_pool_trend",
        "realtime_source_health",
    }:
        return ""
    try:
        return str(query_data_trust_status().get("status") or "")
    except Exception:
        return "unknown"


def _reply_for_entitlement(
    intent: Intent,
    target_type: str,
    target_id: int,
    *,
    entitlement_store: EntitlementStore | None = None,
    actor_key: str = "",
) -> tuple[str, bool, str, str]:
    store = entitlement_store or load_entitlement_store()
    kind = intent.get("type", "help")
    feature_name = feature_for_intent(kind)
    tier = store.tier_for(target_type, target_id)
    if not store.is_allowed(target_type, target_id, feature_name):
        return finalize_output(build_access_denied_message(feature_name, tier)), False, feature_name, tier
    if kind == "permission_status":
        reply = format_permission_status(tier, _feature_labels_for_tier(tier))
    elif kind == "runtime_status":
        reply = format_runtime_status(runtime_status())
    elif kind == "data_status":
        reply = finalize_output("📊 【数据状态】\n" + format_data_trust_status(query_data_trust_status()))
    elif kind == "daily_report_status":
        reply = format_daily_report_status(query_daily_report_status(), limited=tier == "free_trial")
    elif kind == "today_alert_summary":
        reply = format_today_alert_summary(query_today_alert_summary())
    elif kind == "last_push_status":
        reply = format_last_push_status(query_last_push_status())
    elif kind == "market_sync_status":
        reply = format_market_sync_status(query_market_sync_status())
    elif kind == "watch_pool_trend":
        reply = format_watch_pool_trend(query_watch_pool_trend())
    elif kind == "realtime_source_health":
        reply = format_realtime_source_health(query_realtime_source_health())
    elif kind == "alert_feedback":
        reply = format_alert_feedback(
            record_alert_feedback(
                event_id=intent.get("target", ""),
                label=intent.get("label", ""),
                target_type=target_type,
                target_id=target_id,
                user_id=target_id,
                tier=tier,
            )
        )
    elif kind == "alert_evaluation_status":
        reply = format_alert_evaluation_status(query_alert_evaluation_status())
    elif kind == "alert_threshold_recommendation":
        reply = format_alert_threshold_recommendation(query_alert_threshold_recommendation())
    elif kind == "alert_threshold_apply":
        reply = format_alert_threshold_change(apply_alert_threshold_recommendation(intent.get("target", ""), tier=tier))
    elif kind == "alert_threshold_rollback":
        reply = format_alert_threshold_change(rollback_alert_threshold(tier=tier))
    elif kind == "report_preference":
        mode = set_report_mode(target_type, target_id, intent.get("target", "full"))
        reply = format_report_preference(mode)
    elif kind == "watch_pool_explain":
        reply = format_watch_pool_explanation(query_watch_pool_explanation(intent.get("target", "")))
    if QQ_BOT_AI_QA_ENABLED and feature_name in AGENT_QA_FEATURES:
        v2_partial_analysis = kind in MARKET_SENSITIVE_INTENTS and choose_research_path(
            QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT,
            actor_key,
            QQ_BOT_RESEARCH_AGENT_V2_CANARY_ACTORS,
        ).send_v2
        if kind in MARKET_SENSITIVE_INTENTS and not v2_partial_analysis:
            trust = query_data_trust_status()
            if trust.get("status") in {"stale", "failed"} or not trust.get("official_push_allowed", False):
                return format_data_unavailable_response("AI研究问答", trust), True, feature_name, tier
        context_key = (target_type, target_id, actor_key or "shared")
        contract = build_query_contract(
            intent.get("raw", ""),
            context=_CONVERSATION_CONTEXT,
            context_key=context_key,
        )
        if contract.query_units and not (
            len(contract.query_units) == 1
            and contract.query_units[0].status == "clarification_required"
        ):
            reply = build_contract_reply(
                contract,
                reply_builder=build_agent_reply,
                actor_key=actor_key,
            ).text
        else:
            # Preserve the mature single-turn ambiguity/resume path while Query
            # Contract handles every resolved and multi-question request.
            query = build_structured_query(
                intent.get("raw", ""),
                context=_CONVERSATION_CONTEXT,
                context_key=context_key,
            )
            if query.get("intent") == "help" and contract.query_units:
                reply = build_contract_reply(
                    contract,
                    reply_builder=build_agent_reply,
                    actor_key=actor_key,
                ).text
            else:
                reply = (
                    format_agent_clarification(query)
                    if query.get("intent") == "clarification"
                    else build_agent_reply(query, actor_key=actor_key)
                )
    elif "reply" not in locals():
        reply = build_reply(intent)
    if is_paid_tier(tier) and feature_name != "help":
        reply = finalize_paid_output(reply)
    return reply, True, feature_name, tier


def _event_target(event: dict[str, Any]) -> tuple[str, int] | None:
    message_type = event.get("message_type")
    if message_type == "group" and event.get("group_id") is not None:
        return "group", int(event["group_id"])
    if message_type == "private" and event.get("user_id") is not None:
        return "private", int(event["user_id"])
    return None


def handle_message(
    event: dict[str, Any],
    *,
    send: bool = True,
    debug: bool = True,
    entitlement_store: EntitlementStore | None = None,
) -> dict[str, Any]:
    """Handle one NapCat message event and optionally send the reply."""
    raw_message = str(event.get("raw_message") or event.get("message") or "")
    user_id = int(event.get("user_id") or 0)
    intent = parse_intent(raw_message)
    sent = False
    target = _event_target(event)
    permission_target = target or ("private", user_id)
    reply, allowed, feature_name, tier = _reply_for_entitlement(
        intent,
        permission_target[0],
        permission_target[1],
        entitlement_store=entitlement_store,
        actor_key=derive_actor_key(f"{permission_target[0]}:{user_id}"),
    )
    data_status = _audit_data_status(intent.get("type", "help"))
    if send and target:
        sent = send_message(
            target[0],
            target[1],
            reply,
            debug=debug,
            feature_name=feature_name,
            tier=tier,
            data_status=data_status,
        )
    return {
        "intent": intent,
        "reply": reply,
        "allowed": allowed,
        "feature_name": feature_name,
        "tier": tier,
        "sent": sent,
        "target": {"type": target[0], "id": target[1]} if target else None,
    }
