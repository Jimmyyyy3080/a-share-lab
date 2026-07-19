# Intraday Historical Plus Realtime Evidence Implementation Plan

> **For agentic workers:** Execute with tests first. This plan fixes how QQ Q&A explains market-hours evidence. Do not treat unfinished intraday prices as confirmed daily closes.

**Goal:** Make QQ Q&A explicitly combine historical daily data with today's realtime quote during trading hours, so answers stop implying that history cannot be used intraday.

**Architecture:** Add an evidence contract with two layers: `daily_basis` from the latest trusted full-market daily cache and `intraday_overlay` from realtime quote/minute state. Research answers render both layers with clear temporary-data caveats.

**Tech Stack:** Python, local CSV cache, Tencent/mootdx realtime quote, existing tools, DeepSeek evidence pack, pytest/unittest.

---

## Target Files

- Modify: `qq_bot/tools.py`
- Modify: `qq_bot/evidence.py`
- Modify: `qq_bot/research_orchestrator.py`
- Modify: `qq_bot/research_reasoner.py`
- Modify: `qq_bot/llm_summarizer.py`
- Modify: `qq_bot/qq_message_renderer.py`
- Modify: `qq_bot/response_templates.py`
- Modify: `qq_bot/agent_planner.py`
- Modify: `qq_bot/data_trust.py`
- Create or update: `qq_bot/intraday_evidence.py`
- Create or update: `tests/test_qq_bot_intraday_evidence_contract.py`
- Update docs: `docs/prd/plans/consolidation.md`

## Tasks

### Task 1: Evidence model

- [x] Write tests for `daily_basis` and `intraday_overlay` with fresh, stale, missing, and market-closed states.
- [x] Implement a normalized evidence object with source, as-of time, trade date, stale flag, and confidence.
- [x] Mark intraday indicators as temporary.

### Task 2: Daily basis extraction

- [x] Write tests for MA, recent return, RPS, drawdown, and trend calculated from trusted historical cache.
- [x] Reuse the validated trusted effective date from Phase 32.
- [x] Avoid using partial latest-date rows for daily-basis calculations unless explicitly marked.

### Task 3: Realtime overlay extraction

- [x] Write tests for current price, change percent, amount, quote time, 1-minute/5-minute movement when available, and stale detection.
- [x] Use Tencent quote first and mootdx fallback.
- [x] Degrade only the intraday overlay if realtime quote is unavailable.

### Task 4: Q&A rendering

- [x] Write tests showing market-hours answers include both "历史日线基础" and "盘中实时观察".
- [x] Replace blunt "证据不足" copy with specific missing-domain reasons.
- [x] Ensure no backend fields such as `cache`, `fresh`, or `market_sync_status` appear in QQ front messages.

### Task 5: LLM prompt contract

- [x] Write tests proving DeepSeek receives only bounded evidence.
- [x] Add prompt instructions: daily basis is confirmed; intraday overlay is temporary.
- [x] Run claim verification against both layers.

## Verification

- [x] Run `python -m pytest tests/test_qq_bot_intraday_evidence_contract.py tests/test_qq_bot_ai_qa_agent.py tests/test_qq_bot_message_renderer.py`.
- [x] Simulate market-open and market-closed states.
- [x] Ask deterministic cases such as `浪潮信息现在怎么看` and `300390现在多少线`.

## Acceptance Criteria

- During trading hours, the bot can read prior historical daily data and says so.
- Today's realtime data is used only as intraday overlay.
- Missing realtime data does not erase historical daily analysis.
- QQ messages are readable and avoid raw backend fields.
- No trading or order behavior is added.
