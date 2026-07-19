# Recent Daily Coverage Repair Implementation Plan

> **For agentic workers:** Execute this plan task-by-task with tests first. Keep changes focused on market cache coverage, validation, reporting, and Q&A/report consumers. Do not connect broker APIs, payment, automatic trading, or live order placement.

**Goal:** Repair and harden recent full-market daily cache coverage so QQ Q&A, daily reports, and cross-section comparison do not keep eating stale effective dates.

**Architecture:** A cache coverage controller reads local security master and market cache, classifies missing symbols, rebuilds incomplete target dates safely, validates coverage, and exposes a concise trusted-date contract to Q&A and report generation.

**Tech Stack:** Python, pandas, baostock/mootdx/Tencent existing adapters, local CSV/JSON artifacts, pytest/unittest.

---

## Target Files

- Modify: `scripts/check_data_freshness.py`
- Modify: `scripts/rebuild_target_date_baostock.py`
- Modify: `scripts/update_market_daily_fast.py`
- Modify: `scripts/sync_market_eod.py`
- Modify: `qq_bot/data_trust.py`
- Modify: `qq_bot/market_sync.py`
- Modify: `qq_bot/source_health.py`
- Modify: `qq_bot/tools.py`
- Create or update: `scripts/repair_recent_daily_coverage.py`
- Create or update: `tests/test_recent_daily_coverage_repair.py`
- Update docs: `docs/prd/plans/consolidation.md`

## Tasks

### Task 1: Coverage contract

- [x] Write tests for latest cache date, latest trusted effective date, coverage threshold, explained missing, unexplained missing, partial latest date, and report-safe status.
- [x] Implement a single coverage summary contract consumed by health checks, daily reports, and Q&A.
- [x] Ensure the maximum file date is not treated as trusted when coverage is partial.

### Task 2: Missing-symbol classification

- [x] Write tests for active, suspended, delisted, not-yet-listed, code-transition, duplicate, and unknown missing symbols.
- [x] Use `data/security_master.csv` and existing calendar/status artifacts to explain gaps.
- [x] Never fabricate OHLC rows for suspended or delisted stocks.

### Task 3: Safe rebuild command

- [x] Write tests proving rebuild only touches target-date rows and creates backups.
- [x] Implement `scripts/repair_recent_daily_coverage.py` with dry-run, target-date, date-range, max-retry, and validate options.
- [x] Reuse existing baostock/mootdx/Tencent paths where possible.
- [x] Write a JSON status artifact with before/after coverage.

### Task 4: Freshness and source health

- [x] Write tests ensuring health output is user-readable and hides backend noise.
- [x] Add concise source health fields: trusted daily date, latest partial date, coverage ratio, unexplained missing count, recommended action.
- [x] Keep detailed diagnostics in logs only.

### Task 5: Consumer integration

- [x] Write tests showing Q&A and report generation read the trusted effective date.
- [x] Ensure daily report, morning briefing, and close review do not silently use stale dates.
- [x] Add clear degraded language when recent dates are partial.

## Verification

- [x] Run `python -m pytest tests/test_recent_daily_coverage_repair.py tests/test_qq_bot_data_trust.py tests/test_market_sync_security_status.py`.
- [x] Run dry-run repair for the latest partial date.
- [x] Run real repair on a safe target date with backup.
- [x] Run `python scripts/check_data_freshness.py`.
- [x] Confirm latest trusted effective date advances only after coverage passes.

## Acceptance Criteria

- Latest partial date and trusted effective date are clearly separated.
- Recent incomplete dates can be repaired safely.
- Explained missing symbols do not incorrectly fail the whole cache.
- Q&A, reports, and health checks use the same trusted-date contract.
- No trading, broker, payment, or order functionality is added.
