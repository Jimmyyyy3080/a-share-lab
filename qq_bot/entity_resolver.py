"""Deterministic stock and sector entity resolution for QQ questions."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
import csv
import json
from pathlib import Path
import re
from typing import Any, Iterable

from qq_bot.security_master import SecurityMaster, normalize_security_name


@dataclass(frozen=True)
class EntityCandidate:
    kind: str
    canonical_id: str
    name: str
    confidence: float
    match_type: str
    matched_alias: str = ""


@dataclass(frozen=True)
class EntityResolution:
    status: str
    query: str
    selected: EntityCandidate | None = None
    candidates: tuple[EntityCandidate, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "query": self.query,
            "selected": asdict(self.selected) if self.selected else None,
            "candidates": [asdict(item) for item in self.candidates],
        }


@dataclass(frozen=True)
class EntityMention:
    """An exact entity mention inside normalized user text."""

    candidate: EntityCandidate
    start: int
    end: int
    matched_text: str


def normalize_entity_text(value: Any) -> str:
    text = str(value or "").strip().upper()
    text = re.sub(r"[\s·・_\-—（）()【】\[\].。]+", "", text)
    return normalize_security_name(text)


def _code_from(value: Any) -> str:
    match = re.search(r"(?<!\d)(\d{6})(?!\d)", str(value or ""))
    return match.group(1) if match else ""


_GENERIC_RESEARCH_ROLES = {
    "龙头",
    "龙一",
    "龙二",
    "前排",
    "核心",
    "核心股",
    "代表",
    "代表股",
    "领涨",
    "领涨股",
    "带队",
    "中军",
}


def _short_aliases(name: str) -> set[str]:
    normalized = normalize_entity_text(name)
    values = {normalized}
    for suffix in ("股份有限公司", "有限责任公司", "股份", "集团", "科技", "新能", "时代"):
        if normalized.endswith(suffix) and len(normalized) > len(suffix) + 1:
            values.add(normalized[: -len(suffix)])
    if len(normalized) == 4:
        values.add(normalized[:2])
        trailing = normalized[-2:]
        # Keep established shorthands such as 贵州茅台 -> 茅台 and
        # 金刚光伏 -> 光伏. "医药" is too generic: dozens of listed companies
        # share it and it shadows the canonical sector name.
        if trailing not in {"医药"}:
            values.add(trailing)
    return {
        item
        for item in values
        if len(item) >= 2 and item not in _GENERIC_RESEARCH_ROLES
    }


def _sector_board_aliases(name: str) -> set[str]:
    normalized = normalize_entity_text(name)
    values = {normalized}
    for suffix in ("概念", "板块", "行业"):
        if normalized.endswith(suffix) and len(normalized) > len(suffix) + 1:
            values.add(normalized[: -len(suffix)])
    hierarchy_stripped = re.sub(r"[ⅠⅡⅢIV]+$", "", normalized)
    if len(hierarchy_stripped) >= 2:
        values.add(hierarchy_stripped)
    return {item for item in values if len(item) >= 2}


_TEMPORAL_LEXEMES = {
    "今天",
    "今日",
    "明天",
    "昨日",
    "昨天",
    "当前",
    "现在",
    "近期",
    "最近",
    "本周",
    "上周",
    "下周",
    "本月",
    "上月",
    "下月",
    "今年",
    "去年",
}


def _mention_priority(mention: EntityMention) -> int:
    return {
        "code": 4,
        "exact_name": 3,
        "alias": 2,
        "generated_alias": 1,
    }.get(mention.candidate.match_type, 0)


def _edit_distance(left: str, right: str) -> int:
    previous = list(range(len(right) + 1))
    for row, left_char in enumerate(left, start=1):
        current = [row]
        for column, right_char in enumerate(right, start=1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[column] + 1,
                    previous[column - 1] + (left_char != right_char),
                )
            )
        previous = current
    return previous[-1]


def _fuzzy_score(query: str, alias: str) -> float:
    if not query or not alias:
        return 0.0
    distance = _edit_distance(query, alias)
    if distance == 1 and max(len(query), len(alias)) >= 4:
        return 0.9
    return round(SequenceMatcher(None, query, alias).ratio(), 6)


class EntityResolver:
    def __init__(self, candidates: Iterable[tuple[EntityCandidate, Iterable[str]]]) -> None:
        self._entries: list[tuple[EntityCandidate, tuple[str, ...]]] = []
        self._exact: dict[tuple[str, str], list[EntityCandidate]] = {}
        for candidate, aliases in candidates:
            normalized_aliases = tuple(sorted({normalize_entity_text(alias) for alias in aliases if normalize_entity_text(alias)}))
            self._entries.append((candidate, normalized_aliases))
            for alias in normalized_aliases:
                match_type = "exact_name" if alias == normalize_entity_text(candidate.name) else "alias"
                confidence = 1.0 if match_type == "exact_name" else 0.98
                self._exact.setdefault((candidate.kind, alias), []).append(
                    EntityCandidate(
                        candidate.kind,
                        candidate.canonical_id,
                        candidate.name,
                        confidence,
                        match_type,
                        alias,
                    )
                )

    @classmethod
    def from_paths(
        cls,
        security_master_path: str | Path,
        sector_aliases_path: str | Path | None = None,
        sector_catalog_path: str | Path | None = None,
    ) -> "EntityResolver":
        entries: list[tuple[EntityCandidate, Iterable[str]]] = []
        curated_sector_aliases: set[str] = set()
        master = SecurityMaster.load(security_master_path)
        for record in master.records:
            aliases = set(record.aliases) | set(record.former_codes) | _short_aliases(record.name) | {record.code}
            entries.append((EntityCandidate("stock", record.code, record.name, 1.0, "canonical"), aliases))
        if sector_aliases_path and Path(sector_aliases_path).exists():
            try:
                payload = json.loads(Path(sector_aliases_path).read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                payload = {}
            for item in payload.get("sectors") or []:
                name = str(item.get("name") or "").strip()
                if not name:
                    continue
                aliases = {name, *(str(alias) for alias in item.get("aliases") or [])}
                curated_sector_aliases.update(
                    normalize_entity_text(alias)
                    for alias in aliases
                    if normalize_entity_text(alias)
                )
                entries.append((EntityCandidate("sector", name, name, 1.0, "canonical"), aliases))
        if sector_catalog_path and Path(sector_catalog_path).exists():
            try:
                with Path(sector_catalog_path).open(encoding="utf-8-sig", newline="") as handle:
                    for row in csv.DictReader(handle):
                        name = str(row.get("board_name") or "").strip()
                        if not name:
                            continue
                        canonical_name = normalize_entity_text(name)
                        if canonical_name in curated_sector_aliases:
                            continue
                        aliases = {
                            alias
                            for alias in _sector_board_aliases(name)
                            if alias == canonical_name or alias not in curated_sector_aliases
                        }
                        entries.append(
                            (
                                EntityCandidate("sector", name, name, 1.0, "canonical"),
                                aliases,
                            )
                        )
            except (OSError, csv.Error):
                pass
        return cls(entries)

    @classmethod
    def from_default_paths(cls) -> "EntityResolver":
        from qq_bot.config import (
            SECTOR_ALIASES_PATH,
            SECTOR_BOARD_SUMMARY_PATH,
            SECURITY_MASTER_PATH,
        )

        return cls.from_paths(
            SECURITY_MASTER_PATH,
            SECTOR_ALIASES_PATH,
            SECTOR_BOARD_SUMMARY_PATH,
        )

    def resolve(self, value: Any, *, expected_kind: str = "") -> EntityResolution:
        raw = str(value or "").strip()
        code = _code_from(raw)
        query = code or normalize_entity_text(raw)
        if not code and query in _GENERIC_RESEARCH_ROLES and expected_kind in {"", "stock"}:
            return EntityResolution("unknown", raw)
        kinds = (expected_kind,) if expected_kind else ("stock", "sector")
        exact: dict[str, EntityCandidate] = {}
        for kind in kinds:
            for item in self._exact.get((kind, query), ()):
                exact[item.canonical_id] = item
        if len(exact) == 1:
            selected = next(iter(exact.values()))
            if code:
                selected = EntityCandidate(
                    selected.kind,
                    selected.canonical_id,
                    selected.name,
                    1.0,
                    "code",
                    code,
                )
            return EntityResolution("resolved", raw, selected, (selected,))
        if len(exact) > 1:
            return EntityResolution("ambiguous", raw, candidates=tuple(sorted(exact.values(), key=lambda item: item.canonical_id)))

        best_by_entity: dict[tuple[str, str], EntityCandidate] = {}
        for base, aliases in self._entries:
            if base.kind not in kinds:
                continue
            for alias in aliases:
                score = _fuzzy_score(query, alias)
                key = (base.kind, base.canonical_id)
                current = best_by_entity.get(key)
                if current is None or score > current.confidence:
                    best_by_entity[key] = EntityCandidate(
                        base.kind,
                        base.canonical_id,
                        base.name,
                        score,
                        "fuzzy",
                        alias,
                    )
        ranked = sorted(best_by_entity.values(), key=lambda item: (-item.confidence, item.canonical_id))
        if not ranked or ranked[0].confidence < 0.72:
            return EntityResolution("unknown", raw)
        contenders = tuple(item for item in ranked[:5] if item.confidence >= max(0.72, ranked[0].confidence - 0.08))
        if ranked[0].confidence >= 0.86 and (len(ranked) == 1 or ranked[0].confidence - ranked[1].confidence >= 0.08):
            return EntityResolution("resolved", raw, ranked[0], (ranked[0],))
        return EntityResolution("ambiguous", raw, candidates=contenders)

    def find_mentions(self, value: Any, *, expected_kind: str = "") -> tuple[EntityMention, ...]:
        """Return all exact code/name/alias mentions without fuzzy whole-message matching.

        Offsets refer to ``normalize_entity_text(value)``. Keeping this scanner exact is
        intentional: fuzzy matching is useful for one explicit lookup, but applying it
        to every substring in a multi-question message creates destructive false
        positives.
        """

        text = normalize_entity_text(value)
        if not text:
            return ()
        mentions: list[EntityMention] = []
        kinds = {expected_kind} if expected_kind else {"stock", "sector"}
        for base, aliases in self._entries:
            if base.kind not in kinds:
                continue
            canonical_name = normalize_entity_text(base.name)
            generated_aliases = (
                _short_aliases(base.name) - {canonical_name}
                if base.kind == "stock"
                else set()
            )
            for alias in aliases:
                if len(alias) < 2:
                    continue
                if alias in generated_aliases and alias in _TEMPORAL_LEXEMES:
                    continue
                offset = 0
                while True:
                    start = text.find(alias, offset)
                    if start < 0:
                        break
                    end = start + len(alias)
                    match_type = (
                        "code"
                        if base.kind == "stock" and alias == base.canonical_id
                        else "exact_name"
                        if alias == canonical_name
                        else "generated_alias"
                        if alias in generated_aliases
                        else "alias"
                    )
                    if (
                        base.kind == "stock"
                        and alias in _GENERIC_RESEARCH_ROLES
                        and match_type != "exact_name"
                    ):
                        offset = start + 1
                        continue
                    mentions.append(
                        EntityMention(
                            candidate=EntityCandidate(
                                base.kind,
                                base.canonical_id,
                                base.name,
                                1.0
                                if match_type in {"code", "exact_name"}
                                else 0.98
                                if match_type == "alias"
                                else 0.9,
                                match_type,
                                alias,
                            ),
                            start=start,
                            end=end,
                            matched_text=alias,
                        )
                    )
                    offset = start + 1

        # The same entity often matches both its full name and a shorter alias at the
        # same position. Keep the longest representation while preserving genuine
        # cross-kind collisions for the caller to disambiguate.
        best: dict[tuple[str, str, int], EntityMention] = {}
        for mention in mentions:
            key = (
                mention.candidate.kind,
                mention.candidate.canonical_id,
                mention.start,
            )
            current = best.get(key)
            if current is None or (mention.end - mention.start) > (current.end - current.start):
                best[key] = mention

        ordered = sorted(
            best.values(),
            key=lambda item: (
                -(item.end - item.start),
                -_mention_priority(item),
                item.start,
                item.candidate.kind,
                item.candidate.canonical_id,
            ),
        )
        filtered: list[EntityMention] = []
        for mention in ordered:
            duplicate_container = next(
                (
                    item
                    for item in filtered
                    if item.start <= mention.start
                    and item.end >= mention.end
                    and (
                        item.start < mention.start
                        or item.end > mention.end
                        or _mention_priority(item) > _mention_priority(mention)
                        or (
                            item.candidate.kind == mention.candidate.kind
                            and item.candidate.canonical_id == mention.candidate.canonical_id
                        )
                    )
                ),
                None,
            )
            if duplicate_container is None:
                filtered.append(mention)
        return tuple(
            sorted(
                filtered,
                key=lambda item: (
                    item.start,
                    -(item.end - item.start),
                    -_mention_priority(item),
                    item.candidate.kind,
                    item.candidate.canonical_id,
                ),
            )
        )
