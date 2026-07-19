# Official Exchange Calendar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Replace weekday assumptions with one fail-closed XSHG exchange-calendar service used throughout synchronization, trust, realtime, and automation.

**Architecture:** A focused adapter wraps `exchange_calendars` and merges a local override schema. Callers receive explicit session/health results instead of implementing calendar rules independently.

**Tech Stack:** Python, exchange_calendars, zoneinfo, JSON, unittest.

---

## Target Files

- Create: `qq_bot/trading_calendar.py`
- Create: `config/trading_calendar_overrides.example.json`
- Modify: `qq_bot/market_sync.py`
- Modify: `qq_bot/trading_time.py`
- Modify: `qq_bot/data_trust.py`
- Modify: `qq_bot/market_watcher.py`
- Modify: `qq_bot/requirements.txt`
- Modify: `config/qq_bot.env.example`
- Test: `tests/test_trading_calendar.py`
- Test: `tests/test_calendar_integration.py`

## Tasks

### Task 1: XSHG service and overrides

- [x] Write failing tests for normal sessions, weekends, Spring Festival/National Day holidays, adjusted workdays, previous/latest completed session, and override closure/open.
- [x] Implement `TradingCalendarService` with dependency injection and atomic override loading.
- [x] Return explicit health/source metadata and fail closed if the dependency/calendar cannot load.

### Task 2: Session-state behavior

- [x] Write failing tests for pre-open, morning open, lunch break, afternoon open, closed, and non-trading-day states in Asia/Shanghai.
- [x] Implement `session_state()` and replace duplicate weekday/time logic in realtime freshness and `MarketWatcher`.
- [x] Preserve explicit target-date manual operation while recording whether the date is a session.

### Task 3: Sync and trust integration

- [x] Write regression tests proving a weekday holiday is skipped and expected trade date uses the prior XSHG session.
- [x] Integrate the calendar into `resolve_target_date()` and strict data trust expected-date calculation.
- [x] Add calendar health to sync manifests and health checks.

## Verification

- [x] Run `python -m unittest tests.test_trading_calendar tests.test_calendar_integration -v`.
- [x] Compare cloud calendar results with known 2026 holiday and weekend dates.
- [x] Run the full suite.

## Acceptance Criteria

- No automatic workflow treats a weekday holiday or adjusted workday as an exchange session.
- EOD sync, trust, realtime freshness, and intraday checks share the same calendar service.
- Calendar failure blocks automatic tasks and is visible; it never silently falls back to weekday logic.
