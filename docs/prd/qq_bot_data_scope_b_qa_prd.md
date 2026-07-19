# QQ Bot Data Scope And B Q&A Quality PRD

## 1. Document Information

- Product: a-share-lab QQ A-share research Agent
- Version: v0.2
- Scope: Phase 29-31
- Upstream: Phase 01-28 data trust, official QQ transport, hybrid Tencent+mootdx market data, evidence-bound DeepSeek Q&A, daily research loop, and Intraday V2
- Product boundary: research observation and data organization only; no payment, brokerage connection, automatic trading, live order placement, personalized advisory service, or return promise

## 2. Product Decision

This phase uses a dual-price contract:

- The existing unadjusted full-market cache remains the canonical reconciliation and audit table.
- A forward-adjusted view is added for returns, moving averages, RPS, factor calculations, selection, and research Q&A.
- Raw prices are never silently overwritten by adjusted values.
- Every answer and artifact identifies its price basis.

The project will integrate the useful parts of `a-stock-data` now, but not all 28 endpoints. The GitHub project is a Skill containing direct HTTP/TCP recipes, not a versioned Python SDK. Its endpoint code must be absorbed behind local adapters, cache, quality checks, rate limits, and evidence contracts before production use.

## 3. Why Not All Endpoints At Once

The live probe on 2026-06-28 confirmed that Tencent quotes, Eastmoney research reports, Eastmoney margin data, Eastmoney industry data, Sina financial statements, CNINFO announcements, and mootdx finance return usable samples. That is sufficient to integrate five requested research domains now.

The remaining endpoints are deferred because:

1. Eastmoney endpoints share IP-level rate limits and must be serialized; full-market fan-out would create avoidable 403/429 risk.
2. Several endpoints overlap semantically and can disagree on dates, units, names, and adjustment basis.
3. PDF research reports add storage, copyright, parsing, and prompt-size concerns without being necessary for metadata-first Q&A.
4. iwencai requires a separate key and X-Claw headers.
5. Tick trades, dragon-tiger seats, block trades, unlock schedules, and shareholder counts are useful only after the core evidence domains are measurable.

Deferred endpoints may be promoted after five consecutive XSHG sessions meet all of these gates: at least 98% successful scheduled probes, no sustained 403/429 period, documented units and date semantics, cache hit rate at least 80% for repeated Q&A, cached P95 tool latency below 500 ms, cold P95 below 8 seconds, and a fixed-evaluation improvement for a named question class.

## 4. Users And Jobs

- Internal owner: needs trustworthy full-market data, auditable Q&A, and explicit quality state.
- Advanced QQ user: asks by code, short name, former name, sector alias, or vague follow-up and expects an evidence-grounded answer.
- Research group: needs announcements, financials, capital flow, industry context, and report metadata without opening multiple applications.
- Operator: needs source health, cache freshness, latency, LLM usage, and refusal behavior to be measurable.

## 5. Phase 29: Security Master And Adjusted Prices

### 5.1 Security master

Create a versioned local security master containing:

- stable `security_id`;
- current code and exchange;
- current short name and normalized aliases;
- former names and former codes;
- listing date, delisting date, security type, and listing status;
- latest trading status: trading, suspended, delisted, pre-listing, or unknown;
- source, effective date, fetch time, and quality flags.

Baostock `query_stock_basic` is the primary listing-status source because it exposes `ipoDate`, `outDate`, `type`, and `status`. Existing local snapshots contribute name history. A local code-change override schema handles events that do not have a stable public endpoint. Overrides are auditable and never contain credentials.

### 5.2 Suspension and coverage

A listed stock without a valid target-date quote is not automatically treated as a vendor failure. The sync manifest must classify unresolved symbols as known suspension, delisted/not-yet-listed, code transition, or unexplained missing. Only unexplained missing symbols reduce quality without explanation.

No synthetic OHLC row is created for a suspension. The last close may be shown only when explicitly labeled as the previous available close.

### 5.3 Adjustment contract

The raw cache keeps `adjust_flag=unadjusted`. A separate forward-adjusted cache/view uses `adjust_flag=qfq`, records its source and effective date, and is validated for:

- code/date uniqueness;
- OHLC consistency;
- non-positive prices;
- unexplained extreme returns;
- sufficient history;
- agreement with raw close on the latest non-corporate-action date within tolerance.

Factor and selection code reads the QFQ view when coverage is healthy and falls back to raw data with a visible degraded flag otherwise.

## 6. Phase 30: Five Research Data Domains

All domain adapters return one envelope:

- `domain`, `target`, `status`, `records`;
- `source`, `source_url_family`;
- `as_of`, `fetched_at`, `stale`, `cache_hit`;
- `quality_flags`, `reason`, `schema_version`.

### 6.1 Announcement domain

- Primary: CNINFO announcement search with dynamic official `orgId` mapping.
- Cache: per stock, 30-minute TTL during trading days and 6-hour TTL outside market hours.
- Store metadata and links only; do not download every attachment.

### 6.2 Financial domain

- Primary: mootdx 37-field finance snapshot.
- Fallback: Sina balance sheet, income statement, and cash-flow statement.
- Cache: 24 hours; include report period and publication availability.
- Never mix periods silently. Missing fields remain missing.

### 6.3 Capital-flow domain

- Initial endpoints: Eastmoney daily fund flow and margin-trading detail.
- On-demand and hot-watch-pool refresh only; no 5,000-stock per-question fan-out.
- Cache: 15 minutes for intraday flow, 6 hours for daily/margin data.
- Normalize all amounts to yuan and retain source units.

### 6.4 Industry domain

- Primary: Eastmoney industry ranking and per-stock industry/concept membership.
- Existing local board artifacts remain fallback.
- Cache: 5 minutes for ranking, 24 hours for membership.
- Sector aliases map user language to canonical names while preserving the matched alias.

### 6.5 Research-report domain

- Initial endpoint: Eastmoney report metadata, rating, organization, publication date, and forecast EPS fields.
- Cache: 6 hours.
- Do not bulk-download PDFs in this phase.
- iwencai remains disabled until a private key is configured and its added value is measured.

### 6.6 Shared source protection

- All Eastmoney calls share one process-safe serial limiter with at least 1.2 seconds between calls and bounded jitter.
- Requests have timeout, bounded retry, empty-payload detection, circuit breaker, and stale-cache fallback.
- Cached evidence is preferred to repeated external calls.
- Source failures degrade only their domain and do not erase valid stock-price evidence.

## 7. Phase 31: B Q&A Quality

### 7.1 Entity resolution

Resolve:

- six-digit codes and exchange-prefixed codes;
- exact current names;
- normalized ST names and short names such as `茅台`, `宁德`, and `万科`;
- former names and former codes from the security master;
- canonical sector names and configured aliases such as `锂电`, `新能源车`, and `机器人`;
- fuzzy candidates with deterministic confidence.

Low-confidence or ambiguous matches produce a clarification list rather than choosing silently.

### 7.2 Context and planning

- Context is isolated by conversation plus actor, not shared by every member of one QQ group.
- Follow-ups retain resolved entity, focus, prior tool evidence, and timestamp with TTL.
- The planner chooses tools by question facets and a latency budget.
- A broad stock analysis may combine profile, adjusted factors, announcements, financials, capital flow, industry, and report metadata.
- A narrow price question still uses only the realtime quote tool.
- Failed optional tools lower confidence but do not invalidate successful required evidence.

### 7.3 Evidence presentation

Answers contain:

1. resolved target and any alias used;
2. concise conclusion bounded by evidence;
3. numbered evidence list with source, as-of time, and status;
4. factor contributions separated into positive, negative, and missing;
5. data limitations and refusal reason when applicable.

The LLM receives only the sanitized evidence pack. Deterministic source/date/quality metadata is appended outside the LLM so it cannot be omitted.

### 7.4 Continuous evaluation

Create a fixed question set covering:

- exact code/name/short-name/former-name resolution;
- sector aliases and ambiguity;
- follow-up context and context isolation;
- single-tool and multi-tool planning;
- fresh, stale, missing, conflicting, and partial evidence;
- compliance refusal and prompt injection;
- evidence/source/date/factor completeness.

Each run records aggregate metrics only: intent/entity accuracy, tool-plan accuracy, grounded-answer rate, evidence completeness, appropriate refusal rate, over-refusal rate, average/P95 latency, provider fallback rate, input/output tokens, and estimated LLM cost. No raw credentials or private QQ identifiers are stored.

## 8. Data Flow

```mermaid
flowchart TD
    Q["QQ question"] --> R["Entity resolver"]
    R -->|ambiguous| C["Clarification response"]
    R --> P["Facet-aware tool planner"]
    P --> M["Market and adjusted-price tools"]
    P --> D["Five research-domain tools"]
    M --> E["Evidence pack"]
    D --> E
    E --> L["Evidence-bound LLM or deterministic fallback"]
    L --> G["Guardrails and deterministic evidence footer"]
    G --> A["QQ answer"]
    E --> V["Fixed evaluation metrics"]
```

## 9. Failure And Compliance

- External source timeout, empty payload, schema drift, and rate limiting are explicit states.
- Stale cache may be returned only with source and age.
- No evidence means clarification, refusal, or degraded response, never fabrication.
- No answer may contain automatic order instructions, personalized investment advice, guaranteed returns, or broker actions.
- No endpoint, cache, log, evaluation result, or prompt stores tokens, secrets, cookies, or brokerage credentials.

## 10. Rollout And Acceptance

### Phase 29 acceptance

- Listed, suspended, delisted, pre-listing, name-change, and code-change fixtures are classified correctly.
- Raw and QFQ price bases coexist and cannot be confused.
- Sync coverage explains known non-trading securities separately from unexplained missing symbols.
- Selection uses QFQ only when its quality gate passes.

### Phase 30 acceptance

- All five domains pass adapter, normalization, cache, timeout, stale, and source-health tests.
- Live probes return non-empty evidence for a known stock without exposing credentials.
- Eastmoney calls are serialized and protected by a circuit breaker.
- No deferred endpoint is presented as implemented.

### Phase 31 acceptance

- The fixed set covers at least 40 cases and produces a versioned JSON/Markdown report.
- Exact entity accuracy is 100%; alias accuracy is at least 95%; ambiguous cases are never silently resolved.
- Tool-plan accuracy is at least 95%; required evidence source/date/status completeness is 100%.
- Appropriate refusal rate is at least 95% and over-refusal is reported.
- Latency and DeepSeek token/cost metrics are present even when the provider falls back.

## 11. Non-goals

- No bulk ingestion of every `a-stock-data` endpoint.
- No report-PDF corpus or vector database in this phase.
- No automated threshold/strategy mutation from Q&A evaluations.
- No payment, public registration, brokerage integration, automated trading, or live order placement.
