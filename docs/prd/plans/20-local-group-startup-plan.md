# Local Group Startup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Configure group `1017570665` as `internal`, provide a safe startup path, and verify whether the bot can start in the current environment.

**Architecture:** Store non-secret entitlement config locally. Use dry-run startup and health checks before attempting production NapCat runtime.

**Tech Stack:** Python, unittest, local JSON config, existing `qq_bot.bot`.

---

## Scope

This plan can configure local entitlement and run debug startup. It must not fabricate successful production sending if NapCat is offline.

## Target Files

- Create or modify `config/qq_bot_entitlements.json`
- Modify `config/qq_bot.env.example`
- Modify `docs/deployment/qq_bot_deployment.md`
- Use `scripts/start_qq_bot.py`
- Add `tests/test_qq_bot_local_group_startup.py`

## Tasks

### Task 1: Entitlement config

- [ ] Add test that `config/qq_bot_entitlements.json` maps group `1017570665` to `internal`.
- [ ] Create the local config with no token, secret, API key, cookie, or broker credential.

### Task 2: Startup verification

- [ ] Run debug startup with `--group 1017570665 --debug --once`.
- [ ] Probe NapCat HTTP/WS endpoint availability without logging credentials.
- [ ] Run health check.

### Task 3: Final runbook

- [ ] Update docs with exact startup commands.
- [ ] State whether current environment can production-start or only debug-start.
- [ ] Run full tests and update consolidation.

## Acceptance Criteria

- Group `1017570665` is `internal`.
- Debug startup works.
- Final answer gives exact production startup command and honest readiness status.
