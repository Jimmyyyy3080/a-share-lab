"""Auditable security identity and listing-status registry."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from datetime import date, datetime
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Iterable


_CODE_RE = re.compile(r"^\d{6}$")
_VALID_LISTING_STATUS = {"listed", "pre_listing", "delisted", "unknown"}
_VALID_TRADING_STATUS = {"active", "suspended", "not_trading", "unknown"}


def normalize_security_name(value: Any) -> str:
    text = re.sub(r"\s+", "", str(value or "")).upper()
    return re.sub(r"^(?:\*?ST|S\*ST|SST)", "", text)


def normalize_security_code(value: Any) -> str:
    digits = "".join(character for character in str(value or "") if character.isdigit())
    return digits[-6:] if len(digits) >= 6 else digits.zfill(6) if digits else ""


def exchange_for_code(code: str) -> str:
    return "XSHG" if str(code).startswith(("5", "6", "9")) else "XSHE"


@dataclass(frozen=True)
class SecurityRecord:
    security_id: str
    code: str
    name: str
    exchange: str
    listing_status: str
    trading_status: str
    list_date: str
    delist_date: str
    aliases: tuple[str, ...]
    former_codes: tuple[str, ...]
    source: str
    source_updated_at: str
    quality_flags: tuple[str, ...]

    def __post_init__(self) -> None:
        if not _CODE_RE.fullmatch(self.code):
            raise ValueError("security code must contain six digits")
        if self.listing_status not in _VALID_LISTING_STATUS:
            raise ValueError(f"invalid listing status: {self.listing_status}")
        if self.trading_status not in _VALID_TRADING_STATUS:
            raise ValueError(f"invalid trading status: {self.trading_status}")


@dataclass(frozen=True)
class SecurityResolution:
    status: str
    record: SecurityRecord | None = None
    candidates: tuple[SecurityRecord, ...] = ()


class SecurityMaster:
    FIELDNAMES = (
        "security_id",
        "code",
        "name",
        "exchange",
        "listing_status",
        "trading_status",
        "list_date",
        "delist_date",
        "aliases",
        "former_codes",
        "source",
        "source_updated_at",
        "quality_flags",
    )

    def __init__(self, records: Iterable[SecurityRecord]) -> None:
        self.records = tuple(records)
        self._index: dict[str, list[SecurityRecord]] = {}
        for record in self.records:
            keys = {record.code, *(normalize_security_code(code) for code in record.former_codes)}
            keys.update(normalize_security_name(value) for value in (record.name, *record.aliases))
            for key in filter(None, keys):
                self._index.setdefault(key, []).append(record)

    @property
    def ambiguous_aliases(self) -> dict[str, tuple[SecurityRecord, ...]]:
        return {
            key: tuple(values)
            for key, values in self._index.items()
            if len({item.security_id for item in values if item.listing_status == "listed"}) > 1
        }

    def resolve(self, value: Any) -> SecurityResolution:
        raw = str(value or "").strip()
        code = normalize_security_code(raw) if any(character.isdigit() for character in raw) else ""
        key = code if _CODE_RE.fullmatch(code) else normalize_security_name(raw)
        candidates = tuple(dict.fromkeys(self._index.get(key, ())))
        if not candidates:
            return SecurityResolution(status="not_found")
        active = tuple(item for item in candidates if item.listing_status == "listed")
        preferred = active or candidates
        if len({item.security_id for item in preferred}) > 1:
            return SecurityResolution(status="ambiguous", candidates=preferred)
        return SecurityResolution(status="resolved", record=preferred[0], candidates=preferred)

    def save(self, csv_path: str | Path, metadata_path: str | Path) -> None:
        destination = Path(csv_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        rows: list[dict[str, Any]] = []
        for record in self.records:
            row = asdict(record)
            for key in ("aliases", "former_codes", "quality_flags"):
                row[key] = json.dumps(row[key], ensure_ascii=False, separators=(",", ":"))
            rows.append(row)
        _atomic_write_csv(destination, rows, self.FIELDNAMES)
        metadata = {
            "generated_at": datetime.now().astimezone().isoformat(),
            "record_count": len(self.records),
            "listed_count": sum(item.listing_status == "listed" for item in self.records),
            "ambiguous_alias_count": len(self.ambiguous_aliases),
            "quality_flag_count": sum(bool(item.quality_flags) for item in self.records),
        }
        _atomic_write_text(Path(metadata_path), json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")

    @classmethod
    def load(cls, path: str | Path) -> "SecurityMaster":
        source = Path(path)
        if not source.exists():
            return cls(())
        records: list[SecurityRecord] = []
        with source.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                for key in ("aliases", "former_codes", "quality_flags"):
                    try:
                        row[key] = tuple(json.loads(row.get(key) or "[]"))
                    except (TypeError, json.JSONDecodeError):
                        row[key] = ()
                records.append(SecurityRecord(**{key: row.get(key, "") for key in cls.FIELDNAMES}))
        return cls(records)


def normalize_baostock_rows(
    rows: Iterable[dict[str, Any]],
    *,
    as_of: str,
    source_updated_at: str,
) -> list[SecurityRecord]:
    current_date = date.fromisoformat(as_of)
    records: list[SecurityRecord] = []
    for row in rows:
        raw_code = str(row.get("code") or "")
        code = normalize_security_code(raw_code)
        if not _CODE_RE.fullmatch(code) or str(row.get("type") or "1") not in {"1", ""}:
            continue
        exchange = "XSHG" if raw_code.lower().startswith("sh.") else exchange_for_code(code)
        list_date = str(row.get("ipoDate") or "")[:10]
        delist_date = str(row.get("outDate") or "")[:10]
        status = str(row.get("status") or "")
        listing_status = "unknown"
        if list_date:
            try:
                if date.fromisoformat(list_date) > current_date:
                    listing_status = "pre_listing"
            except ValueError:
                pass
        if delist_date:
            try:
                if date.fromisoformat(delist_date) <= current_date:
                    listing_status = "delisted"
            except ValueError:
                pass
        if listing_status == "unknown":
            listing_status = "listed" if status == "1" else "delisted" if status == "0" else "unknown"
        trading_status = "active" if listing_status == "listed" else "not_trading"
        records.append(
            SecurityRecord(
                security_id=f"{exchange}:{code}",
                code=code,
                name=str(row.get("code_name") or code).strip(),
                exchange=exchange,
                listing_status=listing_status,
                trading_status=trading_status,
                list_date=list_date,
                delist_date=delist_date,
                aliases=(),
                former_codes=(),
                source="baostock.query_stock_basic",
                source_updated_at=source_updated_at,
                quality_flags=(),
            )
        )
    return records


def build_security_master(
    current: Iterable[SecurityRecord],
    *,
    previous: SecurityMaster | None = None,
    overrides: Iterable[dict[str, str]] = (),
    minimum_coverage_ratio: float = 0.8,
) -> tuple[SecurityMaster, dict[str, Any]]:
    incoming = list(current)
    previous_records = {item.code: item for item in (previous.records if previous else ())}
    if previous_records and len(incoming) < len(previous_records) * max(0.0, minimum_coverage_ratio):
        raise ValueError(
            f"security-master coverage collapse: {len(incoming)}/{len(previous_records)} records"
        )
    override_by_new = {item["new_code"]: item for item in overrides}
    merged: list[SecurityRecord] = []
    changed_identity_count = 0
    for record in incoming:
        prior = previous_records.get(record.code)
        aliases = set(record.aliases)
        former_codes = set(record.former_codes)
        flags = set(record.quality_flags)
        security_id = record.security_id
        if prior:
            security_id = prior.security_id
            aliases.update(prior.aliases)
            former_codes.update(prior.former_codes)
            if normalize_security_name(prior.name) != normalize_security_name(record.name):
                aliases.add(prior.name)
                flags.add("name_changed")
                changed_identity_count += 1
        override = override_by_new.get(record.code)
        if override:
            old_code = override["old_code"]
            former_codes.add(old_code)
            flags.add("code_changed")
            prior_by_old = previous_records.get(old_code)
            if prior_by_old:
                security_id = prior_by_old.security_id
                aliases.add(prior_by_old.name)
                aliases.update(prior_by_old.aliases)
                former_codes.update(prior_by_old.former_codes)
            changed_identity_count += 1
        aliases.discard(record.name)
        merged.append(
            SecurityRecord(
                **{
                    **asdict(record),
                    "security_id": security_id,
                    "aliases": tuple(sorted(filter(None, aliases))),
                    "former_codes": tuple(sorted(filter(None, former_codes))),
                    "source": "merged" if prior or override else record.source,
                    "quality_flags": tuple(sorted(flags)),
                }
            )
        )
    master = SecurityMaster(merged)
    metadata = {
        "record_count": len(master.records),
        "previous_record_count": len(previous_records),
        "source_coverage_ratio": (
            round(len(master.records) / len(previous_records), 6) if previous_records else 1.0
        ),
        "changed_identity_count": changed_identity_count,
        "ambiguous_alias_count": len(master.ambiguous_aliases),
    }
    return master, metadata


def load_code_change_overrides(path: str | Path) -> list[dict[str, str]]:
    source = Path(path)
    if not source.exists():
        return []
    payload = json.loads(source.read_text(encoding="utf-8"))
    changes = payload.get("changes") if isinstance(payload, dict) else None
    if not isinstance(changes, list):
        raise ValueError("code-change overrides require a changes list")
    normalized: list[dict[str, str]] = []
    edges: dict[str, str] = {}
    for item in changes:
        if not isinstance(item, dict):
            raise ValueError("each code change must be an object")
        old_code = str(item.get("old_code") or "")
        new_code = str(item.get("new_code") or "")
        if not _CODE_RE.fullmatch(old_code) or not _CODE_RE.fullmatch(new_code):
            raise ValueError("old_code and new_code must contain six digits")
        if old_code == new_code:
            raise ValueError("old_code and new_code must differ")
        effective_date = str(item.get("effective_date") or "")
        try:
            date.fromisoformat(effective_date)
        except ValueError as exc:
            raise ValueError("effective_date must use YYYY-MM-DD") from exc
        if old_code in edges:
            raise ValueError(f"duplicate old_code: {old_code}")
        edges[old_code] = new_code
        normalized.append(
            {
                "old_code": old_code,
                "new_code": new_code,
                "effective_date": effective_date,
                "reason": str(item.get("reason") or "manual_override"),
            }
        )
    for start in edges:
        seen: set[str] = set()
        cursor = start
        while cursor in edges:
            if cursor in seen:
                raise ValueError("code-change override cycle detected")
            seen.add(cursor)
            cursor = edges[cursor]
    return normalized


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _atomic_write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: Iterable[str]) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
