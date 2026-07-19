# Research Pro Catalyst Conviction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Turn catalyst items into a conviction layer that says which drivers are verified, which are watch-only, and whether the move is mainly event-driven, capital-driven, technical, or still unconfirmed.

**Architecture:** Add a catalyst conviction builder on top of `catalyst_pack`. It scores verified drivers, discounts watch-only mappings, tracks missing driver families, and exposes one compact summary for writer/scenario usage.

**Tech Stack:** Python standard library, existing Research Pro catalyst pack, pytest.

## Global Constraints

- Never upgrade watch-only policy/overseas mapping into verified causality.
- No fabricated policy, overseas, announcement, earnings, or industry-news catalyst.
- If no verified event exists, say the move is more likely capital/technical/rotation evidence, not four mechanical "none" rows.

---

## Target Files

- Create: `qq_bot/research_pro/catalyst_conviction.py`
- Modify: `qq_bot/research_pro/evidence_pack.py`
- Modify: `qq_bot/research_pro/scorecard.py`
- Modify: `qq_bot/research_pro/scenario_engine.py`
- Modify: `qq_bot/research_pro/__init__.py`
- Test: `tests/test_qq_bot_research_pro_catalyst_conviction.py`
- Test: `tests/test_qq_bot_research_pro_scorecard.py`
- Test: `tests/test_qq_bot_research_pro_scenario_engine.py`

## Tasks

### Task 1: Build catalyst conviction

- [x] Write failing tests for verified multi-source catalyst, watch-only mapping, only capital rotation, only technical rebound, and empty catalyst pack.
- [x] Implement `build_catalyst_conviction(catalyst_pack: dict) -> dict`.
- [x] Return `score`, `level`, `verified_drivers`, `watch_only_drivers`, `missing_drivers`, `dominant_driver`, `summary`, and `confidence`.
- [x] Keep score deterministic and bounded 0-100.

### Task 2: Attach conviction to pack and scoring

- [x] Write failing tests showing `build_stock_evidence_pack()` attaches `catalyst_conviction`.
- [x] Let formal scorecard read catalyst conviction where available.
- [x] Let scenario engine use conviction strength instead of counting raw catalyst items only.
- [x] Preserve behavior when conviction is missing.

### Task 3: Verification

- [x] Run `python -m pytest tests/test_qq_bot_research_pro_catalyst_conviction.py tests/test_qq_bot_research_pro_scorecard.py tests/test_qq_bot_research_pro_scenario_engine.py -q`.
- [x] Run `python -m pytest tests/test_qq_bot_research_pro_catalyst_library.py tests/test_qq_bot_research_pro_theme_mapping.py -q`.
- [x] Run `python -m compileall -q qq_bot/research_pro`.

## Acceptance Criteria

- Verified drivers score higher than watch-only mappings.
- Missing catalysts are explained without mechanical "无" rows.
- Scorecard and scenarios remain deterministic.
