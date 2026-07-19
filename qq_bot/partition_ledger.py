"""Atomic trust ledger for full-market daily price partitions."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import datetime
import json
import os
from pathlib import Path
from typing import Any

import pandas as pd


SCHEMA_VERSION = "1.0"


@dataclass(frozen=True)
class PartitionTrustRecord:
    trade_date: str
    trust_state: str
    result: str
    universe_count: int
    eligible_count: int
    valid_count: int
    explained_missing_count: int
    unexplained_missing_count: int
    coverage_ratio: float
    coverage_threshold: int
    sources: tuple[str, ...]
    generated_at: str
    repair_attempts: int = 0
    reason: str = ""

    @property
    def trusted(self) -> bool:
        return self.trust_state == "trusted"

    @classmethod
    def from_sync_result(cls, payload: dict[str, Any]) -> "PartitionTrustRecord":
        result = str(payload.get("result") or "unknown")
        unexplained = int(payload.get("unexplained_missing_count") or 0)
        coverage_ok = bool(payload.get("coverage_ok"))
        trusted = result == "success" and coverage_ok and unexplained == 0
        return cls(
            trade_date=str(payload.get("target_date") or "")[:10],
            trust_state="trusted" if trusted else "untrusted",
            result=result,
            universe_count=int(payload.get("universe_count") or 0),
            eligible_count=int(payload.get("eligible_universe_count") or 0),
            valid_count=int(payload.get("final_count") or 0),
            explained_missing_count=int(payload.get("explained_missing_count") or 0),
            unexplained_missing_count=unexplained,
            coverage_ratio=round(float(payload.get("coverage_ratio") or 0.0), 6),
            coverage_threshold=int(payload.get("coverage_threshold") or 0),
            sources=tuple(sorted({str(value) for value in payload.get("sources") or [] if value})),
            generated_at=str(payload.get("generated_at") or datetime.now().isoformat(timespec="seconds")),
            repair_attempts=max(0, int(payload.get("repair_attempts") or 0)),
            reason=str(payload.get("reason") or ""),
        )

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["sources"] = list(self.sources)
        value["trusted"] = self.trusted
        return value


class PartitionLedger:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema_version": SCHEMA_VERSION, "generated_at": "", "partitions": {}}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"schema_version": SCHEMA_VERSION, "generated_at": "", "partitions": {}}
        if not isinstance(payload, dict) or not isinstance(payload.get("partitions"), dict):
            return {"schema_version": SCHEMA_VERSION, "generated_at": "", "partitions": {}}
        return payload

    def get(self, trade_date: str) -> dict[str, Any]:
        value = self._read().get("partitions", {}).get(str(trade_date)[:10], {})
        return dict(value) if isinstance(value, dict) else {}

    def upsert(self, record: PartitionTrustRecord) -> None:
        if not record.trade_date:
            return
        payload = self._read()
        partitions = dict(payload.get("partitions") or {})
        previous = partitions.get(record.trade_date)
        attempts = int(previous.get("repair_attempts") or 0) if isinstance(previous, dict) else 0
        stored = replace(record, repair_attempts=max(record.repair_attempts, attempts + 1))
        partitions[record.trade_date] = stored.to_dict()
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        output = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": now,
            "partitions": dict(sorted(partitions.items())),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)


def scan_recent_partition_gaps(
    cache_path: str | Path,
    sessions: list[str],
    minimum_count: int,
    *,
    ledger_path: str | Path | None = None,
) -> list[str]:
    """Return requested exchange sessions whose physical partition is incomplete."""

    wanted = {str(value)[:10] for value in sessions if str(value)[:10]}
    symbols_by_date: dict[str, set[str]] = {value: set() for value in wanted}
    path = Path(cache_path)
    if path.exists() and path.stat().st_size and wanted:
        try:
            with pd.read_csv(path, usecols=["stock_code", "date"], dtype={"stock_code": str}, chunksize=250_000) as reader:
                for chunk in reader:
                    chunk["date"] = chunk["date"].astype(str).str[:10]
                    subset = chunk.loc[chunk["date"].isin(wanted), ["stock_code", "date"]]
                    for trade_date, values in subset.groupby("date")["stock_code"]:
                        symbols_by_date[str(trade_date)].update(values.dropna().astype(str).str.zfill(6))
        except (OSError, ValueError, pd.errors.ParserError):
            return sorted(wanted)

    ledger = PartitionLedger(ledger_path) if ledger_path and Path(ledger_path).is_file() else None
    threshold = max(1, int(minimum_count or 1))
    gaps: list[str] = []
    for trade_date in sorted(wanted):
        record = ledger.get(trade_date) if ledger else {}
        physical_incomplete = len(symbols_by_date.get(trade_date, set())) < threshold
        missing_audit_record = ledger is not None and not record
        explicitly_untrusted = bool(record) and not bool(record.get("trusted"))
        if physical_incomplete or missing_audit_record or explicitly_untrusted:
            gaps.append(trade_date)
    return gaps
