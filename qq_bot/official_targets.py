"""Local mapping between self-use group ids and QQ official group_openid values."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import json
from pathlib import Path
from typing import Any

from qq_bot.config import QQ_BOT_OFFICIAL_GROUP_OPENIDS_PATH, QQ_BOT_TARGET_GROUPS


@dataclass
class OfficialGroupOpenidStore:
    """Persist official Bot group_openid mappings in a private local JSON file."""

    path: Path = QQ_BOT_OFFICIAL_GROUP_OPENIDS_PATH
    target_groups: list[int] = field(default_factory=lambda: list(QQ_BOT_TARGET_GROUPS))

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"groups": {}, "observed": []}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        except Exception:
            payload = {}
        return {
            "groups": dict(payload.get("groups") or {}),
            "observed": list(payload.get("observed") or []),
        }

    def _write(self, payload: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def observe_group_openid(self, group_openid: str, *, local_group_id: int | None = None) -> int | None:
        """Record an observed group_openid.

        If there is exactly one configured local target group, map the observed openid
        to that group automatically. This lets first-run users get started by simply
        @mentioning the official bot in the target group.
        """
        normalized_openid = str(group_openid or "").strip()
        if not normalized_openid:
            return None
        payload = self._read()
        groups = payload["groups"]
        resolved_group_id = local_group_id
        if resolved_group_id is None and len(self.target_groups) == 1:
            resolved_group_id = int(self.target_groups[0])
        if resolved_group_id is not None:
            groups[str(int(resolved_group_id))] = normalized_openid
        payload["observed"].append(
            {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "group_openid": normalized_openid,
                "local_group_id": int(resolved_group_id) if resolved_group_id is not None else None,
            }
        )
        payload["observed"] = payload["observed"][-20:]
        self._write(payload)
        return int(resolved_group_id) if resolved_group_id is not None else None

    def group_openid_for(self, local_group_id: int) -> str:
        payload = self._read()
        return str(payload.get("groups", {}).get(str(int(local_group_id))) or "").strip()
