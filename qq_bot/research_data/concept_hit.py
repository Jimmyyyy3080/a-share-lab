"""Stock-to-concept mapping with Eastmoney popularity heat."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from typing import Any

from qq_bot.research_data.base import DomainEvidence
from qq_bot.research_data.industry import MEMBERSHIP_URL, normalize_industry_membership
from qq_bot.research_data.market_heat import HOT_KEYWORD_URL, _post_json, _security_code


def _number(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _aliases(name: str) -> list[str]:
    values = [name]
    for suffix in ("概念", "板块", "行业"):
        if name.endswith(suffix) and len(name) > len(suffix):
            values.append(name[: -len(suffix)])
    return list(dict.fromkeys(item for item in values if item))


class ConceptHitAdapter:
    domain = "concept_hit"
    source = "a-stock-data/eastmoney-concept-hit"

    def __init__(
        self,
        requester: Any,
        session: Any,
        *,
        timeout_seconds: float = 10.0,
        local_mapping_path: str | Path | None = None,
    ) -> None:
        self.requester = requester
        self.session = session
        self.timeout_seconds = float(timeout_seconds)
        self.local_mapping_path = Path(local_mapping_path) if local_mapping_path else None

    def _local_rows(self, code: str) -> list[dict[str, Any]]:
        if not self.local_mapping_path or not self.local_mapping_path.exists():
            return []
        try:
            payload = json.loads(self.local_mapping_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        values = payload.get(code) if isinstance(payload, dict) else None
        if not isinstance(values, list):
            return []
        return [
            {
                "record_type": "concept_hit",
                "code": code,
                "name": str(name),
                "board_code": "",
                "change_pct": 0.0,
                "lead_stock": "",
                "heat": 0,
                "aliases": _aliases(str(name)),
                "confidence": "low",
            }
            for name in values
            if str(name).strip()
        ]

    def fetch(self, target: str = "") -> DomainEvidence:
        code = "".join(character for character in str(target or "") if character.isdigit())[-6:]
        if len(code) != 6:
            return DomainEvidence(self.domain, target, "empty", source=self.source, quality_flags=["stock_code_required"])
        flags: list[str] = ["concept_mapping_not_causality"]
        membership_rows: list[dict[str, Any]] = []
        heat_by_name: dict[str, dict[str, Any]] = {}
        source_date = ""
        try:
            market = 1 if code.startswith(("5", "6", "9")) else 0
            payload = self.requester.get_json(
                MEMBERSHIP_URL,
                params={
                    "fltt": "2",
                    "invt": "2",
                    "secid": f"{market}.{code}",
                    "spt": "3",
                    "pi": "0",
                    "pz": "200",
                    "po": "1",
                    "fields": "f12,f14,f3,f128",
                },
            )
            membership_rows = normalize_industry_membership(payload).get("boards") or []
        except Exception:
            flags.append("membership_source_failed")
        try:
            hot = _post_json(
                self.session,
                HOT_KEYWORD_URL,
                {
                    "appId": "appId01",
                    "globalId": "786e4c21-70dc-435a-93bb-38",
                    "srcSecurityCode": _security_code(code),
                },
                self.timeout_seconds,
            )
            for item in hot.get("data") or []:
                if not isinstance(item, dict) or not item.get("conceptName"):
                    continue
                name = str(item.get("conceptName") or "").strip()
                heat_by_name[name] = {
                    "board_code": str(item.get("conceptId") or ""),
                    "heat": int(_number(item.get("hitCount"))),
                }
                source_date = max(source_date, str(item.get("calcTime") or "")[:10])
        except Exception:
            flags.append("concept_heat_source_failed")

        confidence = "high" if membership_rows and heat_by_name else "medium" if membership_rows else "low"
        rows: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in membership_rows:
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            heat = heat_by_name.get(name, {})
            rows.append(
                {
                    "record_type": "concept_hit",
                    "code": code,
                    "name": name,
                    "board_code": str(item.get("board_code") or heat.get("board_code") or ""),
                    "change_pct": _number(item.get("change_pct")),
                    "lead_stock": str(item.get("lead_stock") or ""),
                    "heat": int(heat.get("heat") or 0),
                    "aliases": _aliases(name),
                    "confidence": confidence,
                }
            )
            seen.add(name)
        for name, heat in heat_by_name.items():
            if name in seen:
                continue
            rows.append(
                {
                    "record_type": "concept_hit",
                    "code": code,
                    "name": name,
                    "board_code": str(heat.get("board_code") or ""),
                    "change_pct": 0.0,
                    "lead_stock": "",
                    "heat": int(heat.get("heat") or 0),
                    "aliases": _aliases(name),
                    "confidence": confidence,
                }
            )
        if not rows:
            rows = self._local_rows(code)
            if rows:
                flags.append("local_mapping_fallback")
                confidence = "low"
        status = "ok" if rows and not any(flag.endswith("source_failed") for flag in flags) else "degraded" if rows else "failed"
        return DomainEvidence(
            self.domain,
            code,
            status,
            rows,
            self.source,
            source_date or (date.today().isoformat() if rows else ""),
            quality_flags=flags,
            metadata={"confidence": confidence},
        )
