# QQ Product Experience Commands Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Improve QQ user experience with permission/status/report commands, watch-pool explanations, and report summary/full-version preferences.

**Architecture:** Extend the existing message handler with small, deterministic intents backed by local artifacts. Store only local non-sensitive preferences, and route every response through existing entitlement, compliance, and audit paths.

**Tech Stack:** Python, unittest, existing `qq_bot/message_handler.py`, `qq_bot/data_service.py`, `qq_bot/push_scheduler.py`, `qq_bot/entitlements.py`.

---

## Scope

This plan adds user-facing QQ commands. It does not add payment, public registration, broker integration, or real trading behavior.

## Target Files

- Modify `qq_bot/message_handler.py`
- Modify `qq_bot/data_service.py`
- Modify `qq_bot/response_templates.py`
- Modify `qq_bot/push_scheduler.py`
- Create `qq_bot/preferences.py`
- Add tests in `tests/test_qq_bot_product_experience.py`
- Optional config example update for preference path

## New Commands

- `我的权限`
- `数据状态`
- `今日报告状态`
- `报告摘要版`
- `报告完整版`
- `解释300390`
- `为什么进观察池300390`
- `观察池解释`

## Tasks

### Task 1: Add permission status command

- [ ] Add tests for `我的权限` in free, basic, advanced, and internal tiers.
- [ ] Extend `parse_intent()` or structured command parsing with `permission_status`.
- [ ] Reply with current tier, allowed major features, and limited features.
- [ ] Keep command open to all tiers.
- [ ] Audit as feature `permission_status`.

### Task 2: Add data status command

- [ ] Add tests for `数据状态`.
- [ ] Use `query_data_trust_status()`.
- [ ] Reply with status, latest trade date, reason, sources, and official push allowed flag.
- [ ] Keep command open to all tiers.
- [ ] Do not include raw file paths unless useful and non-sensitive.

### Task 3: Add daily report status command

- [ ] Add tests for report exists, missing, and unreadable cases.
- [ ] Add data-service helper `query_daily_report_status(today=None)`.
- [ ] Reply with report availability, report path name, modified time, trust status, and available push types.
- [ ] `free_trial` gets limited status only; `basic+` gets full status.

### Task 4: Add report version preference

- [ ] Add tests for `报告摘要版` and `报告完整版`.
- [ ] Create `qq_bot/preferences.py` with local JSON store keyed by `target_type:target_id`.
- [ ] Store only non-sensitive preference:
  - `report_mode`: `summary` or `full`.
- [ ] Modify `PushScheduler._push_daily_report()` to respect group preference.
- [ ] Default remains current full-report behavior for entitled groups.

### Task 5: Add watch-pool explanation command

- [ ] Add tests for `解释300390`, `为什么进观察池300390`, and `观察池解释`.
- [ ] Add helper `query_watch_pool_explanation(target)` using local artifacts.
- [ ] Include:
  - stock name/code;
  - current score/level if available;
  - factor contributions from professional/akquant/technical/chan fields when available;
  - entry reason if available;
  - sources;
  - missing evidence;
  - risk notes.
- [ ] Advanced/internal only.
- [ ] Do not output buy/sell/recommendation language.

### Task 6: Wire entitlement and audit

- [ ] Add feature names:
  - `permission_status`;
  - `data_status`;
  - `daily_report_status`;
  - `report_preference`;
  - `watch_pool_explain`.
- [ ] Update entitlement maps:
  - status commands open or limited as defined;
  - report preference `basic+`;
  - watch-pool explain `advanced+`.
- [ ] Ensure denied commands return safe access-denied messages.

### Task 7: Regression verification

- [ ] Run:
  - `python -m unittest tests.test_qq_bot_product_experience -v`
  - `python -m unittest tests.test_qq_bot_entitlements -v`
  - `python -m unittest tests.test_qq_bot_daily_push -v`
  - `python -m unittest discover tests -v`
- [ ] Manually simulate commands through `handle_message(send=False)`.

## Acceptance Criteria

- Users can check permission, data status, and report status from QQ.
- Entitled groups can choose report summary/full mode.
- Advanced users can ask why a stock is in the watch pool.
- New commands are audited and compliance-filtered.
- No sensitive credentials or raw message bodies are stored.
