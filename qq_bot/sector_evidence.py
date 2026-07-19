"""Deterministic realtime sector matching and aggregation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import json
import math
from pathlib import Path
import unicodedata
from typing import Iterable

from qq_bot.config import QQ_BOT_MARKET_NEWS_CACHE_PATH, SECTOR_ALIASES_PATH


PUBLIC_NEWS_FIELDS = (
    "source",
    "source_id",
    "time",
    "title",
    "summary",
    "url",
    "related_stocks",
    "category",
    "impact_direction",
    "themes",
)
PUBLIC_NEWS_SCALAR_FIELDS = tuple(field for field in PUBLIC_NEWS_FIELDS if field != "themes")
PUBLIC_NEWS_SOURCE_FIELDS = ("source", "success", "fetched_count", "matched_count", "http_status")


@dataclass(frozen=True)
class SectorDefinition:
    name: str
    aliases: tuple[str, ...] = ()
    source_names: tuple[str, ...] = ()


def _normalize_name(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    return "".join(text.split()).casefold()


def _clean_name(value: object) -> str:
    return unicodedata.normalize("NFKC", str(value or "")).strip()


def _string_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(name for item in value if (name := _clean_name(item)))


def load_sector_definition(name: str, path: Path = SECTOR_ALIASES_PATH) -> SectorDefinition:
    requested_name = _clean_name(name)
    fallback = SectorDefinition(requested_name)
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        sectors = payload.get("sectors") if isinstance(payload, dict) else None
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
        return fallback
    if not isinstance(sectors, list):
        return fallback
    requested_key = _normalize_name(requested_name)
    for item in sectors:
        if not isinstance(item, dict) or _normalize_name(item.get("name")) != requested_key:
            continue
        canonical_name = _clean_name(item.get("name")) or requested_name
        return SectorDefinition(
            name=canonical_name,
            aliases=_string_tuple(item.get("aliases")),
            source_names=_string_tuple(item.get("source_names")),
        )
    return fallback


def _number(value: object) -> float | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        text = str(value).strip()
        if text in {"", "--", "None", "nan"}:
            return None
        number = float(text)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _count(value: object) -> int | None:
    number = _number(value)
    return int(number) if number is not None and number >= 0 else None


def _is_non_finite_number(value: object) -> bool:
    try:
        if value is None or str(value).strip() in {"", "--", "None"}:
            return False
        return not math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _dedupe_strings(values: Iterable[object]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        name = _clean_name(value)
        key = _normalize_name(name)
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(name)
    return result


def _news_context_base(canonical_name: str) -> dict:
    return {
        "status": "failed",
        "source": "local_news_cache",
        "schema_version": "",
        "target_date": "",
        "generated_at": "",
        "canonical_name": _clean_name(canonical_name),
        "sources": [],
        "items": [],
        "reason": "未找到可确认的新闻催化",
    }


def _matcher_values(canonical_name: str, aliases: Iterable[str], source_names: Iterable[str]) -> list[str]:
    values: list[object] = [canonical_name]
    for group in (aliases, source_names):
        if isinstance(group, str):
            values.append(group)
        else:
            try:
                values.extend(group)
            except TypeError:
                continue
    return _dedupe_strings(values)


def load_sector_news_context(
    path: Path = QQ_BOT_MARKET_NEWS_CACHE_PATH,
    canonical_name: str = "",
    aliases: Iterable[str] = (),
    source_names: Iterable[str] = (),
    now: datetime | None = None,
) -> dict:
    """Read matching public news evidence without exposing cache failures to QQ."""

    result = _news_context_base(canonical_name)
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
        return result

    if not isinstance(payload, dict) or payload.get("schema_version") != "1.0":
        return result
    target_date = payload.get("target_date")
    generated_at = payload.get("generated_at")
    items = payload.get("items")
    sources = payload.get("sources")
    if not isinstance(target_date, str) or not isinstance(generated_at, str):
        return result
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        return result
    if not isinstance(sources, list) or not all(isinstance(item, dict) for item in sources):
        return result
    try:
        cache_date = date.fromisoformat(target_date)
        generated_time = datetime.fromisoformat(generated_at)
    except ValueError:
        return result
    if generated_time.utcoffset() is None:
        return result
    for item in items:
        if any(field in item and not isinstance(item[field], str) for field in PUBLIC_NEWS_SCALAR_FIELDS):
            return result
        themes = item.get("themes", [])
        if not isinstance(themes, list) or not all(isinstance(theme, str) for theme in themes):
            return result

    result.update(
        schema_version="1.0",
        target_date=target_date,
        generated_at=generated_at,
        sources=[
            {field: source.get(field) for field in PUBLIC_NEWS_SOURCE_FIELDS if field in source}
            for source in sources
        ],
    )
    current_date = (now or datetime.now()).date()
    if cache_date > current_date:
        return result

    matcher_keys = [_normalize_name(value) for value in _matcher_values(canonical_name, aliases, source_names)]
    matched: list[dict] = []
    for item in items:
        themes = item.get("themes") or []
        searchable = [item.get("title"), item.get("summary"), *themes]
        searchable_keys = [_normalize_name(value) for value in searchable if _normalize_name(value)]
        if not any(matcher in value for matcher in matcher_keys for value in searchable_keys):
            continue
        public_item = {field: item.get(field) for field in PUBLIC_NEWS_FIELDS if field in item}
        public_item["causality_status"] = (
            "historical_context" if cache_date < current_date else "candidate_catalyst"
        )
        matched.append(public_item)

    if not matched:
        result.update(status="empty")
        return result
    if cache_date < current_date:
        result.update(
            status="stale",
            items=matched,
            reason="匹配新闻早于当前日期，仅作为历史背景，不作为当日因果结论",
        )
        return result
    result.update(
        status="ok",
        items=matched,
        reason="找到当日匹配新闻，仅作为候选催化背景，未证明因果关系",
    )
    return result


def _empty_snapshot(canonical_name: str, now: datetime) -> dict:
    return {
        "status": "empty",
        "canonical_name": _clean_name(canonical_name),
        "matched_names": [],
        "up_count": None,
        "down_count": None,
        "flat_count": None,
        "breadth": None,
        "breadth_ratio": None,
        "change_pct": None,
        "leaders": [],
        "leader_change_pct": None,
        "latest_quote_time": "",
        "fetch_time": now.strftime("%Y-%m-%d %H:%M:%S"),
        "source": "",
        "sources": [],
        "stale": False,
        "fallback": False,
        "quality_flags": [],
        "reason": "",
    }


def _is_fallback_source(source: str) -> bool:
    lowered = source.casefold()
    return "fallback" in lowered or "cache" in lowered


def build_sector_realtime_snapshot(
    canonical_name: str,
    aliases: Iterable[str],
    source_names: Iterable[str],
    adapter: object,
    now: datetime | None = None,
) -> dict:
    current = now or datetime.now()
    result = _empty_snapshot(canonical_name, current)
    try:
        payload = adapter.sectors()
    except Exception as exc:
        result.update(status="failed", reason=str(exc), quality_flags=["source_failed"])
        return result
    if not isinstance(payload, dict):
        result.update(
            status="failed",
            reason="实时板块数据格式无效。",
            quality_flags=["invalid_source_payload"],
        )
        return result

    source_status = str(payload.get("status") or "failed").casefold()
    top_source = _clean_name(payload.get("source"))
    if source_status in {"failed", "disabled"}:
        result.update(
            status="failed",
            source=top_source,
            sources=[top_source] if top_source else [],
            reason=str(payload.get("reason") or "实时板块数据源失败。"),
            quality_flags=["source_failed" if source_status == "failed" else "source_disabled"],
        )
        return result

    rows = payload.get("sectors")
    if not isinstance(rows, list):
        result.update(
            status="failed",
            source=top_source,
            sources=[top_source] if top_source else [],
            reason="实时板块数据格式无效。",
            quality_flags=["invalid_source_payload"],
        )
        return result
    if source_status == "empty" or not rows:
        result.update(
            status="empty",
            source=top_source,
            sources=[top_source] if top_source else [],
            reason=str(payload.get("reason") or "实时板块返回为空。"),
            quality_flags=["empty_source"],
        )
        return result

    canonical_key = _normalize_name(canonical_name)
    alias_keys = {_normalize_name(value) for value in aliases if _normalize_name(value)}
    family_keys = {_normalize_name(value) for value in source_names if _normalize_name(value)}

    canonical_matches = [
        row
        for row in rows
        if isinstance(row, dict) and _normalize_name(row.get("name")) == canonical_key
    ]
    alias_matches = [
        row
        for row in rows
        if isinstance(row, dict) and _normalize_name(row.get("name")) in alias_keys
    ]
    if canonical_matches:
        matched = canonical_matches[:1]
    elif alias_matches:
        matched = alias_matches[:1]
    else:
        matched = []
        matched_keys: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            row_key = _normalize_name(row.get("name"))
            if not row_key or row_key not in family_keys or row_key in matched_keys:
                continue
            matched_keys.add(row_key)
            matched.append(row)

    if not matched:
        result.update(
            status="empty",
            source=top_source,
            sources=[top_source] if top_source else [],
            reason="未匹配到实时板块。",
            quality_flags=["no_match"],
        )
        return result

    quality_flags: list[str] = []
    if source_status == "degraded":
        quality_flags.append("source_degraded")
    elif source_status not in {"ok", "stale"}:
        quality_flags.append("unknown_source_status")
    numeric_fields = (
        "change_pct",
        "up_count",
        "down_count",
        "flat_count",
        "breadth",
        "leader_change_pct",
    )
    if any(_is_non_finite_number(row.get(field)) for row in matched for field in numeric_fields):
        quality_flags.append("invalid_numeric")
    count_fields = ("up_count", "down_count", "flat_count")
    count_values: dict[str, int | None] = {}
    missing_count_fields = 0
    partial_count_fields = 0
    for field in count_fields:
        values = [_count(row.get(field)) for row in matched]
        known = [value for value in values if value is not None]
        count_values[field] = sum(known) if known else None
        if not known:
            missing_count_fields += 1
        elif len(known) != len(matched):
            partial_count_fields += 1
    if missing_count_fields == len(count_fields):
        quality_flags.append("missing_counts")
    elif missing_count_fields or partial_count_fields:
        quality_flags.append("partial_counts")

    row_totals: list[int | None] = []
    for row in matched:
        total = _count(row.get("breadth"))
        if total is None:
            components = [_count(row.get(field)) for field in count_fields]
            if all(value is not None for value in components):
                total = sum(value for value in components if value is not None)
        row_totals.append(total)
    known_totals = [value for value in row_totals if value is not None]
    breadth = sum(known_totals) if known_totals else None

    changes = [_number(row.get("change_pct")) for row in matched]
    change_pairs = [(change, row_totals[index]) for index, change in enumerate(changes) if change is not None]
    change_pct: float | None = None
    if change_pairs:
        if all(total is not None and total > 0 for _, total in change_pairs):
            denominator = sum(total for _, total in change_pairs if total is not None)
            change_pct = sum(change * total for change, total in change_pairs if total is not None) / denominator
        else:
            change_pct = sum(change for change, _ in change_pairs) / len(change_pairs)
            quality_flags.append("unweighted_change")
    else:
        quality_flags.append("missing_change")

    up_count = count_values["up_count"]
    down_count = count_values["down_count"]
    breadth_ratio = None
    if up_count is not None and down_count is not None and up_count + down_count > 0:
        breadth_ratio = up_count / (up_count + down_count)

    leaders = _dedupe_strings(
        leader
        for row in matched
        for leader in (
            row.get("lead_names")
            if isinstance(row.get("lead_names"), (list, tuple))
            else [row.get("lead_names")]
        )
    )
    leader_changes = [value for row in matched if (value := _number(row.get("leader_change_pct"))) is not None]
    leader_change_pct = sum(leader_changes) / len(leader_changes) if leader_changes else None

    quote_times = [str(row.get("latest_quote_time") or "").strip() for row in matched]
    quote_times = [value for value in quote_times if value]
    if not quote_times:
        quality_flags.append("missing_quote_time")
    sources = _dedupe_strings(row.get("source") or top_source for row in matched)
    fallback = any(_is_fallback_source(source) for source in sources)
    if fallback:
        quality_flags.append("fallback_source")

    stale_values = [bool(row.get("stale")) for row in matched]
    stale = source_status == "stale" or bool(stale_values and all(stale_values))
    if any(stale_values) and not stale:
        quality_flags.append("partial_stale")
    if stale:
        status = "stale"
    elif quality_flags:
        status = "degraded"
    else:
        status = "ok"

    result.update(
        status=status,
        matched_names=[_clean_name(row.get("name")) for row in matched],
        up_count=up_count,
        down_count=down_count,
        flat_count=count_values["flat_count"],
        breadth=breadth,
        breadth_ratio=breadth_ratio,
        change_pct=change_pct,
        leaders=leaders,
        leader_change_pct=leader_change_pct,
        latest_quote_time=max(quote_times) if quote_times else "",
        source=sources[0] if len(sources) == 1 else "multiple" if sources else top_source,
        sources=sources or ([top_source] if top_source else []),
        stale=stale,
        fallback=fallback,
        quality_flags=quality_flags,
        reason=str(payload.get("reason") or ""),
    )
    return result
