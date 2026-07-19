# a-share-lab QQ Agent Daily Operations Hardening PRD

## 1. Document Information

- Product: a-share-lab QQ A-share research Agent
- Version: v0.1
- Scope: Phase 26-28
- Upstream: Phase 01-25 data trust, official QQ transport, evidence-bound DeepSeek Q&A, Intraday V2, Tencent+mootdx hybrid data, and cloud EOD synchronization
- Product boundary: research observation and data organization only; no brokerage connection, automatic trading, live order placement, personalized advisory service, or return promise

## 2. Product Positioning

This phase turns the deployed QQ research Agent from a collection of working capabilities into a dependable daily operating system. It must finish the daily research loop without a Mac remaining online, use a real exchange calendar, and make intraday alerts measurable and correctable through human feedback.

The Agent remains human-in-the-loop. It may automatically collect data, calculate research signals, generate reports, and send evidence-backed notifications. It must never translate those outputs into an order, position change, or brokerage action.

## 3. Current Problems

1. The cloud automatically synchronizes market data at 15:20 and 16:10, but selection, professional-signal calculation, report generation, trust validation, and QQ delivery are not one durable workflow.
2. Existing report scripts contain Mac paths, Telegram behavior, and memory-heavy full-cache reads that are unsuitable for the 2 GB Tencent Cloud host.
3. Weekday checks cannot distinguish exchange holidays, temporary closures, or adjusted workdays.
4. Intraday V2 can detect and push events, but it does not assign stable event IDs, retain polling decisions, measure latency/source switching, estimate missed alerts, or learn from explicit user feedback.
5. Sector-source reliability is weaker than stock quotes and is not isolated in the current quality metrics.

## 4. Goals

### 4.1 Phase 26: Daily Research Loop

- Keep 15:20 as the first EOD market sync and 16:10 as the missing-row recheck.
- Start the research loop after the recheck, with an explicit target trading date.
- Execute, in order: sync validation, freshness reconstruction, selection/professional signals, compact Markdown report generation, strict trust validation, and durable QQ notification enqueue.
- Record every step with status, attempts, start/end time, duration, artifacts, and sanitized error.
- Retry transient failures with bounded attempts and backoff.
- Send one success summary after trust passes, or one failure summary identifying the failed step.
- Make the workflow idempotent by target date and notification key.
- Use chunked/limited history reads so signal calculation fits the cloud memory envelope.

### 4.2 Phase 27: Official Exchange Calendar

- Use the XSHG exchange calendar as the canonical A-share session calendar.
- Support a local, credential-free override file for emergency closures or calendar corrections.
- Correctly handle statutory holidays, weekends, adjusted workdays, and temporary overrides.
- Use one calendar service in EOD target resolution, expected-trade-date trust checks, realtime trading-session checks, and automated workflow decisions.
- Fail closed when the calendar is unavailable: automatic jobs stop and enqueue an operational fault; explicit manually supplied target dates remain possible and auditable.

### 4.3 Phase 28: Intraday Alert Evaluation And Feedback

- Give every emitted alert a stable `event_id`.
- Record each polling cycle: watched items, candidates, emitted/suppressed events, source, fallback, quote time, processing time, and delivery latency.
- Track source failures, empty/stale responses, recoveries, and source switches separately for stock and sector data.
- Support internal commands `预警有用 <event_id>` and `预警无效 <event_id>`.
- Calculate labeled false-positive rate and a replay-based missed-alert estimate.
- Generate bounded threshold recommendations only after minimum sample requirements are met.
- Require an internal user to confirm a recommendation before applying it.
- Keep stock and sector thresholds independent so a weak sector source cannot disable stock monitoring.
- Provide a complete-session replay and deploy continuous live collection for the next trading session.

## 5. Non-goals

- No Level-2 or exchange-authorized tick feed.
- No millisecond latency guarantee.
- No automatic parameter change without internal-user confirmation.
- No self-modifying strategy code.
- No payment, public registration, broker API, automatic order, paper order disguised as a real order, or account credential storage.
- No mandatory RQAlpha/Sequoia full rerun in the cloud daily loop.

## 6. Architecture

```mermaid
flowchart TD
    T1["15:20 Market Sync"] --> CACHE["Full-market Daily Cache"]
    T2["16:10 Gap Recheck"] --> CACHE
    T3["16:20 Daily Research Loop"] --> CAL["XSHG Calendar Gate"]
    CAL --> SYNC["Validate Sync Manifest"]
    SYNC --> FRESH["Rebuild Freshness"]
    FRESH --> SIGNAL["Memory-bounded Selection And Signals"]
    SIGNAL --> REPORT["Compact Markdown Report"]
    REPORT --> TRUST["Strict Three-layer Trust"]
    TRUST --> OUTBOX["Durable QQ Outbox"]
    OUTBOX --> BOT["Official QQ Bot"]

    WATCH["Intraday V2 Polling"] --> METRICS["Decision And Source Metrics"]
    WATCH --> ALERTS["Alert Events With event_id"]
    ALERTS --> BOT
    BOT --> FEEDBACK["Useful / Invalid Feedback"]
    FEEDBACK --> RECOMMEND["Bounded Threshold Recommendation"]
    RECOMMEND --> APPROVE["Internal Manual Approval"]
```

## 7. Daily Pipeline Contract

The run manifest is `outputs/daily_research_loop_status.json` and contains:

- `run_id`, `target_date`, `calendar_status`, `result`;
- step records with `status`, `attempts`, `started_at`, `finished_at`, `duration_seconds`, `artifacts`, and `error`;
- source sync coverage and missing count;
- signal/report data dates;
- strict trust result and `official_push_allowed`;
- outbox notification key and delivery status reference.

Allowed step states are `pending`, `running`, `success`, `failed`, `skipped`, and `blocked`. A rerun resumes from valid artifacts but rechecks trust before enqueueing delivery.

The outbox stores sanitized messages and delivery metadata, never tokens or secrets. Notification keys are unique per target date and kind so retries do not duplicate group messages.

## 8. Report Contract

The cloud loop generates `outputs/a_share_daily_report_<target_date>.md`. It must include:

- target trading date and generation time;
- market-cache coverage and unresolved codes;
- professional-signal/observation summary;
- factor evidence and risk flags available in current artifacts;
- source and data-quality explanation;
- research-only compliance wording.

The report must not be considered ready merely because the file exists. Its embedded/structured data date must match the target date and strict trust must allow formal report delivery.

## 9. Exchange Calendar Contract

The calendar service exposes:

- `is_session(date)`;
- `previous_session(date)` and `latest_completed_session(datetime)`;
- `session_state(datetime)` returning `pre_open`, `open`, `lunch_break`, `closed`, or `non_trading_day`;
- `resolve_automatic_target(datetime)`;
- source/override health metadata.

The implementation uses `exchange_calendars` XSHG and a checked-in example override schema. The real override file remains local if it contains operational notes.

## 10. Intraday Measurement Contract

Metrics are stored as dated JSONL records and summarized daily. Required measures:

- poll count and successful poll ratio;
- stock/sector watched and evaluated counts;
- emitted, suppressed, and fallback event counts;
- average and P95 quote age, processing latency, and delivery latency;
- source failures, stale/empty responses, recovery events, and source switches;
- useful/invalid feedback counts and labeled false-positive rate;
- replay candidate count, sent count, and missed-alert estimate.

Feedback records contain only event ID, label, target type/id, tier, timestamp, and optional bounded reason code. They do not retain raw prompts, QQ credentials, or message bodies.

## 11. Threshold Governance

- Default stock movement and amount-ratio thresholds remain configuration values.
- Sector change and breadth thresholds are independent configuration values.
- A recommendation requires at least 10 labeled alerts for the same detector version.
- One recommendation may change a percentage threshold by at most 0.5 percentage points or a breadth threshold by at most one stock.
- Hard safety bounds prevent excessively noisy or silent settings.
- Applying a recommendation requires an `internal` command and writes an audit record.
- Rollback restores the prior threshold set from versioned local state.

## 12. Failure And Recovery

- Each external/process step has a timeout and bounded retry policy.
- Permanent validation failures are not retried blindly.
- Any failure writes the manifest atomically and enqueues one fault summary.
- A process crash leaves a recoverable `running` step that becomes retryable after a lease timeout.
- Outbox delivery retries independently from report generation.
- A failed sector source degrades sector alerts only; stock alerts continue if their source and trust state are healthy.

## 13. Operations And Security

- systemd runs all jobs as `ubuntu` with `HOME=/home/ubuntu` and a private environment file.
- Logs go to journald; state and JSONL files rotate by date.
- Health checks include calendar health, latest pipeline result, outbox backlog, alert metrics freshness, and official Bot status.
- No secret is written to status, audit, feedback, report, plan, or test fixture files.
- The exposed QQ AppSecret from earlier screenshots must be rotated separately in the QQ platform.

## 14. Acceptance Criteria

### Daily loop

- Tests prove step order, retries, resume/idempotency, trust blocking, duplicate-send prevention, and fault summary creation.
- A controlled cloud run for an explicit completed target date produces current signals, report, trust evidence, and an outbox delivery result without exceeding the host memory limit.
- Timers show 15:20 sync, 16:10 recheck, and 16:20 research loop.

### Calendar

- Tests cover a normal session, weekend, Spring Festival/National Day holiday, adjusted workday, override closure/open, lunch break, and unavailable-library fail-closed behavior.
- EOD sync, strict trust, trading-time checks, and daily loop use the shared calendar service.

### Intraday alerts

- A full 09:30-15:00 session replay (including lunch break) produces a metrics summary with no secret fields.
- Cloud live collection is deployed for the next exchange session and can be inspected through QQ/health commands.
- Feedback, recommendation, manual apply, and rollback are tested end to end.
- Stock alerts continue when the sector source fails.

## 15. Rollout

1. Deploy calendar code in observation mode and compare its next/previous session with current cache dates.
2. Deploy the daily loop with notification delivery in dry-run, then run a completed target date.
3. Enable official outbox delivery after trust and duplicate checks pass.
4. Deploy alert metrics and feedback without changing thresholds.
5. Run a full-session replay, then collect one real exchange session before accepting any threshold recommendation.
