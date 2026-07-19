# Intraday Alert Evaluation And Feedback Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Make Intraday V2 measurable across a complete session and improve thresholds through audited human feedback without weakening stock alerts when sector data fails.

**Architecture:** A dated evaluation store records poll decisions, source transitions, alert IDs, latency, feedback, and threshold versions. A replay evaluator estimates misses, while recommendations remain bounded and require internal manual approval.

**Tech Stack:** Python, JSONL/JSON, existing Intraday V2 adapters/detectors, QQ command handler, systemd, unittest.

---

## Target Files

- Create: `qq_bot/alert_evaluation.py`
- Create: `scripts/replay_intraday_session.py`
- Modify: `qq_bot/alert_detectors.py`
- Modify: `qq_bot/market_watcher.py`
- Modify: `qq_bot/runtime_state.py`
- Modify: `qq_bot/message_handler.py`
- Modify: `qq_bot/response_templates.py`
- Modify: `qq_bot/entitlements.py`
- Modify: `qq_bot/config.py`
- Modify: `scripts/qq_bot_health_check.py`
- Test: `tests/test_intraday_alert_evaluation.py`
- Test: `tests/test_intraday_alert_feedback.py`
- Test: `tests/test_intraday_session_replay.py`

## Tasks

### Task 1: Event identity and poll metrics

- [x] Write failing tests for stable unique event IDs, poll counters, quote age, processing/delivery latency, stock/sector source separation, and source-switch counting.
- [x] Implement dated JSONL evaluation records and atomic daily summaries without message bodies or credentials.
- [x] Instrument Intraday V2 so stock detection continues when sector detection fails.

### Task 2: Feedback commands

- [x] Write failing entitlement/parser/handler tests for `预警有用 <event_id>` and `预警无效 <event_id>`.
- [x] Store one label per internal user/event with idempotent update behavior and audit metadata.
- [x] Add a `预警评测状态` command showing labeled false-positive rate, latency, source switches, and sample sufficiency.

### Task 3: Recommendation, manual apply, and rollback

- [x] Write failing tests for minimum 10 labels, bounded recommendations, detector-specific thresholds, internal-only apply, version history, and rollback.
- [x] Implement recommendation generation without automatic application.
- [x] Add commands `预警阈值建议`, `应用预警阈值建议 <id>`, and `回滚预警阈值`.
- [x] Make detectors read the active versioned threshold state.

### Task 4: Full-session replay and live collection

- [x] Write a failing replay test covering every minute from 09:30-11:30 and 13:00-15:00, lunch-break suppression, known emitted/suppressed cases, and missed-alert estimation.
- [x] Implement the deterministic replay CLI and daily metrics summary.
- [x] Deploy continuous live collection for the next XSHG session and verify health reports metrics freshness.
- [x] Document that historical replay proves logic while a real session is required before accepting a threshold recommendation.

Deployment note: continuous V2 collection is active on Tencent Cloud. The 2026-06-27 deployment date is a Saturday, so health correctly reports that live polling is not expected; the first post-deployment real-session freshness sample will be produced on the next XSHG session before any recommendation is accepted.

## Verification

- [x] Run `python -m unittest tests.test_intraday_alert_evaluation tests.test_intraday_alert_feedback tests.test_intraday_session_replay -v`.
- [x] Run a complete-session replay and inspect its summary.
- [x] Verify the cloud Bot remains active and stock alerts are not blocked by sector-source failure.
- [x] Run the full suite.

## Acceptance Criteria

- False-positive labels, replay missed-alert estimate, average/P95 latency, and source switches are reported by day.
- Internal users can label alerts and manually apply or roll back bounded threshold recommendations.
- Sector instability is isolated from stock monitoring.
- No threshold change can trigger an order or bypass data trust/compliance gates.
