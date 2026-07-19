# Daily Research Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Turn EOD data synchronization, professional signals, report generation, trust validation, and official QQ delivery into one durable cloud workflow.

**Architecture:** A Python orchestrator executes explicit idempotent steps and writes an atomic run manifest. A filesystem outbox decouples report computation from the long-running official Bot, which drains notifications with deduplication and delivery retries.

**Tech Stack:** Python 3.11+, pandas chunking, subprocess, JSON/JSONL, APScheduler, systemd, unittest.

---

## Target Files

- Create: `qq_bot/daily_pipeline.py`
- Create: `qq_bot/outbox.py`
- Create: `scripts/run_daily_research_loop.py`
- Create: `deploy/systemd/a-share-lab-daily-research-loop.service.example`
- Create: `deploy/systemd/a-share-lab-daily-research-loop.timer.example`
- Modify: `scripts/professional_signal_engine.py`
- Modify: `qq_bot/official_bot.py`
- Modify: `qq_bot/config.py`
- Modify: `scripts/qq_bot_health_check.py`
- Modify: `config/qq_bot.env.example`
- Test: `tests/test_daily_research_loop.py`
- Test: `tests/test_qq_bot_outbox.py`
- Test: `tests/test_professional_signal_memory_window.py`

## Tasks

### Task 1: Durable step manifest and retry policy

- [x] Write failing tests for ordered steps, transient retries, permanent validation failure, atomic status writes, interrupted-run recovery, and same-date idempotency.
- [x] Implement `DailyResearchPipeline`, `PipelineStep`, and a bounded retry runner with sanitized errors.
- [x] Verify focused tests pass.

### Task 2: Cloud-safe signal and report generation

- [x] Write a failing test proving the price-cache loader reads chunks and retains only the configured latest trading-date window.
- [x] Refactor the professional signal loader to use a two-pass date window with a conservative default sufficient for MA/RPS120 calculations.
- [x] Add pipeline subprocess steps for freshness, professional signals, and compact Markdown report generation with target-date output.
- [x] Validate signal and report data dates before marking their steps successful.

### Task 3: Trust-gated filesystem outbox

- [x] Write failing tests for unique notification keys, success/fault envelopes, retryable delivery, delivered-state persistence, and no credential fields.
- [x] Implement atomic outbox enqueue/claim/ack/fail operations.
- [x] Add an official Bot interval job that drains pending notifications through the existing official sender.
- [x] Ensure the pipeline enqueues success only when strict report trust passes; otherwise enqueue one fault summary.

### Task 4: CLI, health, and systemd

- [x] Add CLI tests for explicit target date, dry-run delivery, force/resume, and structured exit codes.
- [x] Create the 16:20 systemd oneshot/timer with correct user, HOME, private env, timeout, memory protection, and journald output.
- [x] Extend health output with latest pipeline result, failed step, report date, and outbox backlog.
- [x] Document manual run, timer status, logs, retry, and rollback commands.

## Verification

- [x] Run `python -m unittest tests.test_daily_research_loop tests.test_qq_bot_outbox tests.test_professional_signal_memory_window -v`.
- [x] Run the full suite.
- [x] Execute a controlled cloud run for the latest completed trading date and verify manifest, artifacts, trust, outbox, and official delivery.

## Acceptance Criteria

- 15:20 and 16:10 market jobs remain intact; the daily loop starts at 16:20.
- Selection, professional signals, report, trust, and delivery are automatic and idempotent.
- Any failed step is recorded, retried when appropriate, and produces one sanitized fault summary.
- No automatic trading or order capability is introduced.
