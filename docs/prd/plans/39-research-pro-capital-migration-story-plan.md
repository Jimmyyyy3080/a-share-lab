# Research Pro Capital Migration Story Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Explain where funds are likely flowing from and to, and whether the move is internal rotation, mainline shift, broad rotation, weak no-direction, or risk-off outflow.

**Architecture:** Add a deterministic capital migration story builder that consumes the cross-section matrix and optional capital timelines. Attach the story to `research_pro_comparison` so the writer can render one coherent market-structure paragraph.

**Tech Stack:** Python standard library, Research Pro matrix/comparison helpers, pytest.

## Global Constraints

- Migration language must describe observed evidence, not future certainty.
- No action instruction, no profit promise, no broker/order workflow.
- Missing source/destination evidence must degrade to weak/no-direction, not invented rotation.

---

## Target Files

- Create: `qq_bot/research_pro/capital_migration.py`
- Modify: `qq_bot/research_pro/cross_section.py`
- Modify: `qq_bot/research_pro/__init__.py`
- Test: `tests/test_qq_bot_research_pro_capital_migration.py`
- Test: `tests/test_qq_bot_research_pro_cross_section.py`

## Tasks

### Task 1: Classify migration type

- [x] Write failing tests for `internal_rotation`, `mainline_shift`, `broad_rotation`, `weak_no_direction`, and `risk_off_outflow`.
- [x] Implement `build_capital_migration_story(matrix: dict, timelines: dict | None = None) -> dict`.
- [x] Return `migration_type`, `from`, `to`, `summary`, `evidence_lines`, `watch_points`, and `confidence`.
- [x] Use only matrix/timeline evidence, never LLM inference.

### Task 2: Attach to comparison result

- [x] Write failing tests showing `compare_research_targets()` includes `capital_migration_story`.
- [x] Keep existing `capital_migration` string for compatibility.
- [x] Make the old string derive from the v2 story when possible.
- [x] Preserve old tests and output keys.

### Task 3: Verification

- [x] Run `python -m pytest tests/test_qq_bot_research_pro_capital_migration.py tests/test_qq_bot_research_pro_cross_section.py -q`.
- [x] Run `python -m pytest tests/test_qq_bot_research_orchestrator.py tests/test_qq_bot_research_pro_scenario_engine.py -q`.
- [x] Run `python -m compileall -q qq_bot/research_pro`.

## Acceptance Criteria

- Every migration story has at least one watch point.
- Weak evidence stays weak; the bot does not fabricate a source/destination.
- Existing Research Pro comparison behavior stays compatible.
