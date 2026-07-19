# Intraday Alert Monitor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a controlled intraday alert monitor for observation-pool movements, sector lifts, and abnormal market events after daily reports and data trust checks are stable.

**Architecture:** Run intraday checks as a separate monitor service that reads a configured watch pool, fetches realtime data through stable sources, deduplicates events, applies cooldowns, and sends compliance-filtered alerts through the existing QQ send path.

**Tech Stack:** Python, pytest, existing `qq_bot/realtime_service.py`, existing `qq_bot/market_watcher.py`, existing NapCat send path, optional `a-stock-data` realtime sources.

---

## Scope

This plan implements Phase 3 C 盘中盯盘预警员. It is explicitly not part of the first delivery. It must not send high-frequency alerts until throttling, deduplication, and false-positive handling are implemented.

## Target Files

- Modify or replace `qq_bot/market_watcher.py` as the alert engine.
- Modify `qq_bot/realtime_service.py` only for source abstraction and safer fallbacks.
- Modify `qq_bot/push_scheduler.py` only to start/stop alert jobs if needed.
- Add tests in `tests/test_qq_bot_intraday_alerts.py`.

## Alert Types

- Watch-pool stock movement: price/volume change on existing observation pool.
- Sector lift: sector or concept ranking moves sharply.
- Risk event: data source failure, stale realtime feed, or repeated empty responses.
- Cooldown event: duplicate alert suppressed.

## Tasks

### Task 1: Define alert event contract

- [ ] Implement a simple event shape with event type, target, severity, latest trade time, reason, source, and cooldown key.
- [ ] Add tests for event construction and serialization.
- [ ] Keep event wording research-only.

### Task 2: Add alert deduplication and cooldown

- [ ] Implement in-memory cooldown for v1.
- [ ] Suppress duplicate alerts by target and event type.
- [ ] Add tests for first alert sent, duplicate suppressed, and cooldown expiry.

### Task 3: Wire realtime data safely

- [ ] Prefer stable realtime sources from existing `qq_bot/realtime_service.py`.
- [ ] Add optional `a-stock-data` source adapters only after source behavior is verified.
- [ ] Treat missing realtime data as a source warning, not a market signal.
- [ ] Add tests for source failure and empty response.

### Task 4: Send throttled alerts

- [ ] Format alert messages with source, time, reason, and disclaimer.
- [ ] Use the existing QQ send path.
- [ ] Respect debug mode.
- [ ] Add tests that no real send happens in debug mode.

## Verification

- Run `pytest tests/test_qq_bot_intraday_alerts.py -v`.
- Run all QQ bot tests: `pytest tests/test_qq_bot_*.py -v`.
- Run a simulated trading-session monitor with fake realtime responses.
- Confirm alert volume is bounded by cooldown rules.

## Acceptance Criteria

- Intraday alerts are deduplicated and rate-limited.
- Source failure never becomes a false stock alert.
- Alert messages do not include trading instructions.
- Intraday monitor can be disabled without affecting daily reports or Q&A.
- No brokerage, trading, or order API is added.
