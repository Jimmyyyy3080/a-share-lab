# Research Pro Wenzhi Style Writer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Upgrade QQ-facing Research Pro output into a compact Wenzhi-style desk brief: direct conclusion, market structure, capital migration, catalyst stack, scorecard, scenarios, and concrete watch points.

**Architecture:** Keep deterministic rendering in `writer.py`, but split Wenzhi-style sections into small helpers. DeepSeek may polish only "judgment" text through the existing evidence-bound path; deterministic facts remain owned by local code.

**Tech Stack:** Python standard library, existing Research Pro writer, pytest.

## Global Constraints

- No Markdown heading markers such as `#` or bold markers such as `**` in QQ-facing output.
- No backend words such as cache, artifact, fresh, stale, market_sync_status, or source paths.
- No buy/sell/recommend/guarantee/order language.
- Use `【结论】`, compact section titles, light emoji, and short paragraphs.

---

## Target Files

- Modify: `qq_bot/research_pro/writer.py`
- Test: `tests/test_qq_bot_research_pro_writer_v2.py`
- Test: `tests/test_qq_bot_research_pro_acceptance.py`

## Tasks

### Task 1: Render market structure section

- [x] Write failing tests expecting `【盘面结构】`, `谁带队`, `谁补涨`, `谁掉队`, and `假强观察`.
- [x] Render cross-section matrix rows when available.
- [x] Keep old comparison fallback when matrix is missing.
- [x] Ensure no backend terms leak.

### Task 2: Render capital migration and catalyst stack

- [x] Write failing tests expecting `【资金迁移】` and `【催化强度】`.
- [x] Use `capital_migration_story` and `catalyst_conviction` when available.
- [x] For missing verified catalysts, render "未见可核验外部事件，当前更偏资金轮动或技术修复。"
- [x] Avoid duplicated capital/catalyst paragraphs.

### Task 3: Tighten conclusion and watch points

- [x] Write failing tests for concise conclusion and concrete watch points.
- [x] Update `_stock_conclusion()` and follow-up section to say what structure means.
- [x] Keep compliance note short and unchanged.
- [x] Preserve Research Pro 2.0 scorecard and scenario sections.

### Task 4: Verification

- [x] Run `python -m pytest tests/test_qq_bot_research_pro_writer_v2.py tests/test_qq_bot_research_pro_acceptance.py -q`.
- [x] Run full Research Pro regression.
- [x] Run `python -m compileall -q qq_bot/research_pro`.

## Acceptance Criteria

- Output reads like a desk brief, not a backend log.
- It clearly explains发生了什么、为什么重要、接下来盯什么.
- It stays evidence-bound and compliant.
