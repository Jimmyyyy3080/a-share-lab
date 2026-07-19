# QQ Q&A Assistant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expand the existing rule-based QQ bot into a structured research Q&A assistant that answers stock, market, sector, and observation-pool questions using trusted local artifacts first.

**Architecture:** Keep intent parsing deterministic for v1. Add an answer assembly layer that merges local artifacts, data trust status, compliance filtering, and optional `a-stock-data` enrichment behind feature flags.

**Tech Stack:** Python, pytest, pandas, existing `qq_bot/` modules, existing `outputs/` artifacts, optional `a-stock-data` integration.

---

## Scope

This plan implements Phase 2 B 随问随答 AI 助手. It starts after A+D is stable. The first version should remain rule-based plus structured summarization; full LLM reasoning can be added later behind a provider boundary.

## Target Files

- Modify `qq_bot/message_handler.py` to improve intent coverage.
- Modify `qq_bot/data_service.py` to expose structured answer inputs.
- Modify `qq_bot/response_templates.py` to format stock, sector, market, and deep-analysis answers.
- Modify `qq_bot/compliance.py` only if additional banned terms are needed.
- Add tests in `tests/test_qq_bot_qa_assistant.py`.

## Supported Questions

- `300390` or `分析300390`: individual stock summary from local artifacts.
- `今天锂电怎么看`: sector or concept summary when matching data exists.
- `大盘` or `今天市场怎么样`: market status summary.
- `选股` or `观察池`: current observation pool summary.
- `帮助`: command menu with research-only boundaries.

## Tasks

### Task 1: Expand intent parsing safely

- [ ] Add tests for stock code, Chinese stock name, sector phrase, market phrase, observation-pool phrase, and unknown phrase.
- [ ] Update `parse_intent()` without breaking existing supported commands.
- [ ] Ensure unknown phrases return help or a safe unsupported message.

### Task 2: Build structured answer inputs

- [ ] Add data-service functions for sector/concept lookup and observation-pool summary if existing functions are insufficient.
- [ ] Keep all reads local-first from `outputs/`.
- [ ] Add optional `a-stock-data` enrichment only behind an explicit config flag.
- [ ] Add tests for missing artifacts and empty rows.

### Task 3: Format research answers

- [ ] Update response templates so answers include: conclusion-style summary, data date, sources, key signals, risks, and disclaimer-compatible language.
- [ ] Avoid words such as 推荐, 买入, 卖出, 建仓, 满仓, 包赚, 稳赚, 保证收益.
- [ ] Add tests that compliance filtering removes high-risk trading wording.

### Task 4: Add answer reliability markers

- [ ] Display `数据状态`, `行情有效日`, and source artifacts in market-sensitive answers.
- [ ] If status is `stale` or `failed`, make the answer a data-warning response rather than a normal analysis.
- [ ] Add tests for stale and failed data trust states.

## Verification

- Run `pytest tests/test_qq_bot_qa_assistant.py -v`.
- Run all QQ bot tests: `pytest tests/test_qq_bot_*.py -v`.
- Manually simulate messages for `帮助`, `大盘`, `选股`, `分析300390`, and a sector phrase.

## Acceptance Criteria

- Q&A uses local trusted artifacts before any optional external enrichment.
- Every market-sensitive answer includes data date and source context.
- Stale or failed data prevents normal-looking analysis.
- The assistant never gives personalized trading instructions.
- Phase 2 can be disabled without affecting Phase 1 daily pushes.
