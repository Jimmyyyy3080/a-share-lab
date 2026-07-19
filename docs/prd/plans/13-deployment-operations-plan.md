# Deployment and Operations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add production-ready local deployment documentation, environment examples, service manager templates, and a daily health check for the QQ bot.

**Architecture:** Keep deployment artifacts explicit and credential-free. Health checks are read-only and produce a concise JSON/text summary that can be run manually, from cron, or from launchd/systemd.

**Tech Stack:** Markdown docs, shell, Python, unittest, existing QQ bot modules.

---

## Scope

This plan adds docs and operational utilities. It does not deploy automatically to any server and does not write real credentials.

## Target Files

- Create `docs/deployment/qq_bot_deployment.md`
- Create `config/qq_bot.env.example`
- Create `deploy/launchd/com.a-share-lab.qq-bot.plist.example`
- Create `deploy/systemd/a-share-lab-qq-bot.service.example`
- Create `scripts/qq_bot_health_check.py`
- Add tests in `tests/test_qq_bot_health_check.py`
- Update `.gitignore` if needed for local env/log files

## Tasks

### Task 1: Add environment example

- [ ] Add test that `config/qq_bot.env.example` exists and contains no real secrets.
- [ ] Include variables for:
  - `QQ_PROTOCOL`
  - `NAPCAT_HTTP_URL`
  - `NAPCAT_WS_URL`
  - `QQ_BOT_ENTITLEMENTS_PATH`
  - `QQ_BOT_AUDIT_LOG_PATH`
  - `QQ_BOT_AI_QA_ENABLED`
  - `QQ_BOT_LLM_ENABLED`
  - `QQ_BOT_REALTIME_SOURCE`
  - `QQ_BOT_INTRADAY_V2_ENABLED`
- [ ] Use fake IDs and placeholder values only.

### Task 2: Write deployment guide

- [ ] Create `docs/deployment/qq_bot_deployment.md`.
- [ ] Cover local prerequisites, Python dependencies, NapCat, `.env`, entitlement config, audit log path, debug run, production run, stopping service, and troubleshooting.
- [ ] Explicitly state: no token, secret, app secret, cookie, payment credential, or broker credential should be committed.

### Task 3: Add service manager examples

- [ ] Add launchd plist example for macOS.
- [ ] Add systemd service example for Linux.
- [ ] Use placeholder paths and fake group IDs.
- [ ] Include restart policy and log paths.
- [ ] Do not include real credentials.

### Task 4: Implement health check script

- [ ] Add tests that health check returns structured status with mocked dependencies.
- [ ] Create `scripts/qq_bot_health_check.py`.
- [ ] Check:
  - bot modules import;
  - `PushScheduler` can register jobs;
  - `MarketWatcher` can register jobs;
  - data trust status;
  - latest daily report file;
  - entitlement config readability;
  - audit log writability;
  - realtime adapter status.
- [ ] Output JSON by default and human text with `--text`.
- [ ] Exit code `0` for healthy/degraded, `2` for failed critical checks.

### Task 5: Add daily health check workflow

- [ ] Document cron/launchd/systemd timer examples.
- [ ] Add examples for writing health output to `logs/qq_bot_health.json`.
- [ ] Ensure `.gitignore` excludes local logs and real env files.

### Task 6: Regression verification

- [ ] Run:
  - `python -m unittest tests.test_qq_bot_health_check -v`
  - `python scripts/qq_bot_health_check.py --text`
  - `python -m unittest discover tests -v`
- [ ] Manually inspect docs for fake IDs and no secrets.

## Acceptance Criteria

- A new machine can follow the docs to run debug mode.
- Production runtime requirements are explicit.
- Health check reports bot, data, scheduler, audit, entitlement, and realtime status.
- No real credentials are written to tracked files.
- Existing bot behavior remains unchanged.
