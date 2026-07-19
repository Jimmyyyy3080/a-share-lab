# Theme Catalyst Library Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a local evidence-bound catalyst library so Research Pro can explain "why it moved" without fabricating events.

**Architecture:** Normalize announcements, reports, industry news, capital rotation, earnings expectation, and technical rebound into a single catalyst evidence model. The attribution layer consumes this model and the writer renders concise catalyst summaries.

**Tech Stack:** Python standard library, JSON-friendly local records, existing Research Pro attribution and writer modules, pytest.

## Global Constraints

- Catalysts are evidence, not LLM guesses.
- Missing catalysts must produce an honest no-verified-catalyst line.
- No per-question unbounded web search.
- No copyrighted full article or PDF ingestion in this phase.

---

## Target Files

- Create: `qq_bot/research_pro/catalyst_library.py`
- Modify: `qq_bot/research_pro/attribution.py`
- Modify: `qq_bot/research_pro/evidence_pack.py`
- Modify: `qq_bot/research_pro/writer.py`
- Test: `tests/test_qq_bot_research_pro_catalyst_library.py`
- Test: `tests/test_qq_bot_research_pro_attribution.py`

## Tasks

### Task 1: Define catalyst evidence schema

- [ ] Write failing tests for policy, overseas, industry_news, company_announcement, earnings_expectation, capital_rotation, and technical_rebound records.
- [ ] Implement `normalize_catalyst_records(records: list[dict]) -> list[dict]`.
- [ ] Require date, type, summary/title, source family, evidence status, and confidence.
- [ ] Reject or downgrade records that lack a source or date.

### Task 2: Build catalyst pack from existing domains

- [ ] Write tests for announcement-derived catalysts, report-derived catalysts, capital-rotation catalysts, and technical rebound catalysts.
- [ ] Implement `build_catalyst_pack(pack: dict) -> dict`.
- [ ] Use existing announcements, reports, capital flow, daily technical, and sector context.
- [ ] Never infer policy or overseas catalysts without explicit matching evidence.

### Task 3: Wire attribution to catalyst library

- [ ] Update attribution tests to verify no more mechanical "policy/overseas/news/announcement: none" rows.
- [ ] Modify attribution to prefer normalized catalyst records.
- [ ] Preserve current no-catalyst line when nothing verifies.
- [ ] Keep LLM payload bounded to catalyst summaries, not raw source payloads.

### Task 4: Render catalyst section

- [ ] Add writer tests for multiple verified catalyst types and missing catalyst fallback.
- [ ] Render `【催化归因】` with type, summary, confidence, and related theme when available.
- [ ] Keep `【归因拆解】` as a short interpretation section.

### Task 5: Verification

- [ ] Run `python -m pytest tests/test_qq_bot_research_pro_catalyst_library.py tests/test_qq_bot_research_pro_attribution.py tests/test_qq_bot_research_pro_writer.py -q`.
- [ ] Run `python -m compileall -q qq_bot/research_pro`.

## Acceptance Criteria

- Every catalyst shown in QQ has source/date/confidence.
- Unsupported catalyst categories are not shown as empty mechanical fields.
- The bot can distinguish "event catalyst" from "capital rotation" and "technical rebound".
