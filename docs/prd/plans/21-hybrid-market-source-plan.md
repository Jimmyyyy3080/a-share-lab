# Hybrid Market Source Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Build tested Tencent and mootdx clients behind one hybrid market-data interface.

**Architecture:** Keep vendor protocols in focused clients and expose normalized quote, bars, and order-book records through a hybrid service. Tencent is primary for rich realtime fields; mootdx provides bars, depth, failover, and explicit server health.

**Tech Stack:** Python 3.11+, stdlib urllib/socket, pandas, mootdx, unittest.

---

## Target Files

- Create: `qq_bot/market_data_clients.py`
- Create: `qq_bot/hybrid_market_data.py`
- Modify: `qq_bot/config.py`
- Modify: `qq_bot/requirements.txt`
- Test: `tests/test_qq_bot_hybrid_market_data.py`

## Tasks

### Task 1: Tencent normalized quote client

- [x] Write tests for batching, 88-field parsing, quote timestamp, rich valuation fields, malformed rows, retry, and timeout.
- [x] Run `python -m unittest tests.test_qq_bot_hybrid_market_data.TencentQuoteClientTest -v` and verify RED.
- [x] Implement `TencentQuoteClient.quote(codes)` returning normalized records with `source=a-stock-data/tencent`.
- [x] Run the focused tests and verify GREEN.

### Task 2: mootdx explicit-server client

- [x] Write tests for ordered TCP probing, server failover, daily bars normalization, quote fallback, and order-book normalization.
- [x] Run the mootdx-focused tests and verify RED without making real network calls.
- [x] Implement dependency-injected `MootdxMarketClient`; import mootdx lazily and never rely on an empty BESTIP config.
- [x] Run the focused tests and verify GREEN.

### Task 3: Hybrid source policy

- [x] Write tests proving Tencent is primary, mootdx fills missing records, conflicting timestamps preserve source provenance, and total failure returns a structured error.
- [x] Implement `HybridMarketDataService` with `quotes()`, `daily_bars()`, `order_book()`, and `health()`.
- [x] Add environment settings for batch size, timeouts, retries, stale threshold, and TDX servers.
- [x] Add `mootdx` to runtime requirements without pinning an obsolete version.
- [x] Run `python -m unittest tests.test_qq_bot_hybrid_market_data -v`.

## Acceptance Criteria

- No vendor-specific parsing exists in message handlers.
- Every normalized record contains code, source, data timestamp, fetch timestamp, and quality flags.
- Missing mootdx dependency produces a structured degraded result rather than crashing the Bot.
- Tests do not depend on live vendor availability.
