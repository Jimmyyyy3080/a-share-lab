# Market Heat And Interaction Layer Implementation Plan

> **For agentic workers:** Execute with tests first. This plan adds market heat, investor interaction, and concept-hit evidence for richer theme attribution.

**Goal:** Reduce bland "no clear catalyst" responses by adding real attention, interaction, and concept mapping evidence while preserving evidence boundaries.

**Architecture:** Add separate adapters for investor interaction, hot ranking, popularity ranking, and concept-hit mapping. Normalize each as attention/context evidence, not proof of causality. Feed them into theme attribution, stock Q&A, sector Q&A, and Research Pro prompts.

**Tech Stack:** Python, CNINFO/互动易, Tonghuashun hot rank, Eastmoney appdata, local cache, source health, pytest/unittest.

---

## Target Files

- Create or update: `qq_bot/research_data/market_heat.py`
- Create or update: `qq_bot/research_data/investor_interaction.py`
- Create or update: `qq_bot/research_data/concept_hit.py`
- Modify: `qq_bot/research_data/gateway.py`
- Modify: `qq_bot/tools.py`
- Modify: `qq_bot/agent_planner.py`
- Modify: `qq_bot/research_orchestrator.py`
- Modify: `qq_bot/sector_evidence.py`
- Modify: `qq_bot/llm_summarizer.py`
- Modify: `qq_bot/qq_message_renderer.py`
- Create or update: `tests/test_research_data_market_heat.py`
- Create or update: `tests/test_qq_bot_theme_attribution.py`
- Update docs: `docs/prd/plans/consolidation.md`

## Tasks

### Task 1: Investor interaction

- [x] Write tests for investor question, company reply, date, source link, stock code/name, and empty responses.
- [x] Normalize interaction records as company-context evidence.
- [x] Redact personal identifiers if present.

### Task 2: Hot and popularity ranking

- [x] Write tests for rank, rank change, popularity score, concept labels, price, and source date.
- [x] Normalize available popularity rankings into a shared heat schema. The production adapter currently uses Eastmoney; a future Tonghuashun adapter can reuse the same schema.
- [x] Treat ranking as attention evidence, not direct price-causality evidence.

### Task 3: Concept-hit mapping

- [x] Write tests for stock-to-concept mappings, concept heat, confidence, and aliases.
- [x] Use concept-hit data to support "which theme is this stock trading on."
- [x] Keep local fallback mapping when endpoint is unavailable.

### Task 4: Attribution integration

- [x] Add `market_heat`, `investor_interaction`, and `concept_hit` tools.
- [x] Feed these tools into broad stock analysis, theme query, sector move reason, and intraday scan.
- [x] Update attribution copy to separate event catalyst, heat signal, capital rotation, and technical rebound.

### Task 5: Message quality

- [x] Write tests ensuring QQ copy does not repeat "资金数据暂未通过校验" four times.
- [x] Render concise heat evidence: rank, rank change, linked concept, and caveat.
- [x] Keep "当前暂无明确事件催化" only when no event/heat/interaction evidence exists.

## Verification

- [x] Run `python -m pytest tests/test_research_data_market_heat.py tests/test_qq_bot_theme_attribution.py tests/test_qq_bot_message_renderer.py`.
- [x] Live probe representative stocks, interaction records, and concept mappings.
- [x] Confirm no prompt or credential is stored in cache.

## Acceptance Criteria

- Stock and theme answers include market heat or interaction evidence when available.
- Concept mapping improves横向对比 and题材归因.
- Heat evidence is not overstated as causality.
- Unsupported policy/overseas catalysts are not fabricated.
- No trading or order behavior is added.

## Completion Note

The shared schema and evidence boundaries are complete. The current production heat adapter is `a-stock-data/eastmoney-popularity`; Tonghuashun is not claimed as connected. On 2026-07-11, a forced probe for `000977` returned fresh CNINFO interaction and Eastmoney concept-hit evidence, while the popularity endpoint degraded to an explicit stale-cache fallback. This is treated as unavailable current heat, not as fresh causal evidence.
