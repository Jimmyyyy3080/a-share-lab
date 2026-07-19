# Data Trust Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a lightweight data trust layer that every official QQ report or reply can read before sending market content.

**Architecture:** Keep data updates in existing scripts and make QQ-side logic read-only. Normalize freshness, cache, artifact, and compliance-readiness checks into a small status object consumed by push scheduling and message replies.

**Tech Stack:** Python, pandas, pytest, existing `outputs/` artifacts, existing `qq_bot/` modules, existing `scripts/check_data_freshness.py`.

---

## Scope

This plan implements the D lightweight data可信系统 from the PRD. It does not replace the market data pipeline and does not add trading, broker, or order functionality.

## Target Files

- Modify `qq_bot/data_service.py` to expose a compact data trust summary for QQ consumers.
- Modify `qq_bot/response_templates.py` to render data status in user-facing messages.
- Modify `qq_bot/message_handler.py` so market-sensitive replies include data date and status.
- Modify `qq_bot/push_scheduler.py` so scheduled pushes skip or downgrade official pushes when data is `failed` or `stale`.
- Add tests in `tests/test_qq_bot_data_trust.py`.

## Data Trust Contract

Implement a read-only function:

```python
def query_data_trust_status() -> dict[str, Any]:
    return {
        "status": "fresh" | "degraded" | "stale" | "failed",
        "report_date": "YYYY-MM-DD",
        "latest_trade_date": "YYYY-MM-DD" | "",
        "reason": "human readable Chinese reason",
        "sources": ["data_freshness", "full_market_recent_price_cache"],
        "official_push_allowed": True | False,
    }
```

Status rules:

- `fresh`: `outputs/data_freshness.json` says data is fresh, and latest effective trade date is available.
- `degraded`: key artifacts exist but freshness JSON marks cache-enhanced, partial, or degraded data.
- `stale`: latest effective trade date is missing or freshness JSON marks old data.
- `failed`: `outputs/data_freshness.json` is missing/unreadable and critical artifacts are missing.

## Tasks

### Task 1: Add data trust query

- [ ] Add tests in `tests/test_qq_bot_data_trust.py` covering fresh, degraded, stale, failed, and missing-file cases with temporary output directories or monkeypatched paths.
- [ ] Implement `query_data_trust_status()` in `qq_bot/data_service.py`.
- [ ] Ensure the function never triggers data updates or network calls.
- [ ] Run `pytest tests/test_qq_bot_data_trust.py -v`.

### Task 2: Render trust status in replies

- [ ] Add or update a formatter in `qq_bot/response_templates.py` for a one-line status such as `数据状态：fresh，行情有效日：2026-06-25。`
- [ ] Include the warning phrase `数据过期警告：本报告基于旧行情数据，不适合用于今日复盘` when status is `stale`.
- [ ] Add tests for the rendered warnings.
- [ ] Run relevant QQ bot response template tests.

### Task 3: Gate scheduled pushes

- [ ] Update `qq_bot/push_scheduler.py` to read `query_data_trust_status()` before official market pushes.
- [ ] If status is `failed`, send only a short fault message with no stock list.
- [ ] If status is `stale`, send only a stale-data warning and research-review framing.
- [ ] If status is `degraded`, allow push but include an explicit degraded data note.
- [ ] Add tests for scheduler message behavior in debug mode.

### Task 4: Wire trust status into query replies

- [ ] Update `qq_bot/message_handler.py` so stock, market, sector, daily-pick, and deep-analysis replies include data status.
- [ ] Preserve existing intent parsing behavior.
- [ ] Preserve compliance filtering and disclaimer behavior.
- [ ] Add tests that market-sensitive replies include latest effective trade date.

## Verification

- Run `pytest tests/test_qq_bot_data_service.py tests/test_qq_bot_data_trust.py -v`.
- Run `pytest tests/test_qq_bot_t01_t03.py tests/test_qq_bot_t05_t06.py tests/test_qq_bot_t08_t10.py -v`.
- Manually run a debug-mode QQ reply for `大盘`, `选股`, and `分析300390` and confirm no data updates are triggered.

## Acceptance Criteria

- QQ-facing market content always exposes data status and latest effective trade date.
- Official pushes are downgraded or blocked when data is stale or failed.
- No code path in QQ message handling triggers data refresh scripts.
- Output remains research-only and contains no buy/sell instructions.
