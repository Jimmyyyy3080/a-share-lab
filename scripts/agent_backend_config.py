#!/usr/bin/env python3
"""Shared configuration loader for the A-Share Lab agent backend."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "agent_backend.yml"

DEFAULT_AGENT_BACKEND_CONFIG: dict[str, Any] = {
    "market": {
        "min_coverage_ratio": 0.85,
        "stale_days_limit": 3,
        "risk_off_allowed_action": "observe_only",
    },
    "price_validation": {
        "high_price_notice": 200,
        "suspicious_close_review": 500,
        "daily_return_review_threshold": 0.30,
        "extreme_daily_return_block_threshold": 10.0,
    },
    "scoring": {
        "professional_weight": 0.40,
        "akq_weight": 0.25,
        "technical_weight": 0.15,
        "sector_weight": 0.20,
        "max_score": 100,
    },
    "outputs": {
        "agent_stock_pool_top_n": 5137,
        "report_generation_default": False,
    },
}


def _merge_dict(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_dict(merged[key], value)
        else:
            merged[key] = value
    return merged


def _parse_simple_yaml(text: str) -> dict[str, Any]:
    data: dict[str, Any] = {}
    section: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if not raw_line.startswith((" ", "\t")) and line.endswith(":"):
            section = line[:-1].strip()
            data.setdefault(section, {})
            continue
        if section and ":" in line:
            key, value = line.strip().split(":", 1)
            text_value = value.strip()
            if text_value.lower() in {"true", "false"}:
                parsed: Any = text_value.lower() == "true"
            else:
                try:
                    parsed = float(text_value) if "." in text_value else int(text_value)
                except ValueError:
                    parsed = text_value.strip("'\"")
            data[section][key.strip()] = parsed
    return data


def load_agent_backend_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    if not path.exists():
        return deepcopy(DEFAULT_AGENT_BACKEND_CONFIG)
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore

        loaded = yaml.safe_load(text) or {}
    except Exception:
        loaded = _parse_simple_yaml(text)
    if not isinstance(loaded, dict):
        loaded = {}
    return _merge_dict(DEFAULT_AGENT_BACKEND_CONFIG, loaded)


def config_meta(path: Path = CONFIG_PATH) -> dict[str, Any]:
    return {
        "path": str(path),
        "exists": path.exists(),
        "config": load_agent_backend_config(path),
    }
