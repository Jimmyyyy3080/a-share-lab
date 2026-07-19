# Deployment Stability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make local deployment repeatable with launchd/systemd examples, daily health checks, dated audit logs, and a safe start script.

**Architecture:** Keep runtime secrets in local env files. Use scripts/templates for service managers and make audit logging choose a dated path by default.

**Tech Stack:** Python, unittest, shell scripts, launchd plist, systemd service/timer.

---

## Scope

This plan prepares deployment and can run local debug checks. It does not install services without the user's explicit OS-level setup and does not store secrets.

## Target Files

- Modify `qq_bot/config.py`
- Modify `qq_bot/entitlements.py`
- Create `scripts/start_qq_bot.py`
- Create `scripts/rotate_qq_bot_audit.py`
- Modify `docs/deployment/qq_bot_deployment.md`
- Modify `deploy/launchd/com.a-share-lab.qq-bot.plist.example`
- Modify `deploy/systemd/a-share-lab-qq-bot.service.example`
- Add `deploy/systemd/a-share-lab-qq-bot-health.service.example`
- Add `deploy/systemd/a-share-lab-qq-bot-health.timer.example`
- Add `deploy/launchd/com.a-share-lab.qq-bot-health.plist.example`
- Add `tests/test_qq_bot_deployment_stability.py`

## Tasks

### Task 1: Dated audit logs

- [ ] Add tests that default audit path resolves to `qq_bot/data/audit/qq_bot_audit_YYYY-MM-DD.jsonl`.
- [ ] Keep `QQ_BOT_AUDIT_LOG_PATH` override compatible.
- [ ] Update `record_audit()` to write through the resolved path.

### Task 2: Safe start script

- [ ] Add tests for parsing groups and debug flag without starting the long-running loop.
- [ ] Implement `scripts/start_qq_bot.py` with `--group`, `--debug`, and `--once` dry-run support.
- [ ] Ensure real mode prints NapCat endpoint and group list without printing secrets.

### Task 3: Health scheduling templates

- [ ] Add launchd/systemd health check examples.
- [ ] Update deployment docs with daily health check commands and log paths.
- [ ] Run focused and full tests.

## Acceptance Criteria

- Audit logs rotate by date by default.
- There is a safe command to start the bot for group `1017570665`.
- Deployment docs explain env, NapCat, tier config, logs, service managers, and health checks.
