# a-stock-data Research Domains Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Integrate announcement, financial, capital-flow, industry, and research-report evidence through production-safe local adapters derived from the `a-stock-data` Skill.

**Architecture:** A shared research-data gateway normalizes every source into one evidence envelope and fronts it with atomic TTL caches, Eastmoney serialization, retry, circuit breaking, and stale fallback. Domain adapters remain independent so one source failure cannot erase valid evidence from other domains.

**Tech Stack:** Python, urllib/httpx, mootdx, JSON cache, CNINFO, Sina, Eastmoney public APIs, unittest.

---

## Target Files

- Create: `qq_bot/research_data/base.py`
- Create: `qq_bot/research_data/cache.py`
- Create: `qq_bot/research_data/rate_limit.py`
- Create: `qq_bot/research_data/announcements.py`
- Create: `qq_bot/research_data/financials.py`
- Create: `qq_bot/research_data/capital_flow.py`
- Create: `qq_bot/research_data/industry.py`
- Create: `qq_bot/research_data/reports.py`
- Create: `qq_bot/research_data/gateway.py`
- Create: `scripts/qq_bot_research_data_check.py`
- Modify: `qq_bot/config.py`
- Modify: `qq_bot/tools.py`
- Modify: `qq_bot/agent_planner.py`
- Modify: `qq_bot/evidence.py`
- Modify: `config/qq_bot.env.example`
- Test: `tests/test_research_data_gateway.py`
- Test: `tests/test_research_data_domains.py`
- Test: `tests/test_research_data_source_protection.py`

## Tasks

### Task 1: Evidence envelope and cache

- [x] Write failing tests for normalized status, records, source, as-of/fetch time, stale/cache flags, quality flags, schema version, and sanitized errors.
- [x] Implement typed domain responses and atomic JSON cache entries keyed by domain/target/query version.
- [x] Implement fresh-hit, stale-fallback, corrupt-cache quarantine, and size/record limits.
- [x] Verify no secret-like keys can be persisted.

### Task 2: Shared Eastmoney protection

- [x] Write failing tests for process-safe serialization, minimum interval, jitter bounds, timeout, bounded retry, 403/429 circuit opening, cooldown, and half-open recovery.
- [x] Implement one shared requester used by all Eastmoney adapters.
- [x] Expose source-health counters without response bodies or credentials.

### Task 3: Announcement and financial adapters

- [x] Write failing contract tests from representative CNINFO, mootdx finance, and Sina statement fixtures.
- [x] Implement dynamic CNINFO orgId mapping and announcement metadata normalization.
- [x] Implement mootdx finance primary plus Sina three-statement fallback with explicit report periods.
- [x] Add 30-minute/6-hour announcement TTL and 24-hour financial TTL.

### Task 4: Capital-flow, industry, and report adapters

- [x] Write failing tests for yuan normalization, margin dates, fund-flow dates, industry breadth, membership aliases, report organization/rating/EPS fields, and empty payloads.
- [x] Implement on-demand daily fund flow and margin detail; do not add full-market fan-out.
- [x] Implement industry ranking and membership with local-artifact fallback.
- [x] Implement Eastmoney report metadata only; do not download PDFs.

### Task 5: Tool and evidence integration

- [x] Write failing tests for five new read-only tools, optional-tool degradation, source/date propagation, and cache-hit evidence.
- [x] Register domain tools and add planner facets for announcements, financials, capital flow, industry, and reports.
- [x] Add numbered evidence records while preserving the evidence-bound LLM serializer and guardrails.
- [x] Add the live-check CLI and health summary.

## Verification

- [x] Run `python -m unittest tests.test_research_data_gateway tests.test_research_data_domains tests.test_research_data_source_protection -v`.
- [x] Run single-stock live probes for all five domains locally and on Tencent Cloud.
- [x] Confirm repeated probes hit cache and do not repeat Eastmoney requests.
- [x] Run the full suite.

## Acceptance Criteria

- Five requested domains return normalized, dated, source-attributed evidence.
- Eastmoney requests are serialized, cached, retry-bounded, and circuit-broken.
- Deferred endpoints remain explicitly unavailable rather than implied.
- No PDF corpus, payment, broker, automatic trading, or live order placement is introduced.
