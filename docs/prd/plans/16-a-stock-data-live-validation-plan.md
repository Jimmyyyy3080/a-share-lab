# A-Stock-Data Live Validation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enable `a-stock-data` as the preferred realtime source and add read-only live validation for realtime, truthful, and stable data.

**Architecture:** Reuse the adapter boundary from Phase 10. Add a validation helper and CLI that call the configured adapter, summarize status, and never fabricate freshness.

**Tech Stack:** Python, unittest, existing `qq_bot/realtime_adapters.py`, `scripts/qq_bot_realtime_check.py`, `scripts/qq_bot_health_check.py`.

---

## Scope

This plan validates source availability and freshness. It does not implement data scraping outside the adapter and does not write credentials.

## Target Files

- Modify `qq_bot/config.py`
- Modify `qq_bot/realtime_adapters.py`
- Create `qq_bot/realtime_validation.py`
- Create `scripts/qq_bot_realtime_check.py`
- Modify `scripts/qq_bot_health_check.py`
- Modify `config/qq_bot.env.example`
- Add `tests/test_qq_bot_realtime_validation.py`

## Tasks

### Task 1: Add validation helper

- [ ] Add tests for healthy, empty, stale, failed, and disabled adapter outputs.
- [ ] Implement `validate_realtime_source(codes=None, adapter=None, now=None)`.
- [ ] Include source, trading time, quote status, sector status, stale flags, latest quote time, and reason.

### Task 2: Add CLI live check

- [ ] Add tests that CLI emits JSON and text without needing network.
- [ ] Implement `scripts/qq_bot_realtime_check.py`.
- [ ] Support `--code 300390`, `--json`, and default text output.

### Task 3: Health check integration

- [ ] Extend `scripts/qq_bot_health_check.py` with realtime validation details.
- [ ] Update env example to prefer `QQ_BOT_REALTIME_SOURCE=a-stock-data` for live mode while documenting local fallback.
- [ ] Run focused and full tests.

## Acceptance Criteria

- Users can run one command to validate realtime source status.
- Health check says whether `a-stock-data` is enabled and whether sample data is stale.
- The bot never claims realtime validity when the adapter returns stale, empty, failed, or disabled.
