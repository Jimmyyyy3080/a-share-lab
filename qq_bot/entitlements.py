"""Local subscription entitlement and audit helpers for the QQ bot."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
import json
import os
from pathlib import Path
from typing import Any

from qq_bot.config import QQ_BOT_AUDIT_LOG_DIR, QQ_BOT_AUDIT_LOG_PATH, QQ_BOT_ENTITLEMENTS_PATH


TIER_FREE_TRIAL = "free_trial"
TIER_BASIC = "basic"
TIER_ADVANCED = "advanced"
TIER_INTERNAL = "internal"
TIERS = {TIER_FREE_TRIAL, TIER_BASIC, TIER_ADVANCED, TIER_INTERNAL}

FREE_TRIAL_FEATURES = {
    "help",
    "compliance",
    "market_summary",
    "permission_status",
    "data_status",
    "daily_report_status",
    "runtime_status",
}
BASIC_FEATURES = FREE_TRIAL_FEATURES | {
    "daily_premarket",
    "daily_midday",
    "daily_close",
    "daily_signal_summary",
    "daily_report",
    "report_preference",
    "last_push_status",
}
ADVANCED_FEATURES = BASIC_FEATURES | {
    "qa_stock",
    "qa_market",
    "qa_sector",
    "qa_sector_topic",
    "qa_limit",
    "qa_daily_picks",
    "qa_deep_analysis",
    "intraday_alert",
    "watch_pool_explain",
    "today_alert_summary",
    "watch_pool_trend",
    "realtime_source_health",
    "market_sync_status",
}
TIER_FEATURES = {
    TIER_FREE_TRIAL: FREE_TRIAL_FEATURES,
    TIER_BASIC: BASIC_FEATURES,
    TIER_ADVANCED: ADVANCED_FEATURES,
    TIER_INTERNAL: {"*"},
}
PAID_TIERS = {TIER_BASIC, TIER_ADVANCED, TIER_INTERNAL}

INTENT_FEATURES = {
    "help": "help",
    "stock": "qa_stock",
    "market": "qa_market",
    "sector": "qa_sector",
    "sector_topic": "qa_sector_topic",
    "limit": "qa_limit",
    "daily_picks": "qa_daily_picks",
    "deep_analysis": "qa_deep_analysis",
    "research": "qa_deep_analysis",
    "permission_status": "permission_status",
    "data_status": "data_status",
    "runtime_status": "runtime_status",
    "daily_report_status": "daily_report_status",
    "report_preference": "report_preference",
    "watch_pool_explain": "watch_pool_explain",
    "today_alert_summary": "today_alert_summary",
    "last_push_status": "last_push_status",
    "watch_pool_trend": "watch_pool_trend",
    "realtime_source_health": "realtime_source_health",
    "market_sync_status": "market_sync_status",
    "realtime_quote": "qa_stock",
    "order_book": "qa_stock",
    "alert_feedback": "alert_feedback",
    "alert_evaluation_status": "alert_evaluation_status",
    "alert_threshold_recommendation": "alert_threshold_recommendation",
    "alert_threshold_apply": "alert_threshold_apply",
    "alert_threshold_rollback": "alert_threshold_rollback",
}


def normalize_tier(value: Any) -> str:
    tier = str(value or TIER_FREE_TRIAL).strip().lower()
    return tier if tier in TIERS else TIER_FREE_TRIAL


def feature_for_intent(intent_type: str) -> str:
    return INTENT_FEATURES.get(str(intent_type or "help"), str(intent_type or "help"))


def is_paid_tier(tier: str) -> bool:
    return normalize_tier(tier) in PAID_TIERS


@dataclass
class EntitlementStore:
    """Resolve group/user tiers from local config only."""

    groups: dict[int, str] = field(default_factory=dict)
    users: dict[int, str] = field(default_factory=dict)

    @classmethod
    def from_file(cls, path: str | Path) -> "EntitlementStore":
        config_path = Path(path)
        if not config_path.exists():
            return cls()
        payload = json.loads(config_path.read_text(encoding="utf-8") or "{}")
        return cls.from_dict(payload)

    @classmethod
    def from_env(cls) -> "EntitlementStore":
        raw = os.environ.get("QQ_BOT_ENTITLEMENTS_JSON", "").strip()
        if raw:
            return cls.from_dict(json.loads(raw))
        return cls.from_file(QQ_BOT_ENTITLEMENTS_PATH)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "EntitlementStore":
        def normalize_mapping(values: dict[str, Any] | None) -> dict[int, str]:
            normalized: dict[int, str] = {}
            for raw_id, raw_tier in (values or {}).items():
                try:
                    normalized[int(raw_id)] = normalize_tier(raw_tier)
                except (TypeError, ValueError):
                    continue
            return normalized

        return cls(
            groups=normalize_mapping(payload.get("groups")),
            users=normalize_mapping(payload.get("users")),
        )

    def tier_for(self, target_type: str, target_id: int | str | None) -> str:
        try:
            normalized_id = int(target_id or 0)
        except (TypeError, ValueError):
            normalized_id = 0
        if target_type == "group":
            return self.groups.get(normalized_id, TIER_FREE_TRIAL)
        return self.users.get(normalized_id, TIER_FREE_TRIAL)

    def is_allowed(self, target_type: str, target_id: int | str | None, feature_name: str) -> bool:
        feature = str(feature_name or "help")
        tier = self.tier_for(target_type, target_id)
        allowed = TIER_FEATURES.get(tier, FREE_TRIAL_FEATURES)
        return "*" in allowed or feature in allowed


def load_entitlement_store() -> EntitlementStore:
    return EntitlementStore.from_env()


def resolve_audit_log_path(
    audit_log_path: str | Path | None = None,
    *,
    base_dir: str | Path | None = None,
    today: date | None = None,
) -> Path:
    if audit_log_path is not None:
        return Path(audit_log_path)
    if base_dir is not None:
        current = today or date.today()
        return Path(base_dir) / f"qq_bot_audit_{current.isoformat()}.jsonl"
    return Path(QQ_BOT_AUDIT_LOG_PATH)


def build_access_denied_message(feature_name: str, tier: str) -> str:
    return (
        f"订阅权限不足：当前级别为 {normalize_tier(tier)}，暂未开通 {feature_name}。\n"
        "可使用“帮助”查看当前机器人支持的研究观察功能。"
    )


def record_audit(
    *,
    target_type: str,
    target_id: int,
    feature_name: str,
    tier: str,
    data_status: str = "",
    send_result: bool,
    audit_log_path: str | Path | None = None,
    guardrail_action: str = "",
    guardrail_reasons: list[str] | None = None,
    research_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append audit metadata without storing message content or credentials."""
    record = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "target_type": str(target_type),
        "target_id": int(target_id),
        "feature_name": str(feature_name or "unknown"),
        "tier": normalize_tier(tier),
        "data_status": str(data_status or ""),
        "send_result": bool(send_result),
    }
    if guardrail_action:
        record["guardrail_action"] = str(guardrail_action)
    if guardrail_reasons:
        record["guardrail_reasons"] = [str(reason) for reason in guardrail_reasons]
    if research_metrics:
        from qq_bot.runtime_state import build_research_audit_record

        record["research"] = build_research_audit_record(**research_metrics)
    path = resolve_audit_log_path(audit_log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record
