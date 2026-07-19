# Research Pro Cross-Section Matrix Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Upgrade Research Pro cross-section comparison from coarse groups to a role-ranked matrix that explains leaders, followers, laggards, false strength, and watch-only directions.

**Architecture:** Add a focused matrix builder that scores each row by momentum, capital, breadth, leadership, and catalyst support. Keep the existing `compare_research_targets()` interface compatible while attaching the richer matrix for downstream writer and scenario logic.

**Tech Stack:** Python standard library, existing `qq_bot.research_pro` package, pytest.

## Global Constraints

- Research observation only; no buy/sell instruction, no automatic trading, no brokerage connection, no order placement.
- Do not send raw tokens, secrets, QQ identifiers, cookies, or credentials to LLM.
- No QQ-facing output may include backend terms such as cache, fresh, artifact, stale, market_sync_status, or source paths.
- Missing numeric evidence must not render as zero unless the evidence explicitly says zero.

---

## Target Files

- Create: `qq_bot/research_pro/cross_section_matrix.py`
- Modify: `qq_bot/research_pro/cross_section.py`
- Modify: `qq_bot/research_pro/__init__.py`
- Test: `tests/test_qq_bot_research_pro_cross_section_matrix.py`
- Test: `tests/test_qq_bot_research_pro_cross_section.py`

## Tasks

### Task 1: Build matrix scoring

- [x] Write failing tests for rows with leader, follower, laggard, false-strength, and watch-only shapes.
- [x] Implement `build_cross_section_matrix(rows: list[dict]) -> dict`.
- [x] Produce normalized rows with `momentum_score`, `capital_score`, `breadth_score`, `leadership_score`, `catalyst_score`, `total_score`, `role`, and `reason`.
- [x] Ensure missing flow or breadth is marked as low confidence instead of fake zero evidence.

### Task 2: Preserve existing comparison API

- [x] Write failing tests showing `compare_research_targets()` still returns `leaders`, `followers`, `laggards`, `false_strength`, `ranking`, and `group_summaries`.
- [x] Modify `compare_research_targets()` to call `build_cross_section_matrix()`.
- [x] Attach `matrix` and `matrix_summary` to the comparison result.
- [x] Keep old writer tests passing.

### Task 3: Verification

- [x] Run `python -m pytest tests/test_qq_bot_research_pro_cross_section_matrix.py tests/test_qq_bot_research_pro_cross_section.py -q`.
- [x] Run `python -m pytest tests/test_qq_bot_research_orchestrator.py tests/test_qq_bot_research_pro_writer_v2.py -q`.
- [x] Run `python -m compileall -q qq_bot/research_pro`.

## Acceptance Criteria

- Cross-section roles are deterministic.
- Existing comparison consumers remain compatible.
- Matrix output gives concrete reasons for each role.
