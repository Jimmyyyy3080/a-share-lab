#!/usr/bin/env python3
"""Safe local starter for the QQ bot runtime."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start a-share-lab QQ bot.")
    parser.add_argument("--group", action="append", type=int, default=[], help="QQ group id, can be repeated")
    parser.add_argument("--debug", action="store_true", help="dry run: do not connect/send through NapCat")
    parser.add_argument("--once", action="store_true", help="start services once and stop immediately")
    parser.add_argument("--env-file", default=str(PROJECT_ROOT / "config" / "qq_bot.env"), help="local env file")
    args = parser.parse_args(argv)

    from qq_bot.env_loader import load_env_file

    load_env_file(args.env_file)
    groups = args.group or [1017570665]
    from qq_bot.bot import main as run_bot
    from qq_bot.config import NAPCAT_HTTP_URL, NAPCAT_WS_URL

    print(f"[start_qq_bot] groups={groups} debug={bool(args.debug)}")
    print(f"[start_qq_bot] NapCat HTTP={NAPCAT_HTTP_URL} WS={NAPCAT_WS_URL}")
    runtime = run_bot(target_groups=groups, debug=bool(args.debug), run_forever=not args.once)
    if args.once:
        runtime.stop_services()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
