# Formal Scorecard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade Research Pro scoring into a formal scorecard with dimension weights, score, evidence, missing fields, confidence, and human meaning.

**Architecture:** Keep the existing score_stock_pack_v2 boundary but introduce an explicit formal scorecard object. Writer and LLM payload consume the formal object while old score fields remain available for compatibility.

**Tech Stack:** Python standard library, Research Pro scoring/writer modules, pytest.

## Global Constraints

- Scores are deterministic from evidence.
- The LLM may explain but may not change numeric scores.
- Every score dimension must include positive evidence, negative evidence, missing evidence, and confidence.
- No score may imply investment advice.

---

## Target Files

- Create: `qq_bot/research_pro/scorecard.py`
- Modify: `qq_bot/research_pro/scoring.py`
- Modify: `qq_bot/research_pro/writer.py`
- Modify: `qq_bot/research_orchestrator.py`
- Test: `tests/test_qq_bot_research_pro_scorecard.py`
- Test: `tests/test_qq_bot_research_pro_writer_v2.py`

## Tasks

### Task 1: Define formal scorecard model

- [ ] Write tests for seven required dimensions: market, theme, price_volume, capital_continuity, fundamentals_events, technical, risk.
- [ ] Implement `build_formal_scorecard(pack: dict, score_v2: dict) -> dict`.
- [ ] Each dimension returns weight, score, status, positive, negative, missing, confidence, and explanation.

### Task 2: Add capital continuity and catalyst strength dimensions

- [ ] Write tests proving capital timeline and catalyst library affect scorecard explanations.
- [ ] Use timeline labels and catalyst confidence to enrich existing capital/theme dimensions.
- [ ] Missing timeline/catalyst lowers confidence, not necessarily score.

### Task 3: Add scorecard summary and grade

- [ ] Write tests for total score, grade, major drivers, major risks, and missing domains.
- [ ] Implement deterministic grade labels: strong_tracking, mainline_watch, neutral_watch, weak_evidence, insufficient.
- [ ] Keep Chinese writer labels separate from internal enum labels.

### Task 4: Render formal scorecard

- [ ] Update writer tests to expect `【完整评分表】`.
- [ ] Render each dimension as `市场 12/15：...`.
- [ ] Keep `【多维评分】` compatibility only if scorecard is missing.

### Task 5: Verification

- [ ] Run `python -m pytest tests/test_qq_bot_research_pro_scorecard.py tests/test_qq_bot_research_pro_writer_v2.py -q`.
- [ ] Run broader Research Pro regression.

## Acceptance Criteria

- Every formal scorecard dimension has score, weight, explanation, confidence, and evidence lists.
- Scorecard remains deterministic and evidence-bound.
- QQ output is concise and does not become a table dump.
