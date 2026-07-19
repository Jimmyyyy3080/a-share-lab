#!/usr/bin/env python3
"""Refresh the local security master without risking the last usable snapshot."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any, Callable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from qq_bot.security_master import (  # noqa: E402
    SecurityMaster,
    build_security_master,
    load_code_change_overrides,
    normalize_baostock_rows,
)


def fetch_baostock_rows(retries: int = 2) -> list[dict[str, str]]:
    import baostock as bs

    last_error = ""
    for attempt in range(max(1, min(int(retries), 5))):
        login = bs.login()
        try:
            if getattr(login, "error_code", "1") != "0":
                last_error = str(getattr(login, "error_msg", "login failed"))
                continue
            result = bs.query_stock_basic(code_name="", code="")
            fields = list(getattr(result, "fields", ()) or ())
            rows: list[dict[str, str]] = []
            while result.next():
                row = result.get_row_data()
                rows.append(dict(zip(fields, row)))
            if rows:
                return rows
            last_error = str(getattr(result, "error_msg", "empty response") or "empty response")
        finally:
            try:
                bs.logout()
            except Exception:
                pass
        if attempt + 1 < retries:
            time.sleep(min(2**attempt, 4))
    raise RuntimeError(f"baostock security-master refresh failed: {last_error or 'empty response'}")


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def run_sync(
    *,
    output_path: str | Path,
    status_path: str | Path,
    overrides_path: str | Path,
    offline: bool = False,
    dry_run: bool = False,
    retries: int = 2,
    minimum_coverage_ratio: float = 0.8,
    fetcher: Callable[[int], list[dict[str, str]]] = fetch_baostock_rows,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or datetime.now().astimezone()
    destination = Path(output_path)
    status_destination = Path(status_path)
    previous = SecurityMaster.load(destination)
    base = {
        "generated_at": current.isoformat(timespec="seconds"),
        "output_path": str(destination),
        "previous_record_count": len(previous.records),
    }
    if offline:
        result = {
            **base,
            "result": "offline_preserved",
            "record_count": len(previous.records),
            "reason": "Offline mode keeps the previous local security master.",
        }
        _write_json_atomic(status_destination, result)
        return result
    try:
        raw_rows = fetcher(retries)
        normalized = normalize_baostock_rows(
            raw_rows,
            as_of=current.date().isoformat(),
            source_updated_at=current.isoformat(timespec="seconds"),
        )
        overrides = load_code_change_overrides(overrides_path)
        master, metadata = build_security_master(
            normalized,
            previous=previous,
            overrides=overrides,
            minimum_coverage_ratio=minimum_coverage_ratio,
        )
    except Exception as exc:
        result = {
            **base,
            "result": "failed_preserved" if previous.records else "failed",
            "record_count": len(previous.records),
            "reason": str(exc),
        }
        _write_json_atomic(status_destination, result)
        return result
    result = {
        **base,
        **metadata,
        "result": "dry_run" if dry_run else "success",
        "reason": "Validated without replacement." if dry_run else "Security master refreshed.",
    }
    if not dry_run:
        master.save(destination, status_destination)
    _write_json_atomic(status_destination, result)
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Refresh the auditable A-share security master.")
    parser.add_argument("--output", default=str(PROJECT_ROOT / "data" / "security_master.csv"))
    parser.add_argument("--status", default=str(PROJECT_ROOT / "outputs" / "security_master_status.json"))
    parser.add_argument("--overrides", default=str(PROJECT_ROOT / "config" / "security_code_changes.json"))
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--minimum-coverage-ratio", type=float, default=0.8)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_sync(
        output_path=args.output,
        status_path=args.status,
        overrides_path=args.overrides,
        offline=args.offline,
        dry_run=args.dry_run,
        retries=args.retries,
        minimum_coverage_ratio=args.minimum_coverage_ratio,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["result"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
