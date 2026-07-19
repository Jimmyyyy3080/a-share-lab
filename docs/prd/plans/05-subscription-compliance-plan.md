# Subscription and Compliance Packaging Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prepare the QQ stock bot for post-internal-test subscription packaging without turning it into investment advice, trade guidance, or an automated trading product.

**Architecture:** Add lightweight entitlement and audit concepts around existing QQ groups/users. Keep payment handling out of scope for v1; represent subscription level through local config or an allowlist until a real billing system is chosen.

**Tech Stack:** Python, pytest, YAML/env config, existing `qq_bot/config.py`, existing `qq_bot/compliance.py`, existing QQ send path.

---

## Scope

This plan implements Phase 4 commercial packaging after self-use stability. It does not add payment processing, public registration, brokerage integration, or trade execution.

## Target Files

- Modify `qq_bot/config.py` to read local entitlement configuration if needed.
- Add `qq_bot/entitlements.py` if user/group tier logic becomes more than a few lines.
- Modify `qq_bot/message_handler.py` and `qq_bot/push_scheduler.py` to respect tier gates.
- Modify `qq_bot/compliance.py` to add stronger paid-service wording if needed.
- Add tests in `tests/test_qq_bot_entitlements.py`.

## Tiers

- Internal: all current self-use features enabled for configured owners/groups.
- Free trial: limited daily market summary and help menu.
- Basic subscription: daily premarket, midday, close, and report summaries.
- Advanced subscription: Q&A, deep analysis, and future intraday alerts after those modules are stable.

## Tasks

### Task 1: Add local entitlement model

- [ ] Define tier names and allowed feature names.
- [ ] Load entitlements from a local untracked config path or environment variables.
- [ ] Add example config with fake IDs only.
- [ ] Add tests for default deny, internal allow, basic allow, and advanced allow.

### Task 2: Gate features by tier

- [ ] Gate daily pushes by group entitlement.
- [ ] Gate Q&A deep analysis behind advanced entitlement.
- [ ] Keep help and compliance disclaimers available to all users.
- [ ] Add tests for private and group message paths.

### Task 3: Add audit-friendly message metadata

- [ ] Log target type, target ID, feature name, tier, data status, and send result.
- [ ] Do not log message secrets or credentials.
- [ ] Do not store real QQ tokens in tracked files.
- [ ] Add tests for audit record shape.

### Task 4: Strengthen commercial disclaimers

- [ ] Add paid-service disclaimer text that says the subscription is for research content and data organization only.
- [ ] Ensure no paid tier wording implies guaranteed profit or personalized investment advice.
- [ ] Add tests that paid-tier messages include the disclaimer.

## Verification

- Run `pytest tests/test_qq_bot_entitlements.py -v`.
- Run all QQ bot tests: `pytest tests/test_qq_bot_*.py -v`.
- Review example config to confirm it contains no real tokens or user credentials.
- Simulate free, basic, advanced, and internal users in debug mode.

## Acceptance Criteria

- Feature access can be limited by tier without payment integration.
- Paid-service wording remains research-only.
- Audit metadata is available for sent messages.
- No real secrets are committed.
- No automated trading, broker connection, or order placement is introduced.
