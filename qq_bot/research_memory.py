"""Privacy-safe persistent research preferences for QQ actors."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


ALLOWED_MEMORY_KEYS = {
    "watchlist",
    "themes",
    "comparison_facets",
    "detail_mode",
    "research_summaries",
}
FORBIDDEN_MEMORY_KEYS = {
    "positions",
    "holdings",
    "cost_basis",
    "pnl",
    "assets",
    "token",
    "secret",
    "password",
    "api_key",
    "authorization",
    "cookie",
}


def _contains_forbidden(value: Any) -> bool:
    if isinstance(value, dict):
        return any(
            str(key).strip().lower() in FORBIDDEN_MEMORY_KEYS or _contains_forbidden(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_forbidden(item) for item in value)
    return False


def _strings(value: Any, *, limit: int, item_chars: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip()[:item_chars] for item in value if str(item).strip()][:limit]


class ResearchMemoryStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def _path(self, actor_key: str) -> Path:
        digest = hashlib.sha256(str(actor_key).encode("utf-8")).hexdigest()
        return self.root / f"{digest}.json"

    def load(self, actor_key: str) -> dict[str, Any]:
        path = self._path(actor_key)
        if not path.exists():
            return {}
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(value, dict) or _contains_forbidden(value):
            return {}
        return {key: value[key] for key in ALLOWED_MEMORY_KEYS if key in value}

    def update(self, actor_key: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not actor_key:
            raise ValueError("actor key is required")
        if not isinstance(payload, dict) or _contains_forbidden(payload):
            raise ValueError("research memory contains forbidden fields")
        unknown = set(payload) - ALLOWED_MEMORY_KEYS
        if unknown:
            raise ValueError(f"unsupported research memory fields: {sorted(unknown)}")

        value = self.load(actor_key)
        for key, item in payload.items():
            if key in {"watchlist", "themes", "comparison_facets"}:
                value[key] = _strings(item, limit=100, item_chars=80)
            elif key == "research_summaries":
                value[key] = _strings(item, limit=20, item_chars=500)
            elif key == "detail_mode":
                mode = str(item or "summary").strip().lower()
                value[key] = mode if mode in {"summary", "full"} else "summary"

        path = self._path(actor_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        temp.replace(path)
        return dict(value)

    def build_prompt_context(self, actor_key: str) -> dict[str, Any]:
        return self.load(actor_key)

    def reset(self, actor_key: str) -> None:
        path = self._path(actor_key)
        if path.exists():
            path.unlink()
