# Research Pro 2.1 Evaluation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add deterministic acceptance coverage for Research Pro 2.1 and update consolidation after the implementation passes.

**Architecture:** Extend existing Research Pro tests with screenshot-style cases for stock, sector, cross-theme comparison, migration, catalyst weakness, and Wenzhi-style output. Avoid real network and use fixture evidence only.

**Tech Stack:** pytest, existing Research Pro writer/orchestrator tests, Markdown docs.

## Global Constraints

- Tests must not call real network.
- Tests must not include real secrets, tokens, cookies, or QQ identifiers.
- No test should expect trading advice or final action instructions.
- Docs must state local implementation status separately from cloud deployment status.

---

## Target Files

- Modify: `tests/test_qq_bot_research_pro_acceptance.py`
- Modify: `tests/test_qq_bot_research_pro_writer_v2.py`
- Modify: `docs/prd/plans/consolidation.md`

## Tasks

### Task 1: Add Wenzhi-style acceptance cases

- [x] Add cases for `浪潮信息怎么看`, `半导体怎么看`, `科技和老登谁强`, and weak-catalyst theme query.
- [x] Assert output includes market structure, capital migration, catalyst strength, scorecard, paths, and watch points.
- [x] Assert forbidden backend/trading terms are absent.

### Task 2: Add regression checks for missing evidence

- [x] Add tests proving missing capital/catalyst evidence does not render zero values or fabricated catalysts.
- [x] Add tests proving watch-only policy/overseas mapping stays watch-only.
- [x] Ensure old Research Pro 2.0 tests still pass.

### Task 3: Update consolidation

- [x] Append Phase 38-42 summary to `docs/prd/plans/consolidation.md`.
- [x] Include modified files, verification commands, and deployment boundary.
- [x] Explicitly state no payment, broker connection, automatic trading, live order placement, or tracked credential storage was added.

### Task 4: Verification

- [x] Run all new and modified tests.
- [x] Run full Research Pro regression.
- [x] Run `python -m compileall -q qq_bot/research_pro qq_bot/research_orchestrator.py`.

## Acceptance Criteria

- 2.1 acceptance tests prove improved answer structure.
- Existing 2.0 behavior remains compatible.
- Consolidation accurately reflects local completion and deployment boundary.
