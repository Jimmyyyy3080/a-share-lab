# Security Master And Adjusted Price Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add auditable security identity/status handling and a forward-adjusted calculation view without replacing the canonical unadjusted market cache.

**Architecture:** A security-master service merges Baostock snapshots, prior local identities, and explicit code-change overrides into versioned CSV/JSON artifacts. A separate QFQ store is validated and selected through a price-basis router; market sync classifies known suspension/listing states independently from unexplained vendor gaps.

**Tech Stack:** Python 3.11+, pandas chunking, Baostock, CSV/JSON, existing market sync and trust services, unittest.

---

## Target Files

- Create: `qq_bot/security_master.py`
- Create: `qq_bot/adjusted_prices.py`
- Create: `scripts/sync_security_master.py`
- Create: `scripts/sync_adjusted_prices.py`
- Create: `config/security_code_changes.example.json`
- Modify: `qq_bot/config.py`
- Modify: `qq_bot/market_sync.py`
- Modify: `qq_bot/data_trust.py`
- Modify: `qq_bot/data_service.py`
- Modify: `scripts/professional_signal_engine.py`
- Modify: `scripts/cache_based_candidate_scanner.py`
- Modify: `config/qq_bot.env.example`
- Test: `tests/test_security_master.py`
- Test: `tests/test_adjusted_prices.py`
- Test: `tests/test_market_sync_security_status.py`

## Tasks

### Task 1: Security identity and status contract

- [x] Write failing tests for listed, suspended, delisted, pre-listing, ST-name normalization, former-name aliases, former-code lookup, and invalid override rejection.
- [x] Implement immutable `security_id`, current identity, alias records, listing dates/status, trading status, source timestamps, and quality flags.
- [x] Implement atomic CSV/JSON persistence and a credential-free code-change override schema.
- [x] Verify aliases never resolve two active securities silently.

### Task 2: Refresh CLI and snapshot history

- [x] Write failing tests for Baostock field normalization (`ipoDate`, `outDate`, `type`, `status`) and prior-snapshot name history.
- [x] Implement `sync_security_master.py` with offline mode, bounded retry, dry run, atomic replacement, and structured status output.
- [x] Preserve the previous usable master when the upstream request fails or coverage collapses.
- [x] Add source coverage and changed-identity counts to health metadata.

### Task 3: Suspension-aware market sync

- [x] Write failing tests that classify target-date missing symbols as suspended, delisted/not-yet-listed, code transition, or unexplained missing.
- [x] Integrate the security master into universe construction and market-sync coverage.
- [x] Do not fabricate OHLC rows for suspended stocks; expose previous-close date separately.
- [x] Make trust report explained and unexplained gap counts independently.

### Task 4: Forward-adjusted store and router

- [x] Write failing tests for raw/QFQ separation, code/date uniqueness, OHLC validity, adjustment basis metadata, extreme-return flags, and latest-date alignment.
- [x] Implement resumable QFQ refresh from Baostock using a separate cache and status manifest.
- [x] Implement a price-basis router returning QFQ for factor/research use only when coverage and date checks pass.
- [x] Keep unadjusted data as fallback with an explicit degraded quality flag.

### Task 5: Factor and Q&A integration

- [x] Write failing tests proving professional signals and candidate scanning request the calculation basis rather than reading raw data blindly.
- [x] Add `price_basis`, `adjust_status`, and adjustment-source evidence to stock/deep-analysis payloads.
- [x] Verify existing report, QQ push, and EOD reconciliation behavior remain compatible.

## Verification

- [x] Run `python -m unittest tests.test_security_master tests.test_adjusted_prices tests.test_market_sync_security_status -v`.
- [x] Run a small live refresh for known listed/delisted fixtures and a 20-stock QFQ sample.
- [x] Run the full suite and compare raw/QFQ dates, rows, and factor outputs.

## Acceptance Criteria

- Security status and identity changes are auditable and ambiguity-safe.
- Known suspension/listing states do not appear as unexplained source failures.
- Raw prices remain canonical; adjusted prices are a separate, labeled calculation view.
- No trading, order, broker, or credential capability is added.
