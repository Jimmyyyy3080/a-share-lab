#!/usr/bin/env python3
"""Run cron jobs with a stale-safe lock and a hard timeout."""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
from datetime import datetime
from pathlib import Path


ALREADY_RUNNING_RC = 75
TIMEOUT_RC = 124


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def pid_is_running(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_lock_pid(lock_dir: Path) -> int:
    try:
        return int((lock_dir / "pid").read_text(encoding="utf-8").strip())
    except Exception:
        return 0


def remove_lock(lock_dir: Path) -> None:
    shutil.rmtree(lock_dir, ignore_errors=True)


def acquire_lock(lock_dir: Path) -> bool:
    try:
        lock_dir.mkdir(parents=True)
    except FileExistsError:
        pid = read_lock_pid(lock_dir)
        if pid_is_running(pid):
            print(f"[{now_text()}] another job is already running: pid={pid}, lock={lock_dir}")
            return False
        print(f"[{now_text()}] removing stale lock: pid={pid or 'unknown'}, lock={lock_dir}")
        remove_lock(lock_dir)
        lock_dir.mkdir(parents=True)
    (lock_dir / "pid").write_text(str(os.getpid()), encoding="utf-8")
    (lock_dir / "started_at").write_text(now_text(), encoding="utf-8")
    return True


def release_lock(lock_dir: Path) -> None:
    if read_lock_pid(lock_dir) == os.getpid():
        remove_lock(lock_dir)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a command with a cron-safe lock and timeout")
    parser.add_argument("--lock-dir", required=True, help="Lock directory path")
    parser.add_argument("--timeout", type=int, default=7200, help="Hard timeout in seconds")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Command after --")
    args = parser.parse_args()
    if args.command and args.command[0] == "--":
        args.command = args.command[1:]
    if not args.command:
        parser.error("missing command after --")
    return args


def terminate_process_group(process: subprocess.Popen[str]) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=10)


def run_command(command: list[str], timeout: int) -> int:
    print(f"[{now_text()}] start command: {' '.join(command)}")
    process = subprocess.Popen(command, start_new_session=True, text=True)
    try:
        return process.wait(timeout=max(timeout, 1))
    except subprocess.TimeoutExpired:
        print(f"[{now_text()}] command timed out after {timeout} seconds; terminating process group")
        terminate_process_group(process)
        return TIMEOUT_RC


def main() -> int:
    args = parse_args()
    lock_dir = Path(args.lock_dir)
    if not acquire_lock(lock_dir):
        return ALREADY_RUNNING_RC
    try:
        return run_command(list(args.command), int(args.timeout))
    finally:
        release_lock(lock_dir)


if __name__ == "__main__":
    raise SystemExit(main())
