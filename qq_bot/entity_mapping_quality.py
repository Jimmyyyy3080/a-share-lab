"""Validation and atomic publication for stock, industry, and concept mappings."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import shutil
from typing import Any

import pandas as pd


SCHEMA_VERSION = "1.0"
_MISSING_LABELS = {"", "待补充", "待人工补充", "未分类", "未知", "NAN", "NONE"}


def _read_csv(path: Path, *, dtypes: dict[str, Any] | None = None) -> pd.DataFrame:
    if not path.is_file() or not path.stat().st_size:
        return pd.DataFrame()
    try:
        return pd.read_csv(path, dtype=dtypes or {}, low_memory=False).fillna("")
    except (OSError, ValueError, pd.errors.ParserError):
        return pd.DataFrame()


def _codes(frame: pd.DataFrame) -> pd.Series:
    if "stock_code" not in frame:
        return pd.Series(dtype=str)
    return frame["stock_code"].astype(str).str.replace(r"\D", "", regex=True).str.zfill(6)


def _coverage(values: pd.Series, total: int) -> float:
    if total <= 0:
        return 0.0
    normalized = values.astype(str).str.strip().str.upper()
    return round(float((~normalized.isin(_MISSING_LABELS)).sum()) / total, 6)


def _latest_effective_time(frames: list[tuple[pd.DataFrame, str]]) -> str:
    latest = ""
    for frame, column in frames:
        if column not in frame:
            continue
        values = frame[column].astype(str).str.slice(0, 19)
        if not values.empty:
            latest = max(latest, str(values.max()))
    return latest


def validate_entity_mapping(
    stock_basic: str | Path,
    membership: str | Path,
    board_members: str | Path,
    *,
    now: datetime,
    max_age_days: int = 3,
) -> dict[str, Any]:
    stock = _read_csv(Path(stock_basic), dtypes={"stock_code": str})
    memberships = _read_csv(Path(membership), dtypes={"stock_code": str})
    members = _read_csv(Path(board_members), dtypes={"stock_code": str, "board_code": str})
    reasons: list[str] = []
    required_stock = {"stock_code", "stock_name", "industry"}
    required_membership = {"stock_code", "stock_name"}
    required_members = {"stock_code", "board_code", "board_name"}
    if stock.empty or not required_stock.issubset(stock.columns):
        reasons.append("stock_basic_missing_or_invalid")
    if memberships.empty or not required_membership.issubset(memberships.columns):
        reasons.append("membership_missing_or_invalid")
    if members.empty or not required_members.issubset(members.columns):
        reasons.append("board_members_missing_or_invalid")

    stock_codes = _codes(stock)
    membership_codes = _codes(memberships)
    member_codes = _codes(members)
    stock_set = set(stock_codes[stock_codes.str.fullmatch(r"\d{6}", na=False)])
    membership_set = set(membership_codes[membership_codes.str.fullmatch(r"\d{6}", na=False)])
    member_set = set(member_codes[member_codes.str.fullmatch(r"\d{6}", na=False)])
    stock_count = len(stock_set)
    duplicate_stock = int(stock_codes.duplicated().sum()) if not stock_codes.empty else 0
    duplicate_membership = int(membership_codes.duplicated().sum()) if not membership_codes.empty else 0
    relation_frame = members.assign(_stock_code=member_codes) if not members.empty else members
    duplicate_relations = (
        int(relation_frame.duplicated(["_stock_code", "board_code"]).sum())
        if not relation_frame.empty and "board_code" in relation_frame
        else 0
    )
    orphan_membership = sorted(membership_set - stock_set)
    orphan_members = sorted(member_set - stock_set)
    name_coverage = _coverage(stock.get("stock_name", pd.Series(dtype=str)), len(stock))
    industry_coverage = _coverage(stock.get("industry", pd.Series(dtype=str)), len(stock))
    concept_join_coverage = round(len(stock_set & membership_set) / stock_count, 6) if stock_count else 0.0
    membership_times = pd.to_datetime(
        memberships.get("fetched_at", pd.Series(dtype=str)),
        errors="coerce",
    )
    fresh_cutoff = pd.Timestamp(now - timedelta(days=max(0, int(max_age_days))))
    fresh_membership_count = int(membership_times.ge(fresh_cutoff).sum())
    fresh_membership_ratio = (
        round(fresh_membership_count / len(memberships), 6) if len(memberships) else 0.0
    )
    effective_time = _latest_effective_time(
        [
            (stock, "updated_at"),
            (memberships, "fetched_at"),
            (members, "fetched_at"),
        ]
    )
    try:
        effective_date = datetime.fromisoformat(effective_time.replace("Z", "+00:00")).date()
        age_days = max(0, (now.date() - effective_date).days)
    except ValueError:
        age_days = None
        reasons.append("mapping_effective_time_missing")

    if duplicate_stock:
        reasons.append("duplicate_stock_codes")
    if duplicate_membership:
        reasons.append("duplicate_membership_codes")
    if duplicate_relations:
        reasons.append("duplicate_board_relationships")
    if orphan_membership:
        reasons.append("orphan_membership_codes")
    if orphan_members:
        reasons.append("orphan_board_members")
    if name_coverage < 0.99:
        reasons.append("stock_name_coverage_below_threshold")
    if industry_coverage < 0.95:
        reasons.append("industry_coverage_below_threshold")
    if concept_join_coverage < 0.95:
        reasons.append("concept_join_coverage_below_threshold")
    if fresh_membership_ratio < 0.95:
        reasons.append("mapping_snapshot_stale")

    blocking = any(
        reason
        for reason in reasons
        if reason
        not in {
            "mapping_effective_time_missing",
            "mapping_snapshot_stale",
        }
    )
    if age_days is not None and age_days > max(0, int(max_age_days)):
        reasons.append("mapping_snapshot_stale")
    status = "failed" if blocking else "degraded" if reasons else "healthy"
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "generated_at": now.astimezone().isoformat(timespec="seconds"),
        "effective_time": effective_time,
        "age_days": age_days,
        "max_age_days": max(0, int(max_age_days)),
        "stock_count": stock_count,
        "membership_count": len(membership_set),
        "board_member_row_count": len(members),
        "duplicate_stock_code_count": duplicate_stock,
        "duplicate_membership_code_count": duplicate_membership,
        "duplicate_board_relationship_count": duplicate_relations,
        "orphan_membership_count": len(orphan_membership),
        "orphan_member_count": len(orphan_members),
        "name_coverage_ratio": name_coverage,
        "industry_coverage_ratio": industry_coverage,
        "concept_join_coverage_ratio": concept_join_coverage,
        "fresh_membership_count": fresh_membership_count,
        "fresh_membership_ratio": fresh_membership_ratio,
        "reasons": sorted(set(reasons)),
    }


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def publish_mapping_snapshot(
    *,
    stock_basic_temp: Path,
    membership_temp: Path,
    board_members_temp: Path,
    stock_basic_target: Path,
    membership_target: Path,
    board_members_target: Path,
    status_path: Path,
    now: datetime,
    max_age_days: int = 3,
) -> dict[str, Any]:
    status = validate_entity_mapping(
        stock_basic_temp,
        membership_temp,
        board_members_temp,
        now=now,
        max_age_days=max_age_days,
    )
    status["published"] = status["status"] != "failed"
    if status["published"]:
        for candidate, target in (
            (stock_basic_temp, stock_basic_target),
            (membership_temp, membership_target),
            (board_members_temp, board_members_target),
        ):
            target.parent.mkdir(parents=True, exist_ok=True)
            staged = target.with_suffix(target.suffix + ".publish.tmp")
            shutil.copy2(candidate, staged)
            os.replace(staged, target)
    _atomic_write_json(status_path, status)
    return status
