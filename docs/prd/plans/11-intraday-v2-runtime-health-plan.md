# Intraday V2 Runtime and Source Health Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Intraday Alert V2 a formal runtime mode controlled by `QQ_BOT_INTRADAY_V2_ENABLED`, while preserving old alert fallback and adding source health/recovery notifications.

**Architecture:** `MarketWatcher.start()` decides which job to register based on config. Source health is tracked in a focused helper and emits bounded health events that pass through the existing alert formatter/send path.

**Tech Stack:** Python, unittest, existing `qq_bot/market_watcher.py`, `qq_bot/alert_detectors.py`, `qq_bot/alert_aggregator.py`, `qq_bot/realtime_adapters.py`.

---

## Scope

This plan wires V2 into runtime and adds source health. It does not implement the `a-stock-data` adapter itself; that belongs to plan 10.

## Target Files

- Modify `qq_bot/market_watcher.py`
- Modify `qq_bot/alert_detectors.py` only if health event fields need formatting compatibility
- Create `qq_bot/source_health.py`
- Add tests in `tests/test_qq_bot_intraday_v2_runtime_health.py`

## Tasks

### Task 1: Add source health model

- [ ] Add tests for initial healthy state, failure increment, empty increment, stale increment, success recovery.
- [ ] Create `qq_bot/source_health.py` with `SourceHealthState` and `SourceHealthMonitor`.
- [ ] Track `source_name`, `status`, `failure_count`, `empty_count`, `stale_count`, `last_success_at`, `last_failure_at`, `last_error`, `recovered_at`.
- [ ] Keep all state in memory for this phase.

### Task 2: Convert adapter results into health events

- [ ] Add tests for failed, empty, stale, recovered, and healthy adapter payloads.
- [ ] Implement `SourceHealthMonitor.observe(payload, now=None)`.
- [ ] Emit event dictionaries only when thresholds are reached or recovery happens.
- [ ] Use event types:
  - `source_health_fault`
  - `source_health_stale`
  - `source_health_recovered`
- [ ] Include evidence fields: `source`, `reason`, `failure_count`, `stale_count`, `latest_quote_time`.

### Task 3: Register V2 job behind feature flag

- [ ] Add tests with `QQ_BOT_INTRADAY_V2_ENABLED=false`: `MarketWatcher.start()` registers old `check_intraday_alerts`.
- [ ] Add tests with `QQ_BOT_INTRADAY_V2_ENABLED=true`: `MarketWatcher.start()` registers `check_intraday_alerts_v2`.
- [ ] Keep job id stable:
  - old mode: `rocket_watch`;
  - V2 mode: `intraday_v2_watch`.
- [ ] Preserve `check_rockets()` compatibility.

### Task 4: Preserve fallback behavior

- [ ] Add tests where V2 adapter returns failed and fallback is enabled.
- [ ] Add config `QQ_BOT_INTRADAY_V2_FALLBACK_ENABLED`, default `true`.
- [ ] If V2 has no market events because source failed, emit health event and optionally call old lightweight `check_intraday_alerts(..., emit_data_status_on_block=False)`.
- [ ] Ensure fallback does not bypass stale/failed data trust gate.

### Task 5: Push health and recovery notifications

- [ ] Add tests that health events are formatted and sent through `_push_alert_event`.
- [ ] Reuse `format_intraday_alert()` if compatible; otherwise add a small branch in formatter for health events.
- [ ] Apply cooldown through `AlertAggregator` or a dedicated health cooldown.
- [ ] Ensure repeated source failures do not spam QQ.

### Task 6: Regression verification

- [ ] Run:
  - `python -m unittest tests.test_qq_bot_intraday_v2_runtime_health -v`
  - `python -m unittest tests.test_qq_bot_intraday_v2 -v`
  - `python -m unittest tests.test_qq_bot_intraday_alerts -v`
  - `python -m unittest discover tests -v`
- [ ] Manually instantiate `MarketWatcher(debug=True)` with V2 enabled and fake adapter.

## Acceptance Criteria

- `QQ_BOT_INTRADAY_V2_ENABLED=true` makes V2 the registered runtime watcher.
- Old lightweight alert path remains available.
- Source failures and recovery are visible but rate-limited.
- Data trust gate is still enforced.
- No false market alerts are emitted for source faults.
