# EOD Market Sync Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Maintain the full-market daily cache automatically after each A-share trading day.

**Architecture:** A standalone sync service reads the canonical stock universe, obtains Tencent closing snapshots in batches, fills missing rows from mootdx daily bars, validates records, and atomically merges one trade date into the existing cache. It writes an inspectable status manifest and never truncates a valid cache after failure.

**Tech Stack:** Python, pandas, filelock/stdlib locking, Tencent HTTP, mootdx, unittest.

---

## Target Files

- Create: `qq_bot/market_sync.py`
- Create: `scripts/sync_market_eod.py`
- Modify: `qq_bot/config.py`
- Modify: `config/qq_bot.env.example`
- Test: `tests/test_market_eod_sync.py`

## Tasks

### Task 1: Stock universe and target trading date

- [x] Write failing tests for universe loading from cache/basic metadata, normalized six-digit codes, suspended stocks, and empty universe failure.
- [x] Write failing tests for weekday/weekend target-date behavior without pretending to implement the full exchange holiday calendar.
- [x] Implement the smallest universe and target-date helpers needed by the sync command.

### Task 2: Snapshot validation and gap fill

- [x] Write failing tests for valid OHLCV rows, invalid OHLC relationships, zero-price suspended rows, duplicate codes, wrong dates, and missing quote timestamps.
- [x] Implement Tencent snapshot conversion to daily rows.
- [x] Implement mootdx gap fill only for missing or invalid codes.
- [x] Keep per-code source provenance and validation reasons in the status manifest.

### Task 3: Atomic idempotent cache merge

- [x] Write failing tests proving reruns do not duplicate `stock_code + date`, old history is preserved, and a failed temporary write leaves the original cache unchanged.
- [x] Implement file locking, temporary output, validation, atomic replacement, and deterministic sorting.
- [x] Do not create full 757MB backups on every run; store status plus a bounded recovery copy only when configured.

### Task 4: CLI and status manifest

- [x] Write failing CLI tests for `--dry-run`, `--target-date`, `--retry-missing`, and non-trading-day skip.
- [x] Implement `outputs/market_sync_status.json` with timestamps, target date, universe count, Tencent count, mootdx fill count, final coverage, missing codes, validation failures, source health, duration, and result.
- [x] Add a non-secret environment example for cache path, coverage threshold and sync times.
- [x] Run `python -m unittest tests.test_market_eod_sync -v`.

## Acceptance Criteria

- One successful run adds at most one row per stock for the target date.
- Failure cannot truncate or replace the prior valid cache.
- Missing rows are observable and selectively retried.
- The command can be run manually or by systemd without importing QQ transport code.
