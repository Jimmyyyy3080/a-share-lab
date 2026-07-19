"""Eastmoney industry ranking and stock membership adapter."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from qq_bot.research_data.base import DomainEvidence


RANKING_URL = "https://push2.eastmoney.com/api/qt/clist/get"
MEMBERSHIP_URL = "https://push2.eastmoney.com/api/qt/slist/get"


def normalize_industry_ranking(payload: dict[str, Any]) -> list[dict[str, Any]]:
    items = ((payload.get("data") or {}).get("diff") or [])
    if isinstance(items, dict):
        items = list(items.values())
    rows = []
    for rank, item in enumerate(items, start=1):
        rows.append(
            {
                "record_type": "industry_ranking",
                "rank": rank,
                "name": str(item.get("f14") or ""),
                "board_code": str(item.get("f12") or ""),
                "change_pct": item.get("f3"),
                "breadth": {"up_count": int(item.get("f104") or 0), "down_count": int(item.get("f105") or 0)},
                "leader": str(item.get("f140") or ""),
                "leader_change_pct": item.get("f136"),
            }
        )
    return rows


def normalize_industry_membership(payload: dict[str, Any]) -> dict[str, Any]:
    items = ((payload.get("data") or {}).get("diff") or [])
    if isinstance(items, dict):
        items = list(items.values())
    boards = [
        {
            "name": str(item.get("f14") or ""),
            "board_code": str(item.get("f12") or ""),
            "change_pct": item.get("f3"),
            "lead_stock": str(item.get("f128") or ""),
        }
        for item in items
        if isinstance(item, dict) and item.get("f14")
    ]
    return {"boards": boards, "aliases": [item["name"] for item in boards]}


class IndustryAdapter:
    domain = "industry"
    source = "eastmoney_industry"

    def __init__(
        self,
        requester: Any,
        *,
        local_fallback_path: str | Path | None = None,
        local_membership_path: str | Path | None = None,
    ) -> None:
        self.requester = requester
        self.local_fallback_path = Path(local_fallback_path) if local_fallback_path else None
        self.local_membership_path = Path(local_membership_path) if local_membership_path else None

    def _local_rows(self) -> list[dict[str, Any]]:
        if not self.local_fallback_path or not self.local_fallback_path.exists():
            return []
        try:
            frame = pd.read_csv(self.local_fallback_path).head(100)
        except Exception:
            return []
        return [
            {
                "record_type": "industry_ranking",
                "rank": index + 1,
                "name": str(row.get("board_name") or ""),
                "board_code": str(row.get("board_code") or ""),
                "change_pct": row.get("board_change_pct"),
                "breadth": {"up_count": 0, "down_count": 0},
                "leader": str(row.get("lead_stock") or ""),
                "leader_change_pct": None,
            }
            for index, (_, row) in enumerate(frame.iterrows())
        ]

    def local_membership(self, target: str) -> dict[str, Any]:
        if not target or not self.local_membership_path or not self.local_membership_path.exists():
            return {}
        try:
            frame = pd.read_csv(
                self.local_membership_path,
                dtype=str,
                keep_default_na=False,
                encoding="utf-8-sig",
            )
        except Exception:
            return {}
        code = str(target).strip().zfill(6)
        matches = frame[frame["stock_code"].astype(str).str.zfill(6) == code]
        if matches.empty:
            return {}
        row = matches.iloc[0]
        names = [
            value.strip()
            for value in str(row.get("all_boards") or "").split("|")
            if value.strip()
        ]
        codes = [
            value.strip()
            for value in str(row.get("board_codes") or "").split("|")
            if value.strip()
        ]
        boards = [
            {
                "name": name,
                "board_code": codes[index] if index < len(codes) else "",
            }
            for index, name in enumerate(names)
        ]
        primary_theme = str(row.get("primary_theme") or "").strip()
        if primary_theme:
            primary = next(
                (item for item in boards if item.get("name") == primary_theme),
                {"name": primary_theme, "board_code": ""},
            )
            boards = [primary, *[item for item in boards if item.get("name") != primary_theme]]
            names = [str(item.get("name") or "") for item in boards]
        return {
            "record_type": "stock_membership",
            "stock_code": code,
            "stock_name": str(row.get("stock_name") or ""),
            "primary_theme": primary_theme,
            "industry": str(row.get("industry_boards") or ""),
            "concepts": [
                value.strip()
                for value in str(row.get("concept_tags") or "").split("|")
                if value.strip()
            ],
            "boards": boards,
            "aliases": names,
            "source": str(row.get("source") or "local_membership_artifact"),
            "fetched_at": str(row.get("fetched_at") or ""),
        }

    def fetch(self, target: str = "") -> DomainEvidence:
        rows: list[dict[str, Any]] = []
        flags: list[str] = []
        error = ""
        try:
            ranking = self.requester.get_json(
                RANKING_URL,
                params={
                    "pn": "1", "pz": "100", "po": "1", "np": "1", "fltt": "2", "invt": "2",
                    "fs": "m:90+t:2", "fields": "f2,f3,f4,f12,f13,f14,f104,f105,f128,f136,f140,f141,f207",
                },
            )
            rows.extend(normalize_industry_ranking(ranking))
            if target:
                market = 1 if target.startswith("6") else 0
                membership_payload = self.requester.get_json(
                    MEMBERSHIP_URL,
                    params={
                        "fltt": "2", "invt": "2", "secid": f"{market}.{target}", "spt": "3",
                        "pi": "0", "pz": "200", "po": "1", "fields": "f12,f14,f3,f128",
                    },
                )
                membership = normalize_industry_membership(membership_payload)
                rows.append({"record_type": "stock_membership", **membership})
        except Exception as exc:
            error = type(exc).__name__
            rows = self._local_rows()
            if rows:
                flags.append("local_artifact_fallback")
        if target and not any(
            row.get("record_type") == "stock_membership"
            for row in rows
            if isinstance(row, dict)
        ):
            local_membership = self.local_membership(target)
            if local_membership:
                rows.append(local_membership)
                flags.append("local_membership_fallback")
        status = "ok" if rows and not flags else "degraded" if rows else "failed"
        if rows:
            flags.append("as_of_fetch_date")
        return DomainEvidence(
            self.domain,
            target or "all",
            status,
            rows,
            self.source,
            date.today().isoformat() if rows else "",
            quality_flags=flags,
            error=error,
        )
