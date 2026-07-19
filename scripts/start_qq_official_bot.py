#!/usr/bin/env python3
"""Start the QQ official bot runtime with scheduled pushes enabled."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start a-share-lab QQ official bot.")
    parser.add_argument("--env-file", default=str(PROJECT_ROOT / "config" / "qq_bot.env"), help="local env file")
    args = parser.parse_args(argv)

    from qq_bot.env_loader import load_env_file

    load_env_file(args.env_file)
    from qq_bot.config import QQ_BOT_APP_ID, QQ_BOT_IS_SANDBOX, QQ_BOT_TARGET_GROUPS
    from qq_bot.official_bot import run_bot

    print(f"[start_qq_official_bot] app_id_set={bool(QQ_BOT_APP_ID)} sandbox={QQ_BOT_IS_SANDBOX}")
    print(f"[start_qq_official_bot] target_groups={list(QQ_BOT_TARGET_GROUPS)}")
    run_bot()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
