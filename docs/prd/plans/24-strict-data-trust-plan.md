# Strict Data Trust Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Prevent stale metadata or partial market data from being labeled fresh or used for formal reports.

**Architecture:** Recompute trust from physical artifacts and the EOD sync manifest, then compare actual cache statistics with expected latest trading date and downstream artifact dates. Expose realtime, daily-cache, and report readiness as separate dimensions with one final push decision.

**Tech Stack:** Python, pandas, JSON manifests, existing data service and response templates, unittest.

---

## Target Files

- Create: `qq_bot/data_trust.py`
- Modify: `qq_bot/data_service.py`
- Modify: `qq_bot/response_templates.py`
- Modify: `scripts/check_data_freshness.py`
- Modify: `scripts/qq_bot_health_check.py`
- Modify: `qq_bot/push_scheduler.py`
- Modify: `qq_bot/market_watcher.py`
- Test: `tests/test_qq_bot_strict_data_trust.py`

## Tasks

### Task 1: Physical artifact reconciliation

- [x] Write the regression test: old JSON says cache exists/fresh but cache file is missing; expected status is `failed` and push is blocked.
- [x] Write tests for row-count/date mismatch, unreadable CSV, duplicate keys, and status manifest referring to another environment path.
- [x] Implement physical-stat reconciliation without trusting cached metadata alone.

### Task 2: Coverage and expected-date policy

- [x] Write tests for partial latest date, effective latest date, weekend market close, stale prior trading day, and configurable coverage thresholds.
- [x] Implement separate `latest_calendar_date`, `effective_trade_date`, `expected_trade_date`, `coverage_count`, `coverage_ratio`, and `missing_count`.
- [x] Use `fresh`, `degraded`, `stale`, and `failed` according to the PRD hard conditions.

### Task 3: Downstream readiness

- [x] Write tests where daily cache is fresh but professional signals/report artifacts are older; expected report status is `degraded` or blocked according to feature policy.
- [x] Add a three-part trust object: `realtime`, `daily_cache`, `report`.
- [x] Make report pushes and market-sensitive alerts consume report readiness; realtime quote questions consume realtime readiness.

### Task 4: User-visible status and health checks

- [x] Write tests for `数据状态` rendering all three layers and `最近同步状态` rendering manifest evidence.
- [x] Update QQ templates and health check output with dates, coverage and reasons.
- [x] Run focused tests, then the complete unittest suite.

## Acceptance Criteria

- A missing cache can never be fresh.
- A partial latest date cannot masquerade as the effective full-market date.
- Weekend realtime state is `market_closed`, not proof of current report freshness.
- Formal pushes are blocked when their actual supporting artifacts are stale.
