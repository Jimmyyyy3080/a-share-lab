"""Sanitized runtime identity for deployment and QQ diagnostics."""

from __future__ import annotations

from datetime import datetime
import os
import re
from typing import Any


STARTED_AT = datetime.now().astimezone().isoformat(timespec="seconds")


def _safe_value(name: str, default: str, *, max_length: int = 48) -> str:
    value = str(os.environ.get(name, default) or default).strip()[:max_length]
    return value if re.fullmatch(r"[A-Za-z0-9._/-]+", value) else default


def _enabled(name: str, default: bool = False) -> bool:
    fallback = "true" if default else "false"
    return str(os.environ.get(name, fallback)).strip().lower() == "true"


def runtime_status() -> dict[str, Any]:
    return {
        "build_version": _safe_value("QQ_BOT_BUILD_VERSION", "unknown"),
        "started_at": STARTED_AT,
        "research_v2_rollout": _safe_value("QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT", "off"),
        "llm_enabled": _enabled("QQ_BOT_LLM_ENABLED"),
        "llm_provider": _safe_value("QQ_BOT_LLM_PROVIDER", "disabled"),
        "realtime_source": _safe_value("QQ_BOT_REALTIME_SOURCE", "local"),
        "intraday_v2_enabled": _enabled("QQ_BOT_INTRADAY_V2_ENABLED"),
    }


def runtime_log_line() -> str:
    info = runtime_status()
    return (
        "[QQBot Runtime] "
        f"build={info['build_version']} "
        f"started_at={info['started_at']} "
        f"research_v2={info['research_v2_rollout']} "
        f"llm={str(info['llm_enabled']).lower()}:{info['llm_provider']} "
        f"realtime={info['realtime_source']} "
        f"intraday_v2={str(info['intraday_v2_enabled']).lower()}"
    )
