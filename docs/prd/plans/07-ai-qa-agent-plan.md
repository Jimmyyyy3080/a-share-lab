# AI Q&A Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade the current rule-based QQ Q&A into a tool-driven, evidence-grounded AI research assistant.

**Architecture:** Keep deterministic intent parsing as the first safety layer. Convert user messages into structured queries, call the Tool & Evidence Layer from plan 06, then summarize with an optional LLM only inside the evidence boundary. If the LLM is unavailable or evidence is insufficient, fall back to safe template answers.

**Tech Stack:** Python, existing QQ message handler, local tools/evidence layer, optional OpenAI-compatible LLM provider, unittest/pytest-compatible tests.

---

## Scope

This plan implements B2. It does not implement autonomous trading, broker integration, public account registration, or payment. It must not break existing rule-based Q&A.

## Target Files

- Create `qq_bot/agent_query.py`
- Create `qq_bot/agent_planner.py`
- Create `qq_bot/llm_summarizer.py`
- Modify `qq_bot/message_handler.py`
- Modify `qq_bot/response_templates.py` if new evidence answer templates are needed.
- Add tests in `tests/test_qq_bot_ai_qa_agent.py`

## Structured Query Contract

```python
{
    "intent": "stock_deep_analysis" | "sector_topic" | "market_status" | "watch_pool" | "compare" | "help",
    "target": "300390",
    "topic": "锂电",
    "raw": "分析300390",
    "requires_llm": True,
    "required_tools": ["data_trust", "stock_profile", "stock_deep_factors"],
}
```

## Tasks

### Task 1: Parse structured queries

- [ ] Add tests for `分析300390`, `今天锂电怎么看`, `大盘`, `观察池`, simple compare questions, and unknown phrases.
- [ ] Implement `qq_bot/agent_query.py` with `build_structured_query(message: str)`.
- [ ] Preserve existing `parse_intent()` behavior for backward compatibility.
- [ ] Unknown or unsupported questions must map to `help` or safe unsupported response.

### Task 2: Plan tool calls

- [ ] Add tests that each structured query maps to required tool names.
- [ ] Implement `qq_bot/agent_planner.py` with `plan_tools(query)`.
- [ ] Use plan 06 registry names: `data_trust`, `stock_profile`, `stock_deep_factors`, `market_status`, `sector_topic`, `watch_pool`, `daily_report`.
- [ ] Do not allow planner to choose arbitrary Python functions or shell commands.

### Task 3: Build evidence-grounded replies

- [ ] Add tests that stock, sector, market, and watch-pool replies include evidence sources and latest trade date.
- [ ] Use `build_evidence_pack()` from plan 06.
- [ ] Implement a template fallback reply for each major intent.
- [ ] If evidence confidence is `low`, answer with missing-evidence explanation rather than a strong conclusion.

### Task 4: Add optional LLM summarizer

- [ ] Add tests with a fake LLM client that only receives evidence pack content.
- [ ] Implement `qq_bot/llm_summarizer.py` with a provider interface:

```python
class LlmSummarizer:
    def summarize(self, evidence: dict) -> str:
        ...
```

- [ ] Add config flag `QQ_BOT_LLM_ENABLED`, default `false`.
- [ ] When disabled or failing, fall back to deterministic templates.
- [ ] Never send raw credentials, tokens, or unbounded chat history to the LLM.

### Task 5: Wire into QQ message handler

- [ ] Add tests for group/private message paths with `advanced` and `free_trial` tiers.
- [ ] Route advanced Q&A through structured query and evidence.
- [ ] Keep `free_trial` and `basic` gates from Phase 05.
- [ ] Keep data stale/failed guard from Phase 01.
- [ ] Keep compliance sanitizer and paid-service disclaimer.

### Task 6: Support lightweight follow-up context

- [ ] Add tests for a follow-up such as `它的风险呢` after `分析300390`.
- [ ] Implement a small in-memory context keyed by target type and target ID.
- [ ] Store only recent intent/target metadata, not sensitive message content.
- [ ] Expire context after a short TTL or max turn count.

## Verification

- Run `python -m unittest tests.test_qq_bot_ai_qa_agent -v`.
- Run `python -m unittest discover tests -v`.
- Manually simulate:
  - `分析300390`
  - `今天锂电怎么看`
  - `观察池`
  - `它的风险呢`
  - unsupported phrases

## Acceptance Criteria

- Q&A uses structured query, tool plan, evidence pack, then summary.
- LLM is optional and evidence-bounded.
- No evidence means weak answer, refusal, or degradation.
- Existing Phase 01-05 behavior remains intact.
- No buy/sell instructions, no guaranteed-profit language, no trading automation.
