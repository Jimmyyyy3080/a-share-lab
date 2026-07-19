# B Q&A Quality And Evaluation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Improve B assistant entity understanding, multi-tool reasoning, follow-up isolation, evidence presentation, and measurable quality/cost.

**Architecture:** A deterministic entity resolver runs before structured-query planning and emits resolved, ambiguous, or unknown candidates with confidence. The planner selects required and optional tools under a latency budget; evidence formatting is deterministic, and a versioned evaluation runner scores parsing, grounding, refusal, latency, token usage, and estimated cost.

**Tech Stack:** Python standard-library matching, JSON fixtures, existing evidence/LLM guardrails, DeepSeek usage metadata, unittest.

---

## Target Files

- Create: `qq_bot/entity_resolver.py`
- Create: `qq_bot/qa_evaluation.py`
- Create: `config/sector_aliases.example.json`
- Create: `tests/fixtures/qa_evaluation_cases.json`
- Create: `scripts/evaluate_qq_bot_qa.py`
- Modify: `qq_bot/agent_query.py`
- Modify: `qq_bot/agent_planner.py`
- Modify: `qq_bot/tools.py`
- Modify: `qq_bot/evidence.py`
- Modify: `qq_bot/llm_provider.py`
- Modify: `qq_bot/llm_summarizer.py`
- Modify: `qq_bot/message_handler.py`
- Modify: `qq_bot/official_bot.py`
- Modify: `qq_bot/response_templates.py`
- Modify: `qq_bot/config.py`
- Test: `tests/test_qq_bot_entity_resolver.py`
- Test: `tests/test_qq_bot_context_planner.py`
- Test: `tests/test_qq_bot_evidence_presentation.py`
- Test: `tests/test_qq_bot_qa_evaluation.py`

## Tasks

### Task 1: Stock and sector entity resolution

- [x] Write failing tests for code formats, exact names, ST normalization, short names, former names/codes, sector aliases, typos, unknowns, and ambiguous candidates.
- [x] Implement deterministic normalization, exact/alias indices, bounded fuzzy scoring, confidence thresholds, and clarification candidates.
- [x] Never silently select a low-confidence or ambiguous entity.

### Task 2: Actor-isolated follow-up context

- [x] Write failing tests proving two users in one group cannot inherit each other's stock/topic context.
- [x] Extend context with resolved entity, prior focus, evidence references, timestamp, and TTL.
- [x] Derive a non-reversible actor key for official QQ messages without storing raw openids.
- [x] Support follow-ups such as `它最近有什么公告`, `财报呢`, `资金怎么看`, and `跟宁德比呢`.

### Task 3: Facet-aware multi-tool planning

- [x] Write failing tests for narrow realtime, announcement, financial, capital-flow, industry, report, broad-analysis, compare, and optional-tool failure plans.
- [x] Implement required/optional tool groups, maximum external-call budget, cache-aware ordering, and deterministic timeout budget.
- [x] Preserve data-trust and compliance gates for every plan.

### Task 4: Evidence list and factor contributions

- [x] Write failing tests for resolved-target disclosure, numbered evidence, source/as-of/status, positive/negative/missing factors, conflicts, and deterministic footer.
- [x] Extend the evidence pack with evidence items, factor contributions, entity confidence, cache state, and conflict flags.
- [x] Render clear deterministic evidence and factor sections for both LLM and fallback responses.
- [x] Update guardrails so unsupported claims cannot cite newly named domains without matching evidence.

### Task 5: Fixed evaluation and LLM cost

- [x] Create at least 40 versioned cases covering entities, aliases, ambiguity, context, plans, stale/missing evidence, refusal, injection, and evidence completeness.
- [x] Write failing tests for intent/entity/tool-plan scoring, appropriate refusal, over-refusal, evidence completeness, latency percentiles, provider fallback, token totals, and cost calculation.
- [x] Capture DeepSeek `usage` metadata without prompts, raw answers, keys, or QQ identifiers.
- [x] Implement JSON/Markdown evaluation reports and non-zero exit thresholds for regression use.

### Task 6: End-to-end QQ behavior

- [x] Write handler and official-Bot tests for clarification, actor context, multi-domain reply, evidence footer, and entitlement/compliance preservation.
- [x] Run the fixed set in deterministic mode and optional live-LLM mode.
- [x] Document baseline metrics and known unsupported question classes.

## Verification

- [x] Run `python -m unittest tests.test_qq_bot_entity_resolver tests.test_qq_bot_context_planner tests.test_qq_bot_evidence_presentation tests.test_qq_bot_qa_evaluation -v`.
- [x] Run `python scripts/evaluate_qq_bot_qa.py --mode deterministic --fail-on-regression`.
- [x] Run an optional DeepSeek evaluation with private env and verify token/cost metrics contain no prompt or secret.
- [x] Run the full suite and cloud smoke tests.

## Acceptance Criteria

- Fixed evaluation contains at least 40 cases.
- Exact entity accuracy is 100%, alias accuracy at least 95%, and ambiguous cases are never silently selected.
- Tool-plan accuracy is at least 95%; evidence source/date/status completeness is 100%.
- Appropriate refusal is at least 95%; over-refusal, average/P95 latency, provider fallback, tokens, and estimated cost are reported.
- All output remains evidence-bound and research-only; no automatic trading or order behavior is added.
