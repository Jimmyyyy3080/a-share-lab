# Dragon Tiger Detail Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade Dragon Tiger List evidence from a net amount line into a compact support/distribution/mixed-participation analysis.

**Architecture:** Normalize Dragon Tiger rows into a detail model, classify participation based on net amount, buy/sell concentration, institution fields, and seat categories when available, then render a concise QQ section.

**Tech Stack:** Python standard library, existing research data domain adapters, Research Pro evidence pack and writer, pytest.

## Global Constraints

- Do not guess seat identities that are not present in data.
- Do not label any seat as illegal/manipulative.
- No paid hidden API, credential, or cookie.
- Dragon Tiger detail is supporting evidence, not trading advice.

---

## Target Files

- Create: `qq_bot/research_pro/dragon_tiger.py`
- Modify: `qq_bot/research_pro/evidence_pack.py`
- Modify: `qq_bot/research_pro/writer.py`
- Test: `tests/test_qq_bot_research_pro_dragon_tiger.py`
- Test: `tests/test_qq_bot_research_pro_writer.py`

## Tasks

### Task 1: Normalize Dragon Tiger records

- [ ] Write failing tests for net buy, buy amount, sell amount, institution net, reason, date, and missing seat details.
- [ ] Implement `normalize_dragon_tiger(records: list[dict]) -> dict`.
- [ ] Normalize all amount fields to yuan.
- [ ] Preserve unknown fields only as quality flags, not raw payload.

### Task 2: Classify participation

- [ ] Write tests for institutional support, distribution pressure, mixed participation, and insufficient detail.
- [ ] Implement `classify_dragon_tiger(detail: dict) -> dict`.
- [ ] Output `interpretation_label`, `summary`, `positive`, `negative`, and `confidence`.

### Task 3: Attach to evidence pack

- [ ] Add evidence-pack tests proving `dragon_tiger_detail` exists when tool evidence exists.
- [ ] Keep old `dragon_tiger` raw-compatible field if existing tests depend on it.
- [ ] Missing Dragon Tiger evidence must not degrade price/sector evidence.

### Task 4: Render QQ Dragon Tiger detail

- [ ] Write writer tests for support, mixed, and missing detail.
- [ ] Render `【龙虎榜】` with net amount, institution hint, reason, and interpretation.
- [ ] Avoid buy/sell instructions; use "承接", "分歧", "席位参与" style wording.

### Task 5: Verification

- [ ] Run `python -m pytest tests/test_qq_bot_research_pro_dragon_tiger.py tests/test_qq_bot_research_pro_writer.py -q`.
- [ ] Run `python -m compileall -q qq_bot/research_pro`.

## Acceptance Criteria

- Dragon Tiger output says what evidence exists and what is missing.
- Institution/seat statements are only shown when present in data.
- No output encourages following a seat or placing a trade.
