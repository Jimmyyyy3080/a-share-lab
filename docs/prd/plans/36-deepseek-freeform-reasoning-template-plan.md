# DeepSeek Free-Form Research Reasoning Template Implementation Plan

> **For agentic workers:** Execute with tests first. This plan upgrades language, structure, and reasoning style while keeping DeepSeek evidence-bound.

**Goal:** Make QQ answers feel closer to a senior market research operator: conclusion first, clear evidence, cross-section comparison, path reasoning, trigger conditions, and failure signals.

**Architecture:** A deterministic prompt contract converts structured evidence into a bounded DeepSeek input. DeepSeek writes only within evidence boundaries. A renderer then applies QQ-friendly formatting and compliance filters.

**Tech Stack:** Python, DeepSeek provider, evidence serializer, claim verifier, compliance guardrails, deterministic tests, optional live LLM evaluation.

---

## Target Files

- Modify: `qq_bot/llm_provider.py`
- Modify: `qq_bot/llm_summarizer.py`
- Modify: `qq_bot/research_reasoner.py`
- Modify: `qq_bot/claim_verifier.py`
- Modify: `qq_bot/qq_message_renderer.py`
- Modify: `qq_bot/response_templates.py`
- Modify: `qq_bot/research_orchestrator.py`
- Modify: `tests/fixtures/llm_eval_cases.json`
- Create or update: `tests/test_qq_bot_deepseek_research_template.py`
- Create or update: `tests/test_qq_bot_research_answer_quality.py`
- Update docs: `docs/prd/plans/consolidation.md`

## Tasks

### Task 1: Research answer schema

- [x] Write tests for required sections: conclusion, confirmed facts, cross-section, capital migration, scenarios, triggers, failure signals, watch points, and data gaps.
- [x] Update the LLM schema and fallback schema.
- [x] Ensure missing evidence produces explicit data gaps instead of invented analysis.

### Task 2: Senior market style prompt

- [x] Add prompt instructions: "像资深盘中研究助理，不喊单，只解释盘面。"
- [x] Require concise but concrete language.
- [x] Ban raw backend fields, raw JSON, and unsupported causal claims.
- [x] Allow emoji sparingly in final renderer, not inside evidence JSON.

### Task 3: Cross-section and scenario reasoning

- [x] Feed available leaders, followers, laggards, fake-strength candidates, sector flow, heat, and sentiment into the prompt.
- [x] Generate path A/B/C only when evidence is sufficient.
- [x] Add trigger and failure-signal rules.

### Task 4: Claim verification

- [x] Extend claim verifier to catch unsupported numeric claims, unsupported policy/overseas catalysts, and unsupported buy/sell-like phrasing.
- [x] If verification fails, fall back to deterministic evidence summary.
- [x] Log verification failures without raw prompts or private QQ identifiers.

### Task 5: Evaluation

- [x] Add fixed cases for stock, sector, theme, intraday move, close review, missing evidence, and prompt injection.
- [x] Score conclusion quality, evidence grounding, path reasoning, over-refusal, unsupported claims, and QQ readability.
- [x] Add optional live DeepSeek evaluation behind private env only.

## Verification

- [x] Run `python -m pytest tests/test_qq_bot_deepseek_research_template.py tests/test_qq_bot_research_answer_quality.py tests/test_qq_bot_qa_evaluation.py tests/test_qq_bot_claim_verifier.py`.
- [x] Run deterministic Q&A evaluation.
- [x] Run optional live DeepSeek evaluation only when configured.

## Acceptance Criteria

- Answers follow conclusion, facts, comparison, scenarios, triggers, failure signals, watch points, and data gaps.
- DeepSeek receives only sanitized evidence packs.
- Final QQ output is readable and does not show backend fields.
- Unsupported claims are blocked or downgraded.
- No trading or order behavior is added.
