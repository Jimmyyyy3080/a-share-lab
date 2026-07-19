"""Local non-sensitive QQ bot preferences."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from qq_bot.config import QQ_BOT_PREFERENCES_PATH


VALID_REPORT_MODES = {"summary", "full"}


def _key(target_type: str, target_id: int | str) -> str:
    return f"{target_type}:{int(target_id)}"


class PreferenceStore:
    def __init__(self, path: str | Path = QQ_BOT_PREFERENCES_PATH):
        self.path = Path(path)

    def read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    def write(self, payload: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")

    def get_report_mode(self, target_type: str, target_id: int | str) -> str:
        item = self.read().get(_key(target_type, target_id)) or {}
        mode = str(item.get("report_mode") or "full")
        return mode if mode in VALID_REPORT_MODES else "full"

    def set_report_mode(self, target_type: str, target_id: int | str, mode: str) -> str:
        normalized = str(mode or "full").strip().lower()
        if normalized not in VALID_REPORT_MODES:
            normalized = "full"
        payload = self.read()
        key = _key(target_type, target_id)
        item = payload.get(key) if isinstance(payload.get(key), dict) else {}
        item["report_mode"] = normalized
        payload[key] = item
        self.write(payload)
        return normalized


def get_report_mode(target_type: str, target_id: int | str) -> str:
    return PreferenceStore().get_report_mode(target_type, target_id)


def set_report_mode(target_type: str, target_id: int | str, mode: str) -> str:
    return PreferenceStore().set_report_mode(target_type, target_id, mode)
