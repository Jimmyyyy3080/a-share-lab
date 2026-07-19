#!/usr/bin/env python3
"""Generate a read-only, reference-backed repository cleanup manifest."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import subprocess
from typing import Iterable


TEXT_SUFFIXES = {".py", ".sh", ".md", ".json", ".yml", ".yaml", ".toml", ".txt", ".plist", ".service"}
GENERATED_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".html", ".txt"}
ACTIVE_ROOTS = {"qq_bot", "scripts", "config", "docs", "tests", "deploy"}


def _protected(path: Path) -> bool:
    value = path.as_posix().lower()
    parts = {part.lower() for part in path.parts}
    if path.name in {"qq_bot.env", ".env"} or path.name.endswith(".env"):
        return True
    if parts & {"repos", "sequoia-x", ".git"}:
        return True
    if value.startswith(("qq_bot/data/", "data/")):
        return True
    if value.startswith("deploy/"):
        return True
    if path.suffix.lower() in {".db", ".sqlite", ".sqlite3", ".jsonl"}:
        return True
    if any(word in value for word in ("credential", "secret", "audit_log", "snapshot")):
        return True
    return False


def classify_candidate(
    path: Path,
    *,
    references: list[str],
    replacement: str,
) -> dict[str, str]:
    """Classify one path; this function never deletes or mutates it."""
    value = path.as_posix()
    if _protected(path):
        return {"path": value, "category": "protected", "decision": "keep"}
    if references:
        return {"path": value, "category": "referenced", "decision": "keep"}
    generated = path.suffix.lower() in GENERATED_SUFFIXES and value.startswith(("output/", "outputs/"))
    if generated:
        return {"path": value, "category": "generated", "decision": "review"}
    marker = path.stem.lower()
    if replacement and any(word in marker for word in ("legacy", "obsolete", "deprecated")):
        return {"path": value, "category": "replaced_source", "decision": "delete_candidate"}
    return {"path": value, "category": "uncertain", "decision": "review"}


def _git_paths(root: Path, *args: str) -> list[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        text=True,
        capture_output=True,
        check=True,
    )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _candidate_paths(root: Path) -> list[Path]:
    tracked = _git_paths(root, "ls-files")
    untracked = _git_paths(root, "ls-files", "--others", "--exclude-standard")
    candidates: list[Path] = []
    for raw in sorted(set(tracked + untracked)):
        path = Path(raw)
        value = path.as_posix().lower()
        name = path.name.lower()
        missing_tracked = raw in tracked and not (root / path).exists()
        selected = (
            missing_tracked
            or value.startswith("output/playwright/")
            or (value.startswith("outputs/") and name.startswith("hermes_prompt_"))
            or value.startswith("output/tmp/")
            or any(word in path.stem.lower() for word in ("legacy", "obsolete", "deprecated"))
        )
        if selected:
            candidates.append(path)
    return candidates


def _reference_corpus(root: Path, paths: Iterable[str], output_path: Path) -> list[tuple[str, str]]:
    corpus: list[tuple[str, str]] = []
    output_relative = output_path.relative_to(root).as_posix() if output_path.is_absolute() else output_path.as_posix()
    for raw in paths:
        path = Path(raw)
        if raw == output_relative or not path.parts or path.parts[0] not in ACTIVE_ROOTS:
            continue
        absolute = root / path
        if not absolute.is_file() or absolute.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            if absolute.stat().st_size > 1_000_000:
                continue
            corpus.append((raw, absolute.read_text(encoding="utf-8", errors="ignore")))
        except OSError:
            continue
    return corpus


def _references(path: Path, corpus: list[tuple[str, str]]) -> list[str]:
    needles = {path.as_posix(), path.name}
    return sorted(
        raw
        for raw, body in corpus
        if raw != path.as_posix() and any(needle and needle in body for needle in needles)
    )


def _replacement(path: Path) -> str:
    value = path.as_posix().lower()
    if value.startswith(("output/", "outputs/")) and path.suffix.lower() in GENERATED_SUFFIXES:
        return "reproducible"
    return "manual review required"


def _active_reference(references: list[str]) -> str:
    active = [
        item
        for item in references
        if item.startswith(("qq_bot/", "scripts/", "config/", "deploy/"))
    ]
    return "yes" if active else "no"


def _cell(value: object) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ")


def generate_manifest(root: Path, output: Path) -> list[dict[str, str]]:
    tracked = _git_paths(root, "ls-files")
    untracked = _git_paths(root, "ls-files", "--others", "--exclude-standard")
    corpus = _reference_corpus(root, tracked + untracked, output)
    rows: list[dict[str, str]] = []
    for path in _candidate_paths(root):
        references = _references(path, corpus)
        replacement = _replacement(path)
        result = classify_candidate(path, references=references, replacement=replacement)
        exists = (root / path).exists()
        rows.append(
            {
                **result,
                "references": ", ".join(references[:8]) or "none",
                "active_entry_point": _active_reference(references),
                "replacement": replacement,
                "reproducible": "yes" if replacement == "reproducible" else "unknown",
                "exists": "yes" if exists else "already missing",
                "verification": "run full QQ smoke suite before any deletion",
            }
        )

    lines = [
        "# QQ Agent V2 Repository Cleanup Manifest",
        "",
        f"Generated: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        "",
        "This is a read-only audit. No file was deleted. Protected runtime data, credentials, external repositories, and deployment files are never deletion candidates.",
        "",
        "| Path | Category | References | Active entry point | Replacement | Reproducible | Exists | Decision | Required verification |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                _cell(row[key])
                for key in (
                    "path",
                    "category",
                    "references",
                    "active_entry_point",
                    "replacement",
                    "reproducible",
                    "exists",
                    "decision",
                    "verification",
                )
            )
            + " |"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit repository cleanup candidates without deleting files.")
    parser.add_argument("--root", default=".")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    root = Path(args.root).resolve()
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    rows = generate_manifest(root, output)
    counts = {decision: sum(row["decision"] == decision for row in rows) for decision in ("keep", "review", "delete_candidate")}
    print(f"cleanup manifest: {output}")
    print(f"rows={len(rows)} keep={counts['keep']} review={counts['review']} delete_candidate={counts['delete_candidate']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
