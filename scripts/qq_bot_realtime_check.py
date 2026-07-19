#!/usr/bin/env python3
"""Validate the configured QQ bot realtime source."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def format_text(result: dict) -> str:
    lines = [
        f"Realtime Source: {result.get('status')}",
        f"- source: {result.get('source')}",
        f"- quote_status: {result.get('quote_status')}, stale={result.get('quote_stale')}",
        f"- sector_status: {result.get('sector_status')}, stale={result.get('sector_stale')}",
        f"- latest_quote_time: {result.get('latest_quote_time') or '--'}",
        f"- trading_time: {result.get('trading_time')}",
    ]
    if result.get("reason"):
        lines.append(f"- reason: {result.get('reason')}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check configured QQ bot realtime source.")
    parser.add_argument("--code", action="append", default=[], help="sample stock code, can be repeated")
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument("--env-file", default=str(PROJECT_ROOT / "config" / "qq_bot.env"), help="local env file")
    args = parser.parse_args(argv)

    from qq_bot.env_loader import load_env_file

    load_env_file(args.env_file)
    from qq_bot.realtime_validation import validate_realtime_source

    result = validate_realtime_source(codes=args.code or ["300390"])
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(format_text(result))
    if result.get("status") == "failed":
        return 2
    return 1 if result.get("status") == "degraded" else 0


if __name__ == "__main__":
    raise SystemExit(main())
