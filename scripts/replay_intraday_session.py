#!/usr/bin/env python3
"""Replay a complete A-share session for alert miss-rate evaluation."""

from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta
import json
from pathlib import Path
import sys
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def generate_session_minutes(day: date) -> list[datetime]:
    values: list[datetime] = []
    for start, end in ((time(9, 30), time(11, 30)), (time(13, 0), time(15, 0))):
        current = datetime.combine(day, start)
        finish = datetime.combine(day, end)
        while current <= finish:
            values.append(current)
            current += timedelta(minutes=1)
    return values


def replay_session(samples: list[dict[str, Any]], *, change_threshold_pct: float) -> dict[str, Any]:
    qualified = [item for item in samples if float(item.get("change_pct") or 0) >= float(change_threshold_pct)]
    sent = [item for item in qualified if bool(item.get("alerted"))]
    return {
        "session_sample_count": len(samples),
        "qualified_count": len(qualified),
        "sent_count": len(sent),
        "missed_alert_estimate": len(qualified) - len(sent),
        "change_threshold_pct": float(change_threshold_pct),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Replay intraday alert decisions")
    parser.add_argument("--input", help="JSON array of minute samples")
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument("--threshold", type=float, default=5.0)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--output-dir", default="", help="persist replay result into the alert evaluation directory")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.synthetic:
        samples = [
            {"timestamp": value.isoformat(sep=" "), "change_pct": 0.0, "alerted": False}
            for value in generate_session_minutes(date.fromisoformat(args.date))
        ]
    elif args.input:
        samples = json.loads(Path(args.input).read_text(encoding="utf-8"))
    else:
        raise SystemExit("--input or --synthetic is required")
    summary = replay_session(samples, change_threshold_pct=args.threshold)
    if args.output_dir:
        from qq_bot.alert_evaluation import AlertEvaluationStore

        AlertEvaluationStore(args.output_dir).record_replay_summary(summary, day=date.fromisoformat(args.date))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
