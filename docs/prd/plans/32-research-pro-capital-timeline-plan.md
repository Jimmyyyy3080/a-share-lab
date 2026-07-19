# Research Pro Capital Timeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add evidence-bound multi-day capital timelines for stock and sector research answers.

**Architecture:** Normalize capital-flow rows into a compact timeline model, derive continuity labels deterministically, attach the result to Research Pro evidence packs, and render a QQ-facing capital timeline section. Existing 1/3/5/10-day capital fields stay compatible.

**Tech Stack:** Python standard library, existing `qq_bot.research_pro` package, existing tool/evidence contracts, pytest.

## Global Constraints

- Research observation only; no buy/sell instruction, no automatic trading, no brokerage connection, no order placement.
- Do not send raw tokens, secrets, QQ identifiers, cookies, or credentials to LLM.
- No QQ-facing output may include backend terms such as cache, fresh, artifact, stale, market_sync_status, or source paths.
- New adapters must be timeout/cache/rate-limit friendly and degrade honestly when evidence is missing.

---

## Target Files

- Create: `qq_bot/research_pro/capital_timeline.py`
- Modify: `qq_bot/research_pro/evidence_pack.py`
- Modify: `qq_bot/research_pro/writer.py`
- Test: `tests/test_qq_bot_research_pro_capital_timeline.py`
- Test: `tests/test_qq_bot_research_pro_writer_v2.py`

## Tasks

### Task 1: Normalize capital timeline rows

- [ ] Write failing tests for daily rows, missing dates, yuan/unit normalization, duplicate date replacement, and empty input.
- [ ] Implement `build_capital_timeline(records: list[dict]) -> dict`.
- [ ] Produce `points`, `latest`, `window_totals`, `quality_flags`, and `confidence`.
- [ ] Verify no raw source payload leaks into the returned object.

### Task 2: Derive capital continuity labels

- [ ] Write failing tests for continuous inflow, rebound, cliff outflow, mixed, and insufficient evidence.
- [ ] Implement `classify_capital_timeline(points: list[dict]) -> dict`.
- [ ] Add explanation text such as "4 天里 3 天净流入" or "最后一日出现断崖流出".
- [ ] Keep labels deterministic and independent of LLM.

### Task 3: Attach to Research Pro evidence packs

- [ ] Write failing evidence-pack tests showing `capital_timeline` exists when `stock_capital_flow` has daily rows.
- [ ] Modify `build_stock_evidence_pack()` to include `capital_timeline`.
- [ ] For missing daily rows, keep existing `capital_flow.periods` behavior and add no false timeline.
- [ ] Preserve all existing Research Pro 1.0 tests.

### Task 4: Render QQ capital timeline

- [ ] Write failing writer tests expecting `【资金时间线】`, recent dates, net amounts, and continuity explanation.
- [ ] Modify `render_stock_research_pro()` to show the timeline before `【资金筹码】`.
- [ ] If timeline is missing, avoid a noisy placeholder and keep the old capital summary.
- [ ] Ensure output contains no backend field names or forbidden trading language.

### Task 5: Verification

- [ ] Run `python -m pytest tests/test_qq_bot_research_pro_capital_timeline.py tests/test_qq_bot_research_pro_writer_v2.py -q`.
- [ ] Run `python -m pytest tests/test_qq_bot_research_pro_evidence_pack.py tests/test_qq_bot_research_pro_evidence_pack_v2.py tests/test_qq_bot_research_orchestrator.py -q`.
- [ ] Run `python -m compileall -q qq_bot/research_pro`.

## Acceptance Criteria

- Research Pro can show a recent multi-day capital timeline when evidence exists.
- Timeline classification is deterministic and tested.
- Missing timeline evidence degrades quietly.
- No LLM is required to calculate continuity.
