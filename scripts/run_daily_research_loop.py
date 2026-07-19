#!/usr/bin/env python3
"""Run the cloud-safe, trust-gated daily research loop."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run daily research selection/report pipeline")
    parser.add_argument("--target-date", default="")
    parser.add_argument("--dry-run-delivery", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--no-resume", dest="resume", action="store_false")
    parser.set_defaults(resume=True)
    parser.add_argument("--env-file", default=str(PROJECT_ROOT / "config" / "qq_bot.env"))
    parser.add_argument("--no-env-file", action="store_true")
    return parser


def delivery_groups(args: argparse.Namespace) -> list[int]:
    """Keep research-loop notifications backend-only; 17:30 scheduler owns delivery."""
    return []


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.no_env_file:
        from qq_bot.env_loader import load_env_file

        load_env_file(args.env_file)
    from qq_bot.config import DAILY_RESEARCH_LOOP_STATUS_PATH, QQ_BOT_OUTBOX_PATH
    from qq_bot.daily_pipeline import DailyResearchPipeline, build_default_steps
    from qq_bot.outbox import OutboxStore

    pipeline = DailyResearchPipeline(
        status_path=DAILY_RESEARCH_LOOP_STATUS_PATH,
        outbox=OutboxStore(QQ_BOT_OUTBOX_PATH),
        target_groups=delivery_groups(args),
        steps=build_default_steps(project_root=PROJECT_ROOT),
    )
    result = pipeline.run(target_date=args.target_date, resume=args.resume, force=args.force)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("result") == "success" else 2 if result.get("result") == "blocked" else 1


if __name__ == "__main__":
    raise SystemExit(main())
