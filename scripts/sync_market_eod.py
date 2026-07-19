#!/usr/bin/env python3
"""Run the post-close full-market incremental synchronization."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Synchronize the A-share full-market daily cache after close.")
    parser.add_argument("--env-file", default=str(PROJECT_ROOT / "config" / "qq_bot.env"))
    parser.add_argument("--target-date", default="", help="explicit YYYY-MM-DD; empty uses the current weekday")
    parser.add_argument("--dry-run", action="store_true", help="fetch and validate without changing the cache")
    parser.add_argument("--retry-missing", action=argparse.BooleanOptionalAction, default=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from qq_bot.env_loader import load_env_file

    load_env_file(args.env_file)
    from qq_bot.market_sync import MarketEODSync

    result = MarketEODSync.from_config().run(
        target_date=args.target_date,
        dry_run=args.dry_run,
        retry_missing=args.retry_missing,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result.get("result") == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
