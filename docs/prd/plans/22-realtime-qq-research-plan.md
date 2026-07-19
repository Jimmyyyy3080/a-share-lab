# Realtime QQ Research Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Make QQ stock questions use live evidence while preserving entitlement, evidence, LLM, audit, and compliance boundaries.

**Architecture:** Add realtime quote and order-book tools to the existing Tool Registry. Structured queries select those tools for explicit realtime requests, while historical research still uses local artifacts; all responses label market session, timestamp, source, and quality.

**Tech Stack:** Python, existing Tool/Evidence layer, DeepSeek provider, unittest.

---

## Target Files

- Modify: `qq_bot/tools.py`
- Modify: `qq_bot/evidence.py`
- Modify: `qq_bot/agent_query.py`
- Modify: `qq_bot/agent_planner.py`
- Modify: `qq_bot/message_handler.py`
- Modify: `qq_bot/response_templates.py`
- Test: `tests/test_qq_bot_realtime_qa.py`

## Tasks

### Task 1: Realtime intents and tools

- [x] Write failing tests for `实时300390`, `300390现在多少钱`, and `盘口300390`.
- [x] Add structured intent fields `realtime_required` and `order_book_required`.
- [x] Register read-only `realtime_quote` and `order_book` tools backed by `HybridMarketDataService`.
- [x] Verify unknown or malformed stock codes return evidence-missing responses.

### Task 2: Session-aware evidence

- [x] Write failing tests for trading-time fresh, trading-time stale, market-closed, source-failed, and fallback-source evidence.
- [x] Extend evidence packs with `market_session`, `quote_time`, `fetch_time`, `source`, `stale`, and `fallback_used`.
- [x] Ensure non-trading time renders `market_closed` instead of a misleading bare `stale=false`.
- [x] Run the focused tests.

### Task 3: QQ response and guardrails

- [x] Write failing tests that exact prices and dates survive formatting and fabricated fields are absent.
- [x] Add concise realtime and order-book templates.
- [x] Preserve tier gates: advanced/internal may use deep realtime analysis; basic receives configured summaries; help/compliance remains open.
- [x] Pass every LLM response through existing evidence-bound guardrails and compliance filters.
- [x] Verify audit records contain feature, tier, source/data status and send result, but no message body or credentials.

## Acceptance Criteria

- Explicit realtime questions query live sources rather than stale artifacts.
- Every market answer states source and quote time.
- Source failure is visible and never replaced by guessed values.
- Existing non-realtime Q&A and scheduled reports do not regress.
