# A-Stock-Data Realtime Adapter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a real `a-stock-data` realtime adapter for quotes and sectors with timeout, retry, empty response handling, trading-time awareness, and stale detection.

**Architecture:** Keep vendor calls isolated behind the realtime adapter boundary. `MarketWatcher` and detectors consume only normalized adapter payloads. Tests mock the provider and never call the network.

**Tech Stack:** Python, unittest, existing `qq_bot/realtime_adapters.py`, existing `qq_bot/config.py`, optional installed `a-stock-data` dependency.

---

## Scope

This plan only implements realtime data access and normalization. It does not change alert scheduling, does not add LLM behavior, and does not alter QQ sending logic.

## Target Files

- Modify `qq_bot/config.py`
- Modify `qq_bot/realtime_adapters.py`
- Create `qq_bot/trading_time.py`
- Create `tests/test_qq_bot_a_stock_data_adapter.py`
- Optional docs update in `docs/prd/plans/consolidation.md` after implementation

## Adapter Contract

Quote responses must follow:

```python
{
    "status": "ok" | "empty" | "failed" | "stale" | "disabled",
    "quotes": {
        "300390": {
            "code": "300390",
            "name": "天华新能",
            "price": 12.34,
            "change_pct": 3.21,
            "amount": 123456789.0,
            "volume": 123456,
            "latest_quote_time": "2026-06-25 10:31:00",
            "source": "a-stock-data",
            "stale": False,
        }
    },
    "source": "a-stock-data",
    "reason": "",
}
```

Sector responses must follow:

```python
{
    "status": "ok" | "empty" | "failed" | "stale" | "disabled",
    "sectors": [
        {
            "name": "锂电池",
            "change_pct": 3.4,
            "breadth": 18,
            "lead_names": ["示例A", "示例B"],
            "latest_quote_time": "2026-06-25 10:31:00",
            "source": "a-stock-data",
            "stale": False,
        }
    ],
    "source": "a-stock-data",
    "reason": "",
}
```

## Tasks

### Task 1: Add trading-time helper

- [ ] Add tests for weekday trading time, lunch break, after close, and weekend.
- [ ] Create `qq_bot/trading_time.py` with `is_a_share_trading_time(now=None)` and `is_quote_stale(latest_quote_time, now=None, max_delay_seconds=180)`.
- [ ] Treat non-trading time as not stale when the latest quote belongs to the most recent trading session.
- [ ] Run `python -m unittest tests.test_qq_bot_a_stock_data_adapter -v`.

### Task 2: Add adapter config knobs

- [ ] Add tests that config defaults are conservative.
- [ ] Add config values:
  - `A_STOCK_DATA_TIMEOUT_SECONDS`, default `3.0`;
  - `A_STOCK_DATA_RETRY_ATTEMPTS`, default `2`;
  - `A_STOCK_DATA_STALE_SECONDS`, default `180`;
  - `QQ_BOT_REALTIME_SOURCE`, already present, must keep default `local`.
- [ ] Ensure config values parse safely from environment variables.

### Task 3: Implement provider boundary

- [ ] Add tests with fake provider methods for quote and sector calls.
- [ ] Refactor `AStockDataAdapter` to accept an optional provider object.
- [ ] Implement internal retry helper that catches exceptions and returns standard `failed` payload after final attempt.
- [ ] Ensure tests verify retry count without real network.

### Task 4: Normalize quotes

- [ ] Add tests for successful quote rows, empty rows, failed provider, stale quote time, and missing fields.
- [ ] Implement `AStockDataAdapter.quote(codes)`.
- [ ] Normalize code, name, price, change_pct, amount, volume, latest_quote_time, source, stale.
- [ ] If all quotes are stale during trading time, return top-level `status="stale"`.
- [ ] If provider returns no rows, return `status="empty"` with reason.

### Task 5: Normalize sectors

- [ ] Add tests for sector success, empty response, stale sector time, and provider exception.
- [ ] Implement `AStockDataAdapter.sectors()`.
- [ ] Normalize name, change_pct, breadth, lead_names, latest_quote_time, source, stale.
- [ ] If sector breadth is missing, default to `0`, not fabricated positive breadth.

### Task 6: Factory and regression

- [ ] Add tests that `create_realtime_adapter()` returns `AStockDataAdapter` only when `QQ_BOT_REALTIME_SOURCE=a-stock-data`.
- [ ] Run:
  - `python -m unittest tests.test_qq_bot_a_stock_data_adapter -v`
  - `python -m unittest tests.test_qq_bot_intraday_v2 -v`
  - `python -m unittest discover tests -v`
- [ ] Confirm existing disabled/local behavior remains unchanged.

## Acceptance Criteria

- `AStockDataAdapter.quote()` and `AStockDataAdapter.sectors()` return normalized payloads.
- Timeout, retry, empty response, stale quote time, and provider exceptions are covered by tests.
- No real network call occurs in automated tests.
- Business logic remains decoupled from `a-stock-data`.
- No trading, order, broker, or payment feature is introduced.
