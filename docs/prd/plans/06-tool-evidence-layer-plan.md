# Tool and Evidence Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a shared local-first tool registry and evidence-pack layer for B2 AI Q&A and C2 intraday alerts.

**Architecture:** Keep QQ-facing logic read-only by default. Wrap existing `qq_bot/data_service.py` functions and optional realtime adapters behind small tool interfaces that return structured data. Evidence packs become the only input allowed for LLM summarization and alert explanations.

**Tech Stack:** Python, pandas, unittest/pytest-compatible tests, existing `qq_bot/` modules, existing `outputs/` artifacts, optional future `a-stock-data` adapter.

---

## Scope

This plan creates the common foundation for B2 and C2. It does not add LLM calls, does not change QQ send behavior, and does not implement new realtime alert algorithms.

## Target Files

- Create `qq_bot/tools.py`
- Create `qq_bot/evidence.py`
- Modify `qq_bot/data_service.py` only if a missing local artifact accessor is needed.
- Add tests in `tests/test_qq_bot_tool_evidence.py`

## Tool Contract

Each tool should return a dictionary with this shape:

```python
{
    "tool_name": "stock_profile",
    "target": "300390",
    "status": "ok" | "empty" | "failed",
    "data": {},
    "sources": ["agent_stock_pool"],
    "latest_trade_date": "2026-06-25",
    "reason": "",
}
```

## Evidence Contract

Evidence packs should use this shape:

```python
{
    "question": "分析300390",
    "intent": "stock_deep_analysis",
    "target": "300390",
    "data_status": "fresh",
    "latest_trade_date": "2026-06-25",
    "sources": ["agent_stock_pool", "professional_signals"],
    "observations": [],
    "metrics": {},
    "risks": [],
    "missing_evidence": [],
    "confidence": "high" | "medium" | "low",
    "generated_at": "YYYY-MM-DD HH:MM:SS",
}
```

## Tasks

### Task 1: Define tool registry

- [ ] Add tests for registering and retrieving tools by name.
- [ ] Create `qq_bot/tools.py` with `ToolResult`, `LocalTool`, and `ToolRegistry`.
- [ ] Register initial local tools: `data_trust`, `stock_profile`, `stock_deep_factors`, `market_status`, `sector_topic`, `watch_pool`, `daily_report`.
- [ ] Ensure unknown tools return a safe failed result instead of raising to QQ callers.

### Task 2: Wrap existing data-service calls

- [ ] Add tests that each local tool reads from existing `qq_bot/data_service.py` functions.
- [ ] Implement wrappers around `query_data_trust_status()`, `query_stock()`, `query_deep_analysis()`, `query_market_index()`, `query_sector_topic()`, and `query_rocket_candidates()`.
- [ ] Ensure wrappers never trigger update scripts or network calls.
- [ ] Include `sources` and `latest_trade_date` in every result when available.

### Task 3: Build evidence packs

- [ ] Add tests for evidence pack creation with full, partial, and missing tool results.
- [ ] Create `qq_bot/evidence.py` with `build_evidence_pack()`.
- [ ] Derive confidence:
  - `high` when data status is fresh and required tools have data.
  - `medium` when data is degraded or optional tools are missing.
  - `low` when data is stale/failed or required evidence is missing.
- [ ] Populate `missing_evidence` instead of inventing data.

### Task 4: Add source and risk normalization

- [ ] Add tests that evidence packs include deduplicated sources.
- [ ] Normalize risks from tool result reasons, stale/failed data trust, and missing artifacts.
- [ ] Keep output research-only and free of trading instructions.

## Verification

- Run `python -m unittest tests.test_qq_bot_tool_evidence -v`.
- Run `python -m unittest discover tests -v`.
- Manually build evidence for `分析300390`, `今天锂电怎么看`, and `观察池`.

## Acceptance Criteria

- B2 and C2 can call tools through one registry.
- Evidence packs are deterministic and testable.
- Missing data is explicit.
- Tool layer does not call network or mutate artifacts.
- Existing Phase 01-05 tests still pass.
