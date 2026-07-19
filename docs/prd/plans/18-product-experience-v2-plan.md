# QQ Product Experience V2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add operational QQ commands for alert summary, last push status, watch-pool trend, and data-source health.

**Architecture:** Use local artifacts and audit/runtime-state files. Responses stay deterministic, concise, entitlement-gated, and compliance-filtered.

**Tech Stack:** Python, unittest, existing `qq_bot/message_handler.py`, `qq_bot/data_service.py`, `qq_bot/response_templates.py`.

---

## Scope

This plan adds read-only QQ commands. It does not add payment, trading, public registration, or broker features.

## Target Files

- Modify `qq_bot/message_handler.py`
- Modify `qq_bot/data_service.py`
- Modify `qq_bot/response_templates.py`
- Modify `qq_bot/entitlements.py`
- Modify `qq_bot/runtime_state.py`
- Add `tests/test_qq_bot_product_experience_v2.py`

## Tasks

### Task 1: Last push status

- [ ] Add tests for `最近一次推送状态` reading latest audit record.
- [ ] Implement data-service helper returning timestamp, feature, target, tier, data status, and send result.
- [ ] Make `basic+` available.

### Task 2: Data source health status

- [ ] Add tests for `数据源健康状态`.
- [ ] Use realtime validation helper.
- [ ] Make `advanced+` available.

### Task 3: Watch-pool trend

- [ ] Add tests for `观察池变化趋势`.
- [ ] Compare current and previous local watch-pool snapshots when available.
- [ ] If previous snapshot is missing, return a clear degraded explanation.
- [ ] Make `advanced+` available.

### Task 4: Help text and compliance

- [ ] Update help text to list the new commands.
- [ ] Ensure outputs contain research-only wording and no high-risk phrases.
- [ ] Run focused and full tests.

## Acceptance Criteria

- The four new QQ commands work through `handle_message()`.
- Entitlements match product tier rules.
- Outputs are audit-friendly and compliance-safe.
