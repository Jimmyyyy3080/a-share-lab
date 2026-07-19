# Intraday V2 Live Runtime Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the V2 intraday watcher the formal live mode while preserving legacy fallback and surfacing today's alert summary.

**Architecture:** Keep runtime selection in `MarketWatcher.start()` and detection in existing V2 detector modules. Persist only sanitized alert metadata for status commands and auditability.

**Tech Stack:** Python, unittest, APScheduler fallback, existing `qq_bot/market_watcher.py`, `qq_bot/alert_aggregator.py`, `qq_bot/response_templates.py`.

---

## Scope

This plan does not add trading, broker integration, or order placement. It only makes live alert runtime observable and safer.

## Target Files

- Modify `qq_bot/market_watcher.py`
- Create `qq_bot/runtime_state.py`
- Modify `qq_bot/response_templates.py`
- Modify `qq_bot/message_handler.py`
- Modify `qq_bot/entitlements.py`
- Add `tests/test_qq_bot_intraday_live_v2.py`

## Tasks

### Task 1: Persist sanitized alert events

- [ ] Add tests that `_push_alert_event()` records timestamp, event type, target, severity, source, data status, reason, and evidence count without message text.
- [ ] Implement `qq_bot/runtime_state.py` helpers for appending and reading today's alert events.
- [ ] Wire `MarketWatcher._push_alert_event()` to append the event before sending.

### Task 2: Add today alert summary command

- [ ] Add tests for `今日预警摘要`.
- [ ] Add intent `today_alert_summary`.
- [ ] Add entitlement feature `today_alert_summary` for `advanced` and `internal`.
- [ ] Add formatter with count, latest event, highest severity, source, and compliance note.

### Task 3: Live V2 regression

- [ ] Verify `QQ_BOT_INTRADAY_V2_ENABLED=true` still registers `intraday_v2_watch`.
- [ ] Verify fallback can emit source health/fallback events without bypassing data trust.
- [ ] Run focused and full test suites.

## Acceptance Criteria

- Today's alert summary is available in QQ.
- V2 live mode remains behind config and old fallback remains available.
- Alert metadata is audit-friendly and contains no tokens, secrets, or raw QQ message body.
