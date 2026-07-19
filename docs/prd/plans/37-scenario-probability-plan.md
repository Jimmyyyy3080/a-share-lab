# Scenario Probability Model Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Research Pro path probabilities more precise by deriving A/B/C probabilities from the formal scorecard, capital timeline, catalyst strength, cross-section, and risk signals.

**Architecture:** Replace fixed score bands with a deterministic scenario probability model. The model emits probabilities, evidence basis, trigger conditions, failure signals, and calibration notes. Writer renders this as path reasoning without trading instructions.

**Tech Stack:** Python standard library, Research Pro scenario engine, formal scorecard, pytest.

## Global Constraints

- Probabilities are research scenarios, not predictions or guarantees.
- A/B/C probabilities must sum to 100.
- LLM cannot invent or modify probabilities.
- Scenario output must remain compliant and evidence-bound.

---

## Target Files

- Modify: `qq_bot/research_pro/scenario_engine.py`
- Modify: `qq_bot/research_pro/writer.py`
- Modify: `qq_bot/research_orchestrator.py`
- Test: `tests/test_qq_bot_research_pro_scenario_engine.py`
- Test: `tests/test_qq_bot_research_pro_writer_v2.py`

## Tasks

### Task 1: Define probability inputs

- [ ] Write tests for scorecard-only, timeline-only, catalyst-only, cross-section-only, and risk-heavy packs.
- [ ] Implement `extract_scenario_inputs(pack: dict, scorecard: dict | None, comparison: dict | None) -> dict`.
- [ ] Normalize inputs to bounded values from 0 to 1.

### Task 2: Calculate base probabilities

- [ ] Write tests for strong continuation, mixed divergence, and risk-off paths.
- [ ] Implement `calculate_path_probabilities(inputs: dict) -> dict`.
- [ ] Ensure probabilities sum to 100 after rounding.

### Task 3: Generate evidence-specific triggers and failures

- [ ] Write tests for capital-flow triggers, catalyst triggers, leader/follower triggers, and risk failure signals.
- [ ] Update `build_scenarios()` to use the new probability model.
- [ ] Keep existing fallback behavior when scorecard is missing.

### Task 4: Render probability reasoning

- [ ] Update writer tests to expect route probabilities, logic, trigger, failure, and watch points.
- [ ] Add "概率只是情景权重，不代表确定结果" wording when useful.
- [ ] Avoid words that imply trade execution.

### Task 5: Verification

- [ ] Run `python -m pytest tests/test_qq_bot_research_pro_scenario_engine.py tests/test_qq_bot_research_pro_writer_v2.py -q`.
- [ ] Run full Research Pro regression.

## Acceptance Criteria

- A/B/C always sum to 100.
- More evidence changes probabilities in a deterministic direction.
- Every path has evidence basis, trigger, failure, and watch points.
