# Policy And Overseas Mapping Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add controlled policy and overseas mapping so Research Pro can explain cross-market and policy relationships only when verified evidence exists.

**Architecture:** Store static mapping examples in config, normalize incoming policy/overseas events, match them to A-share themes, and require local A-share confirmation before using them as active catalysts.

**Tech Stack:** JSON config, Python standard library, Research Pro catalyst library, pytest.

## Global Constraints

- Mapping is not causality by itself.
- Overseas or policy evidence must be dated and sourced.
- A-share confirmation must come from sector movement, capital flow, or related stock movement.
- No hidden browser scraping or unbounded search in QQ runtime.

---

## Target Files

- Create: `config/research_theme_mappings.example.json`
- Create: `qq_bot/research_pro/theme_mapping.py`
- Modify: `qq_bot/research_pro/catalyst_library.py`
- Modify: `qq_bot/research_pro/evidence_pack.py`
- Test: `tests/test_qq_bot_research_pro_theme_mapping.py`

## Tasks

### Task 1: Add mapping config contract

- [ ] Write tests that load the example config and validate required fields.
- [ ] Create policy mappings such as AI policy to算力/服务器/光模块 and国产替代 to半导体/信创.
- [ ] Create overseas mappings such as Nvidia to算力/服务器/液冷/光模块 and Micron to存储/HBM/DRAM.
- [ ] Ensure config contains no credentials or private endpoint URLs.

### Task 2: Match events to themes

- [ ] Write tests for exact theme match, alias match, ambiguous match, and no match.
- [ ] Implement `match_theme_mappings(event: dict, mappings: dict) -> list[dict]`.
- [ ] Return mapping confidence and related A-share themes.
- [ ] Preserve original event source and date.

### Task 3: Require A-share confirmation

- [ ] Write tests proving overseas mapping without A-share confirmation is downgraded.
- [ ] Implement `confirm_mapped_theme(mapping: dict, sector_context: dict, capital_timeline: dict | None) -> dict`.
- [ ] Confirmation can come from sector涨幅,扩散,资金, or relevant stock movement.
- [ ] Output labels: confirmed, watch_only, rejected.

### Task 4: Wire into catalyst evidence

- [ ] Add catalyst-library tests for policy and overseas mapped catalysts.
- [ ] Attach confirmed mappings to `driver_attribution`.
- [ ] Render watch-only mappings as observation, not cause.

### Task 5: Verification

- [ ] Run `python -m pytest tests/test_qq_bot_research_pro_theme_mapping.py tests/test_qq_bot_research_pro_catalyst_library.py -q`.
- [ ] Run `python -m compileall -q qq_bot/research_pro`.

## Acceptance Criteria

- Policy/overseas mapping cannot appear as a strong catalyst without A-share confirmation.
- Watch-only mapping is clearly labeled.
- No mapping requires network access during QQ answer generation.
