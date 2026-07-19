# Limit-Up Sentiment Layer Implementation Plan

> **For agentic workers:** Execute with tests first. This plan integrates a-stock-data V3.3 strong-stock sentiment endpoints. Keep all outputs research-only and do not produce trading instructions.

**Goal:** Complete the intraday "market feel" layer through limit-up, open-board, limit-down, yesterday-limit-up feedback, and limit-up reason evidence.

**Architecture:** Add independent adapters behind `research_data.gateway`, normalized into a sentiment evidence envelope. The data powers intraday scan, close review, rocket alerts, sector alerts, and Q&A.

**Tech Stack:** Python, a-stock-data HTTP recipes, Eastmoney push2ex, Tonghuashun where stable, local JSON cache, source circuit breaker, pytest/unittest.

---

## Target Files

- Create or update: `qq_bot/research_data/limit_up_sentiment.py`
- Modify: `qq_bot/research_data/gateway.py`
- Modify: `qq_bot/tools.py`
- Modify: `qq_bot/agent_planner.py`
- Modify: `qq_bot/research_orchestrator.py`
- Modify: `qq_bot/rocket_scanner.py`
- Modify: `qq_bot/push_scheduler.py`
- Modify: `qq_bot/qq_message_renderer.py`
- Modify: `scripts/qq_bot_research_data_check.py`
- Create or update: `tests/test_research_data_limit_up_sentiment.py`
- Create or update: `tests/test_qq_bot_limit_up_sentiment_messages.py`
- Update docs: `docs/prd/plans/consolidation.md`

## Tasks

### Task 1: Endpoint normalization

- [x] Write fixture tests for limit-up pool, open-board pool, limit-down pool, yesterday-limit-up pool, and limit-up reason.
- [x] Normalize fields: code, name, date, change percent, amount, seal amount, board count, open-board count, reason, industry, concept, source.
- [x] Detect empty payloads and schema drift.

### Task 2: Source protection and cache

- [x] Add per-domain TTLs and source health counters.
- [x] Use shared rate-limit/circuit breaker for Eastmoney-style endpoints.
- [x] Keep stale-cache fallback when live endpoint fails.

### Task 3: Sentiment metrics

- [x] Compute limit-up count, open-board count, open-board rate, limit-down count, yesterday-limit-up promotion rate, leading themes, leading stocks, and board quality.
- [x] Mark low-confidence metrics when one endpoint is missing.

### Task 4: Tool and planner integration

- [x] Register `limit_up_sentiment` as a read-only tool.
- [x] Add it to close review, intraday scan, sector move reason, and broad stock analysis when relevant.
- [x] Avoid full fan-out during one user question.

### Task 5: Message integration

- [x] Upgrade intraday scan copy to explain sentiment with concrete directions and leaders.
- [x] Upgrade close review copy to include limit-up pool, open-board, limit-down, yesterday-limit-up feedback, and reasons.
- [x] Keep risk note short and compliant.

## Verification

- [x] Run `python -m pytest tests/test_research_data_limit_up_sentiment.py tests/test_qq_bot_limit_up_sentiment_messages.py tests/test_qq_bot_intraday_alerts.py tests/test_qq_bot_daily_push.py`.
- [x] Run live probe through `scripts/qq_bot_research_data_check.py`.
- [x] Confirm endpoint failure degrades only this layer.

## Acceptance Criteria

- Intraday scan and close review can describe limit-up sentiment, not just price gainers.
- Open-board and limit-down evidence improves risk interpretation.
- Yesterday-limit-up feedback supports market temperature and赚钱效应 explanation.
- No unsupported causal claim is generated.
- No trading or order behavior is added.
