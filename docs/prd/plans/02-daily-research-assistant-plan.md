# Daily Research Assistant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stabilize the QQ daily research assistant so it can send premarket, midday, close, and evening report summaries with clear data status and compliance wording.

**Architecture:** Reuse the existing report pipeline and QQ push scheduler. Keep report generation separate from QQ delivery, and make QQ push formatting consume already generated artifacts plus the data trust status from plan 01.

**Tech Stack:** Python, APScheduler, pytest, NapCat HTTP API integration, existing `scripts/auto_daily_a_share_pipeline.sh`, existing `outputs/` reports.

---

## Scope

This plan implements Phase 1 A 每日投研助理. It depends on `01-data-trust-plan.md`. It must not break the existing Telegram, Word, or local report pipeline.

## Target Files

- Modify `qq_bot/push_scheduler.py` for phase-specific push content and fault behavior.
- Modify `qq_bot/response_templates.py` for premarket, midday, close, and full-report summaries.
- Modify `qq_bot/config.py` only if new schedule or target configuration is needed.
- Add tests in `tests/test_qq_bot_daily_push.py`.
- Optionally add documentation in `docs/prd/plans/02-daily-research-assistant-plan.md` after implementation notes are discovered.

## Push Types

Implement these scheduled message types:

- Premarket: market state, watch direction, risk note, data status.
- Midday: market temperature, sector movement, observation-pool delta if available.
- Close: closing market summary, observation pool state, stale/degraded warnings.
- Evening full report: compact summary from the latest Markdown report under `outputs/`.

## Tasks

### Task 1: Standardize daily push payloads

- [ ] Define one internal payload shape for daily push rendering: report type, title, latest trade date, data status, market summary, sector summary, picks, and risk note.
- [ ] Implement payload assembly in `qq_bot/push_scheduler.py` using existing `query_market_index()`, `query_sector_ranking()`, `query_rocket_candidates()`, and `query_data_trust_status()`.
- [ ] Add tests that each push type builds a payload without network access.

### Task 2: Improve daily message templates

- [ ] Add specific template functions in `qq_bot/response_templates.py` for premarket, midday, close, and full-report summary.
- [ ] Keep each message concise enough for QQ reading.
- [ ] Include data status and disclaimer-compatible research language in every template.
- [ ] Add tests for empty picks, missing sector data, stale data, and degraded data.

### Task 3: Harden full-report selection

- [ ] Update report lookup to prefer the latest valid report for the target date.
- [ ] Accept both `outputs/a_share_daily_report_YYYY-MM-DD.md` and `outputs/a_share_daily_report_full_YYYY-MM-DD.md`.
- [ ] If no report exists, send a short “report not generated” message instead of silence.
- [ ] Add tests for report exists, report missing, and unreadable report file.

### Task 4: Protect existing workflows

- [ ] Confirm QQ push code never modifies `outputs/` artifacts.
- [ ] Confirm Telegram and Word generation scripts are untouched unless explicitly needed.
- [ ] Run existing QQ bot test suites.

## Verification

- Run `pytest tests/test_qq_bot_daily_push.py -v`.
- Run `pytest tests/test_qq_bot_t01_t03.py tests/test_qq_bot_t05_t06.py tests/test_qq_bot_t08_t10.py -v`.
- In debug mode, invoke each scheduler method and inspect the returned message.
- Confirm no real QQ message is sent when `debug=True`.

## Acceptance Criteria

- Four daily push types produce readable messages.
- Every message includes data status and latest trade date when available.
- Missing reports produce a clear fault message.
- Existing report generation, Telegram sending, and Word conversion still work independently.
- No automated trading or real-order behavior is added.
