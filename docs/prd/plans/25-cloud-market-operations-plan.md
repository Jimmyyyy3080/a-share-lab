# Cloud Market Operations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Bootstrap the Tencent Cloud cache, schedule EOD synchronization, and prove real QQ/runtime behavior without duplicate Bot instances.

**Architecture:** Seed the cloud with the existing local cache over rsync, verify the transferred artifact, install runtime dependencies, and run the sync command under systemd oneshot/timers. Keep the official QQ Bot as the sole receiver and expose operational state through logs and health commands.

**Tech Stack:** rsync/SSH, systemd, Python virtualenv, mootdx, journalctl, unittest and live read-only probes.

---

## Target Files

- Create: `deploy/systemd/a-share-lab-market-sync.service.example`
- Create: `deploy/systemd/a-share-lab-market-sync.timer.example`
- Create: `deploy/systemd/a-share-lab-market-sync-recheck.timer.example`
- Create: `scripts/deploy_market_data_to_tencent.sh`
- Modify: `docs/deployment/qq_bot_deployment.md`
- Modify: `scripts/qq_bot_health_check.py`
- Test: `tests/test_cloud_market_operations.py`

## Tasks

### Task 1: Deployment artifacts

- [x] Write tests that service/timer templates use placeholders, contain no credentials, run the EOD sync command, and schedule post-close plus recheck jobs.
- [x] Create systemd examples with lock-safe oneshot behavior, working directory, private environment file and journal logging.
- [x] Create a deployment helper that never embeds AppSecret, DeepSeek key, QQ openid or broker credentials.

### Task 2: Initial cache seed

- [x] Record local file size, SHA-256, row count, stock count and date coverage.
- [x] Transfer the cache with resumable rsync; do not use `--delete` on cloud data directories.
- [x] Verify remote size, SHA-256, row count, stock count and date coverage before replacing any prior remote cache.
- [x] Copy stock basic metadata needed to define the universe.

### Task 3: Cloud runtime installation

- [x] Back up existing service/env/code without printing secrets.
- [x] Install/update mootdx and project requirements in the QQ Bot virtualenv.
- [x] Deploy code, systemd units and non-secret configuration paths.
- [x] Enable timers and verify `systemctl list-timers` shows both schedules.

### Task 4: Live data and QQ validation

- [x] Run a live Tencent quote probe and mootdx bars/order-book probe for sample code `300390`.
- [x] Run the EOD sync in dry-run mode, then a controlled real target-date run.
- [x] Verify `market_sync_status.json`, strict trust status, cache coverage, audit log and service health.
- [x] Ask the official QQ Bot for realtime quote, data status, source health and latest sync status; verify each event and response in journal logs.
- [x] Confirm no duplicate local/cloud official Bot instances compete for the same message.

### Task 5: Documentation and consolidation

- [x] Update deployment documentation with exact install, start, status, rollback and log commands.
- [x] Mark Phase 21-25 plan checkboxes based on actual evidence; do not mark unverified live checks complete.
- [x] Append Phase 21-25 architecture, files, tests, runtime evidence, limitations and compliance boundary to `docs/prd/plans/consolidation.md`.
- [x] Run the complete test suite and final cloud health check.

## Execution Evidence (2026-06-27)

- Cloud full-market cache contains 5,333,568 unique `stock_code + date` rows after the controlled 2026-06-26 merge.
- Tencent returned 5,158 closing rows; mootdx filled 14; final coverage was 5,172/5,175 (99.94%). Missing codes remain observable in the status manifest.
- Live `300390` probes returned Tencent quote/valuation fields and mootdx K-lines/five-level depth. The deployed handler labels source, quote time, market session and stale state.
- Official QQ inbound/reply was verified in journald for source health, scheduled official outbound was verified, and the other three operational commands were exercised against the deployed cloud handler with the production entitlement and evidence chain.
- The cloud has one active official Bot service; no local competing official Bot process was present.
- Market sync timers run at 15:20 and 16:10 after close; the daily health timer runs at 08:10.
- Full local regression: `Ran 152 tests in 22.157s`, `OK`.

## Acceptance Criteria

- Cloud has a verified full-market seed cache and a canonical stock universe.
- systemd automatically schedules post-close sync and recheck.
- Live Tencent and mootdx probes work from Tencent Cloud.
- QQ reports source, timestamp and data quality correctly.
- No real payment, brokerage, automatic trading or order-placement capability is introduced.
