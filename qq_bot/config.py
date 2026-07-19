"""Global configuration for the Phase 1 QQ stock-selection bot."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
DATA_DIR = PROJECT_ROOT / "data"
QQ_BOT_DIR = PROJECT_ROOT / "qq_bot"
CONFIG_DIR = PROJECT_ROOT / "config"
RESEARCH_THEME_MAPPINGS_PATH = Path(
    os.environ.get("RESEARCH_THEME_MAPPINGS_PATH", str(CONFIG_DIR / "research_theme_mappings.json"))
)

# ── QQ 协议层配置 ────────────────────────────────────────
# 可选: "napcat" (NapCat/go-cqhttp) 或 "official" (QQ开放平台)
QQ_PROTOCOL = os.environ.get("QQ_PROTOCOL", "napcat")  # "napcat" | "official"

# NapCat 配置
NAPCAT_HTTP_URL = os.environ.get("NAPCAT_HTTP_URL", "http://127.0.0.1:10800")
NAPCAT_WS_URL = os.environ.get("NAPCAT_WS_URL", "ws://127.0.0.1:10801")
BOT_QQ = int(os.environ.get("BOT_QQ", "0"))

# QQ 开放平台官方机器人配置
QQ_BOT_APP_ID = os.environ.get("QQ_BOT_APP_ID", "")
QQ_BOT_APP_SECRET = os.environ.get("QQ_BOT_APP_SECRET", "")
QQ_BOT_IS_SANDBOX = os.environ.get("QQ_BOT_IS_SANDBOX", "true").lower() == "true"
QQ_BOT_TARGET_GROUPS = [
    int(group.strip())
    for group in os.environ.get("QQ_BOT_TARGET_GROUPS", "").split(",")
    if group.strip().isdigit()
]
QQ_BOT_OFFICIAL_GROUP_OPENIDS_PATH = Path(
    os.environ.get("QQ_BOT_OFFICIAL_GROUP_OPENIDS_PATH", str(CONFIG_DIR / "qq_bot_official_group_openids.json"))
)
A_STOCK_DATA_ENRICHMENT_ENABLED = os.environ.get("A_STOCK_DATA_ENRICHMENT_ENABLED", "false").lower() == "true"
A_STOCK_DATA_TIMEOUT_SECONDS = float(os.environ.get("A_STOCK_DATA_TIMEOUT_SECONDS", "3.0") or "3.0")
A_STOCK_DATA_RETRY_ATTEMPTS = int(os.environ.get("A_STOCK_DATA_RETRY_ATTEMPTS", "2") or "2")
A_STOCK_DATA_STALE_SECONDS = int(os.environ.get("A_STOCK_DATA_STALE_SECONDS", "180") or "180")
QQ_BOT_REALTIME_BATCH_SIZE = int(os.environ.get("QQ_BOT_REALTIME_BATCH_SIZE", "50") or "50")
MOOTDX_TIMEOUT_SECONDS = float(os.environ.get("MOOTDX_TIMEOUT_SECONDS", "2.0") or "2.0")
MOOTDX_SERVERS = [
    item.strip()
    for item in os.environ.get(
        "MOOTDX_SERVERS",
        "119.97.185.59:7709,124.70.133.119:7709,116.205.183.150:7709,123.60.73.44:7709",
    ).split(",")
    if item.strip()
]
QQ_BOT_LLM_ENABLED = os.environ.get("QQ_BOT_LLM_ENABLED", "false").lower() == "true"
QQ_BOT_LLM_PROVIDER = os.environ.get("QQ_BOT_LLM_PROVIDER", "disabled").strip().lower()
QQ_BOT_LLM_MODEL = os.environ.get("QQ_BOT_LLM_MODEL", "")
QQ_BOT_LLM_TIMEOUT_SECONDS = float(os.environ.get("QQ_BOT_LLM_TIMEOUT_SECONDS", "8.0") or "8.0")
QQ_BOT_LLM_MAX_EVIDENCE_CHARS = int(os.environ.get("QQ_BOT_LLM_MAX_EVIDENCE_CHARS", "12000") or "12000")
DEEPSEEK_BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip()
QQ_BOT_AI_QA_ENABLED = os.environ.get("QQ_BOT_AI_QA_ENABLED", "true").lower() == "true"
QQ_BOT_QA_MAX_EXTERNAL_CALLS = int(os.environ.get("QQ_BOT_QA_MAX_EXTERNAL_CALLS", "3") or "3")
QQ_BOT_QA_TIMEOUT_SECONDS = float(os.environ.get("QQ_BOT_QA_TIMEOUT_SECONDS", "20") or "20")
QQ_BOT_RESEARCH_AGENT_V2_ENABLED = (
    os.environ.get("QQ_BOT_RESEARCH_AGENT_V2_ENABLED", "false").lower() == "true"
)
_V2_ROLLOUT_ENV = os.environ.get("QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT")
QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT_EXPLICIT = _V2_ROLLOUT_ENV is not None
QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT = (
    str(_V2_ROLLOUT_ENV).strip().lower()
    if _V2_ROLLOUT_ENV is not None
    else ("on" if QQ_BOT_RESEARCH_AGENT_V2_ENABLED else "off")
)
QQ_BOT_RESEARCH_AGENT_V2_CANARY_ACTORS = {
    item.strip()
    for item in os.environ.get("QQ_BOT_RESEARCH_AGENT_V2_CANARY_ACTORS", "").split(",")
    if item.strip()
}
QQ_BOT_RESEARCH_MAX_ROUNDS = min(
    2,
    max(1, int(os.environ.get("QQ_BOT_RESEARCH_MAX_ROUNDS", "2") or "2")),
)
QQ_BOT_RESEARCH_MAX_TOOL_CALLS = min(
    8,
    max(1, int(os.environ.get("QQ_BOT_RESEARCH_MAX_TOOL_CALLS", "8") or "8")),
)
QQ_BOT_MESSAGE_CHUNK_CHARS = max(
    200,
    int(os.environ.get("QQ_BOT_MESSAGE_CHUNK_CHARS", "1800") or "1800"),
)
QQ_BOT_INTRADAY_V2_ENABLED = os.environ.get("QQ_BOT_INTRADAY_V2_ENABLED", "false").lower() == "true"
QQ_BOT_INTRADAY_V2_FALLBACK_ENABLED = os.environ.get("QQ_BOT_INTRADAY_V2_FALLBACK_ENABLED", "true").lower() == "true"
ROCKET_FULL_MARKET_INTERVAL_SECONDS = max(
    10, int(os.environ.get("QQ_BOT_ROCKET_FULL_MARKET_INTERVAL_SECONDS", "60") or "60")
)
ROCKET_PRIORITY_INTERVAL_SECONDS = max(
    5, int(os.environ.get("QQ_BOT_ROCKET_PRIORITY_INTERVAL_SECONDS", "10") or "10")
)
ROCKET_ACTIVE_TTL_SECONDS = max(
    60, int(os.environ.get("QQ_BOT_ROCKET_ACTIVE_TTL_SECONDS", "900") or "900")
)
ROCKET_COOLDOWN_SECONDS = max(
    60, int(os.environ.get("QQ_BOT_ROCKET_COOLDOWN_SECONDS", "600") or "600")
)
ROCKET_FULL_MARKET_BATCH_SIZE = min(
    200, max(100, int(os.environ.get("QQ_BOT_ROCKET_FULL_MARKET_BATCH_SIZE", "150") or "150"))
)
QQ_BOT_REALTIME_SOURCE = os.environ.get("QQ_BOT_REALTIME_SOURCE", "local").strip().lower()
QQ_BOT_ENTITLEMENTS_PATH = Path(
    os.environ.get("QQ_BOT_ENTITLEMENTS_PATH", str(CONFIG_DIR / "qq_bot_entitlements.json"))
)
QQ_BOT_AUDIT_LOG_DIR = Path(
    os.environ.get("QQ_BOT_AUDIT_LOG_DIR", str(QQ_BOT_DIR / "data" / "audit"))
)
QQ_BOT_AUDIT_LOG_PATH = Path(
    os.environ.get(
        "QQ_BOT_AUDIT_LOG_PATH",
        str(QQ_BOT_AUDIT_LOG_DIR / f"qq_bot_audit_{date.today().isoformat()}.jsonl"),
    )
)
QQ_BOT_PREFERENCES_PATH = Path(
    os.environ.get("QQ_BOT_PREFERENCES_PATH", str(QQ_BOT_DIR / "data" / "preferences.json"))
)
QQ_BOT_RUNTIME_STATE_DIR = Path(
    os.environ.get("QQ_BOT_RUNTIME_STATE_DIR", str(QQ_BOT_DIR / "data" / "runtime"))
)
QQ_BOT_SNAPSHOT_DIR = Path(
    os.environ.get("QQ_BOT_SNAPSHOT_DIR", str(QQ_BOT_DIR / "data" / "snapshots"))
)
QQ_BOT_SNAPSHOT_SCHEMA_VERSION = int(
    os.environ.get("QQ_BOT_SNAPSHOT_SCHEMA_VERSION", "1") or "1"
)
QQ_BOT_RESEARCH_MEMORY_DIR = Path(
    os.environ.get("QQ_BOT_RESEARCH_MEMORY_DIR", str(QQ_BOT_RUNTIME_STATE_DIR / "research_memory"))
)
QQ_BOT_OUTBOX_PATH = Path(
    os.environ.get("QQ_BOT_OUTBOX_PATH", str(QQ_BOT_RUNTIME_STATE_DIR / "official_outbox.json"))
)
DAILY_RESEARCH_LOOP_STATUS_PATH = Path(
    os.environ.get("DAILY_RESEARCH_LOOP_STATUS_PATH", str(OUTPUTS_DIR / "daily_research_loop_status.json"))
)
MARKET_CACHE_PATH = Path(
    os.environ.get("MARKET_CACHE_PATH", str(OUTPUTS_DIR / "full_market_recent_price_cache.csv"))
)
DATA_FRESHNESS_PATH = Path(
    os.environ.get("DATA_FRESHNESS_PATH", str(OUTPUTS_DIR / "data_freshness.json"))
)
SECURITY_MASTER_PATH = Path(
    os.environ.get("SECURITY_MASTER_PATH", str(DATA_DIR / "security_master.csv"))
)
SECURITY_MASTER_STATUS_PATH = Path(
    os.environ.get("SECURITY_MASTER_STATUS_PATH", str(OUTPUTS_DIR / "security_master_status.json"))
)
ENTITY_MAPPING_STATUS_PATH = Path(
    os.environ.get(
        "ENTITY_MAPPING_STATUS_PATH",
        str(OUTPUTS_DIR / "entity_mapping_quality_status.json"),
    )
)
SECTOR_ALIASES_PATH = Path(
    os.environ.get("SECTOR_ALIASES_PATH", str(CONFIG_DIR / "sector_aliases.json"))
)
SECTOR_BOARD_SUMMARY_PATH = Path(
    os.environ.get(
        "SECTOR_BOARD_SUMMARY_PATH",
        str(OUTPUTS_DIR / "eastmoney_concept_board_summary.csv"),
    )
)
QQ_BOT_MARKET_NEWS_CACHE_PATH = Path(
    os.environ.get("QQ_BOT_MARKET_NEWS_CACHE_PATH", str(OUTPUTS_DIR / "market_news_latest.json"))
)
ADJUSTED_PRICE_CACHE_PATH = Path(
    os.environ.get("ADJUSTED_PRICE_CACHE_PATH", str(OUTPUTS_DIR / "full_market_qfq_price_cache.csv"))
)
ADJUSTED_PRICE_STATUS_PATH = Path(
    os.environ.get("ADJUSTED_PRICE_STATUS_PATH", str(OUTPUTS_DIR / "adjusted_price_status.json"))
)
ADJUSTED_PRICE_MIN_COVERAGE_RATIO = float(
    os.environ.get("ADJUSTED_PRICE_MIN_COVERAGE_RATIO", "0.95") or "0.95"
)
QQ_BOT_RESEARCH_DATA_ENABLED = os.environ.get("QQ_BOT_RESEARCH_DATA_ENABLED", "true").lower() == "true"
RESEARCH_DATA_CACHE_DIR = Path(
    os.environ.get("RESEARCH_DATA_CACHE_DIR", str(QQ_BOT_RUNTIME_STATE_DIR / "research_cache"))
)
RESEARCH_DATA_CACHE_MAX_RECORDS = max(
    200,
    int(os.environ.get("RESEARCH_DATA_CACHE_MAX_RECORDS", "1000") or "1000"),
)
RESEARCH_DATA_EASTMONEY_STATE_PATH = Path(
    os.environ.get("RESEARCH_DATA_EASTMONEY_STATE_PATH", str(QQ_BOT_RUNTIME_STATE_DIR / "eastmoney_source_state.json"))
)
RESEARCH_DATA_TIMEOUT_SECONDS = float(os.environ.get("RESEARCH_DATA_TIMEOUT_SECONDS", "10") or "10")
RESEARCH_DATA_RETRY_ATTEMPTS = int(os.environ.get("RESEARCH_DATA_RETRY_ATTEMPTS", "2") or "2")
RESEARCH_DATA_LOCK_WAIT_SECONDS = float(
    os.environ.get("RESEARCH_DATA_LOCK_WAIT_SECONDS", "1.0") or "1.0"
)
RESEARCH_DATA_EASTMONEY_MIN_INTERVAL_SECONDS = float(
    os.environ.get("RESEARCH_DATA_EASTMONEY_MIN_INTERVAL_SECONDS", "1.0") or "1.0"
)
RESEARCH_DATA_EASTMONEY_COOLDOWN_SECONDS = float(
    os.environ.get("RESEARCH_DATA_EASTMONEY_COOLDOWN_SECONDS", "300") or "300"
)
MARKET_SYNC_STATUS_PATH = Path(
    os.environ.get("MARKET_SYNC_STATUS_PATH", str(OUTPUTS_DIR / "market_sync_status.json"))
)
DAILY_PARTITION_LEDGER_PATH = Path(
    os.environ.get(
        "DAILY_PARTITION_LEDGER_PATH",
        str(OUTPUTS_DIR / "daily_partition_ledger.json"),
    )
)
MARKET_SYNC_LOCK_PATH = Path(
    os.environ.get("MARKET_SYNC_LOCK_PATH", str(QQ_BOT_RUNTIME_STATE_DIR / "market_sync.lock"))
)
MARKET_SYNC_MIN_COVERAGE_RATIO = float(os.environ.get("MARKET_SYNC_MIN_COVERAGE_RATIO", "0.85") or "0.85")
MARKET_SYNC_MIN_COVERAGE_COUNT = int(os.environ.get("MARKET_SYNC_MIN_COVERAGE_COUNT", "4500") or "4500")
QQ_BOT_ALERT_EVENTS_PATH = Path(
    os.environ.get(
        "QQ_BOT_ALERT_EVENTS_PATH",
        str(QQ_BOT_RUNTIME_STATE_DIR / f"qq_bot_alerts_{date.today().isoformat()}.jsonl"),
    )
)
ALERT_EVALUATION_DIR = Path(
    os.environ.get("ALERT_EVALUATION_DIR", str(QQ_BOT_RUNTIME_STATE_DIR / "alert_evaluation"))
)
ALERT_THRESHOLD_STATE_PATH = Path(
    os.environ.get("ALERT_THRESHOLD_STATE_PATH", str(QQ_BOT_RUNTIME_STATE_DIR / "alert_thresholds.json"))
)

if QQ_BOT_IS_SANDBOX:
    QQ_BOT_WS_URL = "wss://sandbox.api.sgroup.qq.com/websocket"
    QQ_BOT_API_URL = "https://sandbox.api.sgroup.qq.com"
else:
    QQ_BOT_WS_URL = "wss://api.sgroup.qq.com/websocket"
    QQ_BOT_API_URL = "https://api.sgroup.qq.com"

# ── 盯盘配置 ──────────────────────────────────────────────
WATCH_INTERVAL_SECONDS = 300
PLATE_WATCH_INTERVAL_SECONDS = 60
ROCKET_THRESHOLD_PCT = 5.0
PLATE_RISE_THRESHOLD_PCT = 3.0

# ── 合规 ──────────────────────────────────────────────────
DISCLAIMER = "仅供研究观察，不构成投资建议，需结合人工复核。"
