# DeepSeek LLM Provider Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a DeepSeek provider that becomes usable after the user supplies `DEEPSEEK_API_KEY` locally.

**Architecture:** Implement DeepSeek as an OpenAI-compatible chat completion provider inside the existing evidence-bound LLM boundary. Only serialized evidence is sent, and all model output passes through guardrails.

**Tech Stack:** Python, unittest, optional `httpx`, existing `qq_bot/llm_provider.py`, `qq_bot/llm_summarizer.py`.

---

## Scope

This plan does not ask the model to use raw chat history or secrets. It does not store API keys and does not change compliance boundaries.

## Target Files

- Modify `qq_bot/config.py`
- Modify `qq_bot/llm_provider.py`
- Modify `qq_bot/llm_summarizer.py` only if needed for compatibility
- Modify `config/qq_bot.env.example`
- Modify `docs/deployment/qq_bot_deployment.md`
- Add `tests/test_qq_bot_deepseek_provider.py`

## Tasks

### Task 1: Config and factory

- [ ] Add tests that `QQ_BOT_LLM_PROVIDER=deepseek` creates the DeepSeek provider.
- [ ] Add config values `DEEPSEEK_BASE_URL` and DeepSeek API key lookup via `DEEPSEEK_API_KEY`.
- [ ] Keep default LLM disabled.

### Task 2: DeepSeek HTTP provider

- [ ] Add tests with fake HTTP client verifying URL, headers, model, timeout, and evidence-only payload.
- [ ] Implement provider with fail-closed behavior on missing key, HTTP exception, non-2xx, malformed JSON, or empty content.
- [ ] Never include token or raw prompt in audit/log output.

### Task 3: Evidence and guardrail regression

- [ ] Verify provider output still goes through `LlmSummarizer` guardrails.
- [ ] Update env/docs with where the user enters API key.
- [ ] Run focused and full tests.

## Acceptance Criteria

- The user can enable DeepSeek by filling local env only.
- No real API key appears in tracked files.
- No evidence-less LLM answer is allowed.
