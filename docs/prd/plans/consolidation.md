# QQ Stock Bot Completed Plans Consolidation

## Document Info

- Project: a-share-lab QQ 选股机器人
- Source plans: `01-data-trust-plan.md` through `31-b-qa-quality-evaluation-plan.md`
- Current status: Phase 01-31 implemented locally and deployed to Tencent Cloud; official QQ Bot is supervised by systemd
- Product boundary: 研究观察与数据整理，不构成投资建议，不接券商，不做自动交易，不做实盘下单

## 1. Consolidated Product Shape

The QQ bot is now a local-first A-share research automation agent with production-oriented runtime pieces:

1. Data trust foundation gates market-sensitive content.
2. Daily research assistant sends scheduled premarket, midday, close, signal, and full-report pushes.
3. Tool/evidence layer provides read-only local tools and evidence packs.
4. B2 Q&A agent parses structured queries, plans known tools, builds evidence, and summarizes inside evidence boundaries.
5. C2 intraday alert V2 uses realtime adapters, source health, watch-pool snapshots, detectors, aggregation, cooldown, and fallback.
6. Subscription/compliance layer controls tiers, audit metadata, paid-service wording, and high-risk language filtering.
7. Deployment/operations layer adds env examples, service manager templates, and a health check.
8. QQ product commands expose permission, data status, report status, report mode preference, and watch-pool explanations.
9. Live operations layer exposes Intraday V2 alert summaries, realtime source health, last push status, watch-pool trend, dated audit logs, and safe startup.
10. DeepSeek is active in the private cloud runtime behind the evidence-bound LLM boundary; its credential is not stored in tracked files or audit records.
11. Hybrid market data uses Tencent rich quotes first and mootdx for K-lines, order book, failover, and EOD gap filling.
12. Post-close synchronization atomically maintains the full-market daily cache and records an inspectable status manifest.
13. Strict trust separates realtime readiness, daily-cache readiness, and report readiness.
14. Tencent Cloud systemd services run the sole official QQ Bot, two EOD sync timers, and a daily health check.

All layers keep the same hard compliance line: no buy/sell instructions, no personalized advisory service, no profit guarantees, no brokerage integration, and no order placement.

## 2. Completed Plan Summary

### 01-05 Foundation

Completed capability:

- Data trust statuses: `fresh`, `degraded`, `stale`, `failed`.
- Scheduled daily research pushes.
- Rule-based QQ Q&A using local artifacts.
- Lightweight intraday alert monitor.
- Local entitlement tiers: `free_trial`, `basic`, `advanced`, `internal`.
- Audit records without message body, token, secret, or credentials.
- Paid-service disclaimer and research-only compliance wording.

Main implementation areas:

- `qq_bot/data_service.py`
- `qq_bot/response_templates.py`
- `qq_bot/message_handler.py`
- `qq_bot/push_scheduler.py`
- `qq_bot/market_watcher.py`
- `qq_bot/entitlements.py`
- `qq_bot/compliance.py`
- `tests/test_qq_bot_data_trust.py`
- `tests/test_qq_bot_daily_push.py`
- `tests/test_qq_bot_qa_assistant.py`
- `tests/test_qq_bot_intraday_alerts.py`
- `tests/test_qq_bot_entitlements.py`

### 06 Tool and Evidence Layer

Completed capability:

- Added `ToolRegistry`, `LocalTool`, and `ToolResult`.
- Wrapped local read-only data-service calls.
- Built evidence packs with sources, metrics, observations, missing evidence, risks, confidence, and generated time.

Main implementation areas:

- `qq_bot/tools.py`
- `qq_bot/evidence.py`
- `tests/test_qq_bot_tool_evidence.py`

### 07 AI Q&A Agent

Completed capability:

- Added structured query parsing and lightweight follow-up context.
- Added safe tool planning restricted to known tools.
- Added optional evidence-bounded summarizer, disabled by default unless configured.
- Advanced-tier Q&A routes through structured query, tools, evidence, and summary.

Main implementation areas:

- `qq_bot/agent_query.py`
- `qq_bot/agent_planner.py`
- `qq_bot/llm_summarizer.py`
- `qq_bot/message_handler.py`
- `tests/test_qq_bot_ai_qa_agent.py`

### 08 Intraday Alert V2

Completed capability:

- Added realtime adapter boundary.
- Added watch-pool snapshot helpers.
- Added stock movement and sector lift detectors.
- Added alert aggregation, duplicate suppression, caps, and digest behavior.
- Preserved old `check_intraday_alerts()` / `check_rockets()` compatibility.

Main implementation areas:

- `qq_bot/realtime_adapters.py`
- `qq_bot/watch_pool_snapshot.py`
- `qq_bot/alert_detectors.py`
- `qq_bot/alert_aggregator.py`
- `qq_bot/market_watcher.py`
- `tests/test_qq_bot_intraday_v2.py`

### 09 LLM Compliance and Evaluation

Completed capability:

- Added local guardrail fixture suite.
- Added `evaluate_agent_output()` for allow/rewrite/block behavior.
- Blocks prompt injection, fabricated source/date, and strong unsupported claims.
- Rewrites high-risk trading/profit language.
- Added safe guardrail metadata in audit records.

Main implementation areas:

- `qq_bot/agent_guardrails.py`
- `qq_bot/llm_summarizer.py`
- `tests/fixtures/llm_eval_cases.json`
- `tests/test_qq_bot_llm_compliance_eval.py`

### 10 a-stock-data Realtime Adapter

Completed capability:

- Implemented `AStockDataAdapter.quote()` and `AStockDataAdapter.sectors()`.
- Added timeout, retry, empty response, provider exception, trading-time, and stale detection behavior.
- Each normalized quote/sector includes `source`, `latest_quote_time`, and `stale`.
- Tests use fake providers and do not call real network.

Main implementation areas:

- `qq_bot/trading_time.py`
- `qq_bot/realtime_adapters.py`
- `qq_bot/config.py`
- `tests/test_qq_bot_a_stock_data_adapter.py`

### 11 Intraday V2 Runtime and Source Health

Completed capability:

- `QQ_BOT_INTRADAY_V2_ENABLED=true` makes `MarketWatcher.start()` register `intraday_v2_watch`.
- Old lightweight watcher remains the default/fallback path.
- Added `SourceHealthMonitor` with failure, empty, stale, and recovery tracking.
- Source health events flow through alert aggregation and push formatting.

Main implementation areas:

- `qq_bot/source_health.py`
- `qq_bot/market_watcher.py`
- `qq_bot/alert_detectors.py`
- `qq_bot/config.py`
- `tests/test_qq_bot_intraday_v2_runtime_health.py`

### 12 Evidence-Bound LLM Provider

Completed capability:

- Added LLM provider config, default disabled.
- Added disabled provider and OpenAI-compatible provider boundary.
- Added evidence serializer with strict key whitelist and sensitive-key stripping.
- `LlmSummarizer` now supports provider injection while preserving old fake-client compatibility.
- Provider output passes through existing guardrails.

Main implementation areas:

- `qq_bot/llm_provider.py`
- `qq_bot/llm_summarizer.py`
- `qq_bot/config.py`
- `tests/test_qq_bot_llm_provider.py`

### 13 Deployment and Operations

Completed capability:

- Added credential-free env example.
- Added deployment guide.
- Added launchd and systemd service examples.
- Added read-only health check script with JSON and text output.
- Health check covers imports, schedulers, data trust, report availability, entitlement config, audit log, and realtime adapter.

Main implementation areas:

- `config/qq_bot.env.example`
- `docs/deployment/qq_bot_deployment.md`
- `deploy/launchd/com.a-share-lab.qq-bot.plist.example`
- `deploy/systemd/a-share-lab-qq-bot.service.example`
- `scripts/qq_bot_health_check.py`
- `tests/test_qq_bot_health_check.py`

### 14 QQ Product Experience Commands

Completed capability:

- Added QQ commands:
  - `我的权限`
  - `数据状态`
  - `今日报告状态`
  - `报告摘要版`
  - `报告完整版`
  - `解释300390`
  - `为什么进观察池300390`
  - `观察池解释`
- Added local non-sensitive report preference store.
- Daily report push respects per-group summary/full mode.
- Added watch-pool explanation helper with factor/source/missing-evidence/risk fields.
- New commands are entitlement-gated, compliance-filtered, and auditable.

Main implementation areas:

- `qq_bot/preferences.py`
- `qq_bot/message_handler.py`
- `qq_bot/data_service.py`
- `qq_bot/response_templates.py`
- `qq_bot/push_scheduler.py`
- `qq_bot/entitlements.py`
- `tests/test_qq_bot_product_experience.py`

### 15 Intraday V2 Live Runtime

Completed capability:

- V2 alert sends now append sanitized runtime metadata before QQ push.
- Today's alert summary reads local JSONL metadata without storing message bodies, tokens, secrets, or cooldown keys.
- Added QQ command `今日预警摘要`.
- Advanced/internal tiers can read alert summary; basic/free tiers remain gated.

Main implementation areas:

- `qq_bot/runtime_state.py`
- `qq_bot/market_watcher.py`
- `qq_bot/message_handler.py`
- `qq_bot/response_templates.py`
- `qq_bot/entitlements.py`
- `tests/test_qq_bot_intraday_live_v2.py`

### 16 a-stock-data Live Validation

Completed capability:

- Local env now enables `QQ_BOT_REALTIME_SOURCE=a-stock-data`.
- Added `qq_bot/realtime_validation.py`.
- Added `scripts/qq_bot_realtime_check.py` with JSON/text output.
- Health check now reports quote status, sector status, latest quote time, trading-time status, and stale flags.
- Because PyPI has no `a-stock-data` package in this environment, the adapter falls back to the local `github-skills/a-stock-data` documented source strategy: Tencent realtime quote plus Eastmoney sector endpoint.

Verification note:

- Live quote check for `300390` returned `quote_status=ok`, `latest_quote_time=2026-06-26 11:22:33`, `quote_stale=false`, `trading_time=true`.
- Sector endpoint showed intermittent `empty` responses in repeated checks, so sector realtime stability is not fully proven yet.

Main implementation areas:

- `qq_bot/realtime_adapters.py`
- `qq_bot/realtime_validation.py`
- `scripts/qq_bot_realtime_check.py`
- `scripts/qq_bot_health_check.py`
- `config/qq_bot.env`
- `config/qq_bot.env.example`
- `tests/test_qq_bot_realtime_validation.py`
- `tests/test_qq_bot_a_stock_data_adapter.py`

### 17 Deployment Stability

Completed capability:

- Default audit logs are dated under `qq_bot/data/audit/`.
- Explicit `QQ_BOT_AUDIT_LOG_PATH` overrides remain compatible.
- Added safe starter `scripts/start_qq_bot.py`.
- Added local env loader `qq_bot/env_loader.py`.
- Start, health, and realtime-check scripts load `config/qq_bot.env` by default.
- Added launchd/systemd health-check templates.

Main implementation areas:

- `qq_bot/config.py`
- `qq_bot/entitlements.py`
- `qq_bot/env_loader.py`
- `scripts/start_qq_bot.py`
- `scripts/qq_bot_health_check.py`
- `deploy/launchd/com.a-share-lab.qq-bot.plist.example`
- `deploy/launchd/com.a-share-lab.qq-bot-health.plist.example`
- `deploy/systemd/a-share-lab-qq-bot.service.example`
- `deploy/systemd/a-share-lab-qq-bot-health.service.example`
- `deploy/systemd/a-share-lab-qq-bot-health.timer.example`
- `docs/deployment/qq_bot_deployment.md`
- `tests/test_qq_bot_deployment_stability.py`
- `tests/test_qq_bot_env_loader.py`

### 18 QQ Product Experience V2

Completed capability:

- Added QQ commands:
  - `今日预警摘要`
  - `最近一次推送状态`
  - `观察池变化趋势`
  - `数据源健康状态`
- Last push status reads audit metadata only.
- Realtime health uses the same validation helper as health checks.
- Watch-pool trend compares local snapshots when available and degrades clearly when no previous snapshot exists.

Main implementation areas:

- `qq_bot/data_service.py`
- `qq_bot/message_handler.py`
- `qq_bot/response_templates.py`
- `qq_bot/entitlements.py`
- `tests/test_qq_bot_product_experience_v2.py`

### 19 DeepSeek LLM Provider

Completed capability:

- Added `DeepSeekLlmProvider`.
- `QQ_BOT_LLM_PROVIDER=deepseek` creates the provider.
- Provider reads `DEEPSEEK_API_KEY` from local environment only.
- Request body uses serialized evidence only, with sensitive keys stripped.
- Missing API key, HTTP failure, malformed JSON, or empty model output fails closed and falls back through the existing summarizer path.

Main implementation areas:

- `qq_bot/config.py`
- `qq_bot/llm_provider.py`
- `config/qq_bot.env`
- `config/qq_bot.env.example`
- `docs/deployment/qq_bot_deployment.md`
- `tests/test_qq_bot_deepseek_provider.py`

### 20 Local Group Startup

Completed capability:

- Created local entitlement config with group `1017570665` as `internal`.
- Verified `internal` group has daily report, deep Q&A, and intraday alert permissions.
- Debug startup works for group `1017570665`.
- Non-debug `--once` service registration works, but production QQ send/listen requires NapCat to be running.

Main implementation areas:

- `config/qq_bot_entitlements.json`
- `scripts/start_qq_bot.py`
- `docs/deployment/qq_bot_deployment.md`
- `tests/test_qq_bot_local_group_startup.py`

## 3. Tier and Feature Matrix

| Tier | Intended use | Allowed feature shape |
| --- | --- | --- |
| `free_trial` | Help and limited trial surface | Help, compliance, market summary, permission status, data status, limited report status |
| `basic` | Daily report subscription | Free trial features plus daily pushes and report mode preference |
| `advanced` | Research assistant subscription | Basic features plus Q&A, deep analysis, watch-pool explanations, and intraday alert entitlement |
| `internal` | Self-use owner / trusted groups | All features |

The current implementation is entitlement-only. It does not include payment processing, public registration, or account management.

## 4. Evidence and Agent Contract

QQ advanced Q&A follows this flow:

1. Parse user text into a structured query.
2. Plan known local tools only.
3. Run local read-only tools.
4. Build an evidence pack.
5. Summarize deterministically or through an optional provider receiving only serialized evidence.
6. Run compliance and evidence guardrails before returning.

If evidence is missing, stale, failed, or fabricated, the bot degrades or refuses instead of inventing a conclusion.

## 5. Audit and Compliance Contract

Audit records may include:

- `timestamp`
- `target_type`
- `target_id`
- `feature_name`
- `tier`
- `data_status`
- `send_result`
- `guardrail_action`
- `guardrail_reasons`

Audit records must not include:

- message body
- raw user prompt
- raw LLM output
- API keys
- broker credentials

Runtime alert records may include sanitized event metadata only: event type, target, severity, source, data status, reason, timestamp, and evidence count.

## 6. Historical Local Startup Evidence

This 2026-06-26 local snapshot is retained for traceability and is superseded by the Tencent Cloud evidence in Section 10:

- `python scripts/start_qq_bot.py --group 1017570665 --debug --once` started/stopped services in debug mode.
- `python scripts/start_qq_bot.py --group 1017570665 --once` registered services in non-debug once mode.
- `python scripts/qq_bot_realtime_check.py --json --code 300390` reached the live quote and sector sources, returning healthy non-stale realtime status.
- `python scripts/qq_bot_health_check.py --text` reported healthy imports, schedulers, data trust, entitlements, audit log, and realtime adapter; it remains degraded overall only because today's report file is missing.
- Local socket probe showed NapCat endpoints `127.0.0.1:10800` and `127.0.0.1:10801` were not running, so production QQ sending/listening was not proven in this environment.

## 7. Verification Snapshot

Latest local verification:

```text
python -m unittest discover -s tests -v
Ran 263 tests in 24.418s
OK
```

Realtime live validation sample:

```json
{
  "latest_quote_time": "2026-06-26 11:39:39",
  "quote_stale": false,
  "quote_status": "ok",
  "reason": "",
  "sample_codes": ["300390"],
  "sector_stale": false,
  "sector_status": "ok",
  "source": "a-stock-data",
  "status": "healthy",
  "trading_time": false
}
```

Repeated realtime checks:

- Quote source stayed `ok` and non-stale across repeated checks.
- Sector source returned `ok` and non-stale in the latest repeated checks through the Eastmoney push2delay fallback used by the local `a-stock-data` adapter strategy.

Health check:

```text
python scripts/qq_bot_health_check.py --text
QQ Bot Health: degraded
```

The local `--no-env-file` health check is degraded only because the realtime source defaults to disabled. The deployed Tencent Cloud health check is `healthy`, including calendar, daily loop, report, outbox, realtime adapter, entitlements, audit log, and service registration.

## 8. Current Implementation Boundaries

Implemented:

- Local-first QQ research assistant.
- Data trust gate.
- Scheduled daily research pushes.
- Tool/evidence layer.
- Evidence-grounded advanced Q&A agent path.
- Active evidence-bound DeepSeek provider with guardrails and deterministic source metadata.
- `a-stock-data` realtime adapter boundary and normalization.
- Intraday V2 runtime switch, source health, fallback, and recovery events.
- Deployment guide, env example, service templates, and health check.
- QQ product commands and local report preferences.
- QQ product V2 commands for alert summary, last push status, watch-pool trend, and realtime source health.
- DeepSeek provider active in the private cloud runtime behind the evidence-bound LLM boundary.
- Dated audit logs and safe startup script.
- Local group `1017570665` as `internal`.
- Local entitlement gates.
- Paid-service compliance wording.
- Audit metadata records.
- Auditable security master with listing status, former identities, and ambiguity-safe lookup.
- Separate QFQ calculation store and explicit unadjusted fallback.
- Cached announcement, financial, capital-flow, industry, and report-metadata tools derived from `a-stock-data`.
- Actor-isolated entity-aware Q&A with numbered evidence, factor contributions, and fixed evaluation.

Not implemented:

- Real payment processing.
- Public user registration.
- Real brokerage integration.
- Automated trading.
- Real order placement.
- Real credential storage in tracked files.
- A completed real-session alert-quality sample after the 2026-06-27 deployment; live collection begins on the next XSHG session.
- Guaranteed 100% EOD coverage for suspended, delisted, or vendor-missing symbols.
- Full-market QFQ production coverage; the current local QFQ artifact is a protected 20-stock sample only.
- Deferred `a-stock-data` endpoints such as PDF corpora, iwencai semantic search, and broad full-market fan-out.

## 9. Recommended Next Steps

1. Observe the next automatic 15:20 and 16:10 EOD sync runs and review `market_sync_status.json`.
2. Exercise quote, order-book and sector commands throughout a full trading session and review source-health recovery behavior.
3. Generate the formal daily report before its scheduled push; strict trust intentionally blocks missing or old report artifacts.
4. Review paid-service copy with a compliance-aware human before any broader commercialization.

## 10. Phase 21-25 Hybrid Market Runtime

### Architecture

The production path is now:

1. Explicit realtime QQ questions enter the structured-query planner.
2. Read-only tools query `HybridMarketDataService`.
3. Tencent supplies rich quote fields; mootdx supplies K-lines, order-book depth and missing-row fallback.
4. Evidence packs carry source, quote/fetch time, market session, stale state and fallback state.
5. DeepSeek receives only sanitized evidence; deterministic metadata is appended after LLM output so source/time/quality cannot be omitted.
6. After close, `sync_market_eod.py` validates and atomically merges the target date into the physical cache.
7. Strict trust reconciles the physical cache, sync manifest and downstream artifact dates before allowing reports or alerts.

### Main Files

- `qq_bot/market_data_clients.py`, `qq_bot/hybrid_market_data.py`, `qq_bot/market_sync.py`, `qq_bot/data_trust.py`
- `qq_bot/tools.py`, `qq_bot/evidence.py`, `qq_bot/llm_summarizer.py`, `qq_bot/message_handler.py`
- `scripts/sync_market_eod.py`, `scripts/check_data_freshness.py`, `scripts/qq_bot_health_check.py`
- `deploy/systemd/a-share-lab-market-sync*.example`, `deploy/systemd/a-share-lab-qq-bot-health*.example`

### Runtime Evidence

- Target trade date: 2026-06-26.
- Canonical universe: 5,175; final rows: 5,172; coverage: 99.94%; duplicates: 0.
- Tencent rows: 5,158; mootdx fills: 14; unresolved codes: `600421`, `600599`, `688287`.
- Physical cache: 5,333,568 rows; daily-cache trust and report-artifact trust both aligned to 2026-06-26.
- Sample `300390`: source `a-stock-data/tencent`, quote time 2026-06-26 16:14:39; mootdx bars and five-level depth also passed live probes.
- Official QQ Bot is active on Tencent Cloud; local duplicate process check was empty.
- systemd schedules market sync at 15:20, recheck at 16:10, and daily health at 08:10.
- Full regression: 152 tests passed.

### Limitations And Boundary

Weekend realtime answers correctly say the market is closed and may show the latest trading-day quote with `stale=false`; that means the quote is the expected latest close, not that the market is currently trading. The three unresolved symbols remain visible instead of being fabricated. The cloud health status can be `degraded` when the current daily report file has not yet been generated even while realtime, cache, sync, audit and Bot services are healthy.

This phase adds no payment, brokerage connection, automated trading, real order placement, or tracked credential storage. Every final action remains manual and outside the Bot.

## 11. Phase 26 Daily Research Loop

Completed capability:

- Preserved the 15:20 market sync and 16:10 gap recheck, then added a 16:20 systemd daily research loop.
- Added an atomic, resumable manifest covering sync validation, freshness, selection, professional signals, report generation, and strict trust.
- Added bounded retries, same-date idempotency, sanitized fault summaries, and a durable official QQ outbox.
- Limited signal loaders to the latest 260 trading dates so the workflow fits the 2 GB cloud host.
- Added trading-day gating to scheduled daily pushes, preventing weekend and exchange-holiday sends.

Cloud evidence on 2026-06-27:

- Target date resolved to 2026-06-26.
- Selection and professional signals completed from the 5.33 million-row physical cache.
- `a_share_daily_report_2026-06-26.md` was generated and passed strict trust.
- A failed first run stopped at the missing report script, persisted state, and delivered one fault summary.
- After the missing deployment artifact was supplied, resume skipped four valid steps, completed report/trust in 11 seconds, and delivered one deduplicated success report through the official Bot.
- Final outbox backlog was zero and cloud health was `healthy`.

Main implementation areas:

- `qq_bot/daily_pipeline.py`, `qq_bot/outbox.py`, `qq_bot/push_scheduler.py`, `qq_bot/official_bot.py`
- `scripts/run_daily_research_loop.py`, `scripts/professional_signal_engine.py`, `scripts/cache_based_candidate_scanner.py`
- `deploy/systemd/a-share-lab-daily-research-loop.*.example`

## 12. Phase 27 Official Exchange Calendar

Completed capability:

- Added one fail-closed `exchange_calendars/XSHG` service with optional local closure/open overrides.
- Replaced weekday assumptions in EOD target resolution, strict trust, realtime session state, MarketWatcher, daily health, and scheduled push entry points.
- Added previous/latest completed session handling and explicit pre-open/open/lunch/closed/non-trading states.
- Weekend health now checks the most recent completed session report instead of demanding a Saturday report.

Verification evidence:

- 2026-02-17 is recognized as Spring Festival closure.
- 2026-06-26 is recognized as a trading session.
- 2026-06-27 is recognized as a non-trading Saturday.
- Calendar unavailability blocks automatic workflows and remains visible in health/status metadata.

## 13. Phase 28 Intraday Alert Evaluation And Feedback

Completed capability:

- Added stable alert `event_id` values, dated poll/alert JSONL records, latency and quote-age metrics, and stock/sector source-switch counts.
- Isolated stock and sector health channels even when both use the `a-stock-data` adapter.
- Exposed the actual fallback source, including `a-stock-data/tencent`, `a-stock-data/eastmoney-sector`, and local sector cache.
- Added internal-only useful/invalid feedback, evaluation status, bounded threshold recommendations, manual apply, and rollback.
- Enforced advanced/internal entitlement checks on official intraday delivery.
- Added a deterministic 242-minute complete-session replay and deployed continuous V2 collection on Tencent Cloud.

Operational boundary:

- The 2026-06-26 replay validates full-session coverage and persistence, not future live accuracy.
- The next real XSHG session will accumulate live false-positive, latency, source-failure, and switch metrics automatically.
- No threshold recommendation is accepted before at least 10 relevant labels and internal manual approval.

## 14. Final Cloud Runtime

Active systemd schedule:

- 08:10 daily health check.
- 15:20 first EOD market sync.
- 16:10 missing-row recheck.
- 16:20 selection, signals, report, trust, and official outbox delivery.

The official QQ Bot runs Q&A, scheduled reports, outbox delivery, and Intraday V2 in one supervised process. Realtime validation is healthy through `a-stock-data/tencent`; sector data uses an independently monitored fallback chain. The deployment helper no longer uses `rsync --delete`, and the requirements pin `httpx` to the range compatible with `mootdx`.

Final local regression: `python -m unittest discover -s tests -v` ran 263 tests in 24.418 seconds with `OK`.

This remains a research-automation Agent. It does not connect to a broker, place orders, automate final menu actions, promise returns, process payments, or store secrets in tracked files.

## 15. Phase 29 Security Master And Adjusted Prices

Completed capability:

- Added immutable `security_id`, current code/name, former names/codes, listing/trading status, source time, and quality flags.
- Added ambiguity-safe stock resolution and strict code-change override validation.
- Added atomic Baostock security-master refresh with offline, dry-run, bounded retry, coverage-collapse protection, and prior-snapshot preservation.
- Market EOD sync now separates suspension, listing/delisting, code-transition, and unexplained gaps; it never fabricates OHLC rows for suspended symbols.
- Kept `full_market_recent_price_cache.csv` as canonical unadjusted audit data.
- Added a separate Baostock `adjustflag=2` QFQ store for returns, MA, RPS, factors, selection, and research Q&A.
- Professional signals and candidate scanning now use a validated price-basis router and expose explicit unadjusted degradation.

Local evidence on 2026-06-28:

- Security master refresh: 5,535 records, 5,205 currently listed, source coverage 100%, ambiguous aliases 0.
- QFQ live sample: 20 stocks, 100 rows over five sessions through 2026-06-26, duplicate/invalid-OHLC/extreme-return counts all 0.
- Sample manifest is `sample_success`; full-market coverage is 0.3842%, so production factors correctly remain on explicit unadjusted fallback.

Main files:

- `qq_bot/security_master.py`, `qq_bot/adjusted_prices.py`, `qq_bot/market_sync.py`, `qq_bot/data_trust.py`
- `scripts/sync_security_master.py`, `scripts/sync_adjusted_prices.py`
- `config/security_code_changes.example.json`

## 16. Phase 30 a-stock-data Research Domains

Completed capability:

- Added one normalized evidence envelope with source, as-of/fetch time, stale/cache flags, quality flags, schema version, and sanitized error metadata.
- Added atomic TTL cache with fresh hit, bounded stale fallback, corrupt-cache quarantine, record/size limits, and sensitive-key rejection.
- Added one process-safe Eastmoney requester with serialization, minimum interval plus jitter, timeout, bounded retries, 403/429 circuit breaking, cooldown, and half-open recovery.
- Added five read-only domains: CNINFO announcements, mootdx finance with Sina fallback, Eastmoney daily fund flow plus margin, industry ranking plus stock membership, and Eastmoney report metadata.
- Report PDFs are intentionally not downloaded. Full-market research-domain fan-out is intentionally disabled.
- Added five agent tools and `scripts/qq_bot_research_data_check.py`.

Live probe for `300390` on 2026-06-28:

- Announcements: 30 CNINFO metadata records, as-of 2026-06-22.
- Financials: one mootdx snapshot, report period inferred as 2026-03-31 from the 2026-04-24 update date and explicitly flagged.
- Capital flow: 150 fund-flow/margin records, as-of 2026-06-26, units normalized to yuan.
- Industry: 101 ranking/membership records, as-of fetch date 2026-06-28.
- Reports: five metadata-only records, as-of 2026-06-06; PDF download disabled.
- Repeated probe hit cache for all five domains without increasing Eastmoney request count. Source health ended closed with seven successes, zero failures, and zero rate limits.
- Tencent Cloud repeated the same five-domain probe successfully: all five second calls were cache hits, Eastmoney request count stayed at five, and the circuit remained closed.

Remaining `a-stock-data` endpoints are promoted only after five XSHG sessions with at least 98% probe success, no sustained 403/429, documented units/date semantics, repeated-query cache hit at least 80%, cached P95 below 500 ms, cold P95 below 8 seconds, and a named evaluation improvement.

## 17. Phase 31 B Q&A Quality And Evaluation

Completed capability:

- Added deterministic stock/sector resolution for code variants, exact names, ST normalization, short names, former names/codes, sector aliases, bounded typos, unknowns, and ambiguities.
- Low-confidence or ambiguous entities return clarification candidates and are never silently selected.
- Conversation context is isolated by target plus a non-reversible actor digest; raw official openids are not retained.
- Follow-ups support announcements, financials, capital flow, industry, reports, and comparison with another resolved stock.
- Tool plans separate required/optional tools, cap external domains at three by default, and enforce a total execution budget up to 20 seconds.
- Both deterministic and LLM replies disclose the resolved target, numbered source/date/status/cache evidence, positive/negative/missing factors, conflicts, and the fixed research-only boundary.
- DeepSeek usage captures numeric token totals only and excludes prompts, raw answers, keys, and QQ identifiers.
- Added a versioned 46-case evaluation fixture and deterministic/live-LLM report CLI.
- Natural-language catalyst questions such as `多氟多为什么涨停` now resolve the stock and combine realtime quote, technical factors, announcements, capital flow, and industry evidence before LLM summarization.

Evaluation evidence on 2026-06-28:

- Deterministic fixed set: 46/46 passed.
- Exact entity accuracy 100%; alias entity accuracy 100%; tool-plan accuracy 100%.
- Appropriate refusal 100%; over-refusal 0%; evidence completeness 100%.
- Five-case live DeepSeek run: 717 input tokens, 543 output tokens, 1,260 total, zero provider fallbacks, estimated cost 0.00079089 in configured cost units.
- Full regression after all phases: 263 tests passed.
- Tencent Cloud deterministic evaluation also passed 46/46 with no regressions.
- Cloud handler smoke for `天华新能财报` passed advanced entitlement, used `mootdx_finance`, and returned numbered evidence plus the fixed research boundary without sending a QQ message.

Cloud runtime correction on 2026-06-28:

- The previous official Bot process was an orphaned PID-1 child while the old `qq-bot.service` still pointed at the NapCat-era entry point.
- The service template now uses `/etc/qq-official-bot.env` and `python -u -m qq_bot.official_bot`.
- The canonical unit runs as the non-root `ubuntu` user and waits for `network-online.target`.
- A second legacy `qq-official-bot.service` was identified as the duplicate official gateway session and disabled after the canonical unit was verified active.
- Final service state was one `qq-bot.service` process, `active`, `enabled`, and `NRestarts=0`; botpy login, WebSocket authentication, heartbeat, scheduled pushes, and the intraday watcher all started successfully.
- No credential values were printed, copied into tracked files, or moved out of the existing root-owned mode-600 environment file.

The final action remains human-only. These phases add no payment, broker connection, automated trading, real order placement, or tracked credential storage.

## 18. Sector Move Reason Analysis

Completed capability:

- Stock/sector dual resolution is active for movement questions. Ambiguous names require clarification before any market-data or LLM call; an explicit `板块` or `股票` marker resolves the intended class.
- Exact canonical sector names outrank only low-confidence fuzzy stock candidates, so questions such as `半导体为什么上涨` go directly to sector analysis. True alias collisions such as `光伏` still require clarification.
- Movement clarification state is isolated by group and actor. A follow-up full sector name, stock name, six-digit code, or explicit form such as `板块光伏` resumes the original movement question; the QQ prompt reminds users to @mention the official Bot again.
- Realtime sector evidence includes source, market quote time, change percentage, rising/falling breadth, and leaders. Degraded, stale, failed, empty, and unknown upstream states remain explicit.
- Public market news is written to a whitelist-only structured cache. Current matching news is labelled only as a candidate catalyst; stale matching news is historical context and missing news is reported as unconfirmed rather than invented.
- DeepSeek receives only the sanitized evidence pack. Its answer still passes source/date/trading-language guardrails and the deterministic fact/catalyst footer.
- The official QQ route retains subscription gates and `send=False` testability. No raw openid, prompt, raw LLM answer, token, secret, or credential is written to evaluation output.

Measured evidence on 2026-06-30:

- Local structured cache for 2026-06-29: 6 public items from `eastmoney_fast_news`; no credential keys detected.
- Deterministic evaluation: 51/51 passed with 100% intent, exact entity, alias entity, tool-plan, appropriate-refusal, and evidence-completeness rates; over-refusal was 0%.
- Full local regression: `Ran 340 tests in 62.577s`, result `OK`.
- Tencent Cloud deterministic evaluation: 51/51 passed with no regression threshold failures.
- One-case live DeepSeek smoke: 141 prompt tokens, 65 completion tokens, 206 total, zero provider fallbacks.
- Cloud no-send routing: `今天医药为什么上涨` and `光伏板块为什么拉升` used `sector_move_reason`; `光伏为什么上涨` returned `ambiguous_entity`; `天赐材料为什么上涨` remained `stock_deep_analysis`. All four were allowed by the configured advanced tier and all reported `sent=false`.
- Cloud official Bot: one `ubuntu` process, service `active` and `enabled`, `NRestarts=0`.

Safety boundary:

- No unrestricted web search, paid-news redistribution, payment processing, brokerage connection, automated trading, or real order placement was added.
- The bot only organizes research evidence. Every final market action remains manual.

## 19. QQ Evidence-Bound Research Agent V2

Completed plans:

1. Trust and snapshots: canonical `verified/degraded/stale/unavailable` states, atomic local snapshots, sensitive-key rejection, and explicit source/as-of/freshness metadata.
2. Market evidence tools: deterministic 1/3/5/10-day flow windows, sector breadth, market sentiment, sector flow, northbound, Dragon-Tiger List, and strong-stock domains.
3. Bounded orchestration: DeepSeek receives only sanitized evidence, may run at most two rounds and eight allowlisted tools, and every structured claim passes deterministic verification. Safe memory stores watchlists, themes, preferences, and bounded research summaries only.
4. QQ briefing presentation: unified sector anomaly, multi-sector scan, midday review, theme query, and close review renderers. Official QQ replies split safely with unique `msg_seq` values.
5. Rollout and operations: 67-case deterministic evaluation, V2 audit/health checks, `off/shadow/canary/on` rollout modes, and a read-only cleanup manifest.

Verification: `docs/operations/qq_research_agent_v2_verification.md`.

Final evidence:

- Full repository regression: 402/402 passed.
- Deterministic V2 evaluation: 67/67 passed with all tracked rates at 100%.
- Live read-only `300390` quote: `a-stock-data/tencent`, quote time 2026-07-01 16:14:06, stock status `ok`.
- Announcements, financials, capital flow, industry, reports, northbound, and strong-stock probes returned `ok`; sector-flow and Dragon-Tiger probes returned explicit safe empty results for the supplied target/date semantics.
- No new cleanup deletion was performed because no candidate met the full reference and replacement evidence threshold.

Runtime note: DeepSeek JSON Output passed a real no-send smoke. The private local rollout is now `on`; the official Bot must be restarted, and any cloud environment must be updated separately, before users see V2.

This phase adds no payment, broker connection, automated trading, or live order placement. Every final market action remains manual.

## 21. Trustworthy EOD Completion And Cloud Restart

Completed capability:

- The EOD synchronizer now reuses only validated rows already present for the exact target session after Tencent and mootdx attempts. Wrong-date, invalid-OHLC, negative-volume, or source-less rows remain rejected.
- Zero-volume and zero-amount quotes with missing OHLC are classified as no-trade observations. Delisted and code-transition classifications retain higher priority.
- Daily-pipeline subprocesses receive the project root through `PYTHONPATH`, so selection and signal scripts import the shared `qq_bot` package consistently under local shells and systemd.
- The canonical cloud Bot unit uses fixed Ubuntu deployment paths and the external root-owned environment file.

Operational evidence on 2026-07-03:

- Local and Tencent Cloud `2026-07-02` coverage: 5,169/5,169 eligible symbols, 100%, zero unexplained gaps.
- Explained gaps: five delisted symbols and one no-trade symbol (`688072`).
- Local and cloud daily research loops completed selection, professional signals, compact report generation, and trust verification with zero delivery notifications.
- Repository regression: 437/437 passed.
- Cloud official Bot build `0235df24`: active, enabled, one process, `NRestarts=0`, Research V2 on, DeepSeek enabled, realtime source `a-stock-data`, intraday V2 on.
- No-send cloud Q&A for `浪潮信息现在多少钱` and `分析浪潮信息` resolved correctly, included realtime price/amount evidence, and did not return the help fallback.
- Active timers: 15:20 market sync, 16:10 recheck, 16:20 daily research loop, and 08:10 health check.

The remaining degraded health items are non-blocking: the trusted-snapshot store has no persisted snapshot yet, and the sector realtime endpoint reports a lag while stock realtime quotes remain available. No payment, broker connection, automated trading, or live order placement was added.

## 20. QQ Realtime QA And Two-Layer Rocket Alerts

Completed capability:

- Name-based realtime questions resolve through the security master, including `浪潮信息现在多少钱` and `浪潮信息实时股价`; ambiguity remains a clarification instead of a guess.
- Plain stock analysis uses data trust, realtime quote, a local profile/factor snapshot, announcements, financials, capital flow, industry, and report evidence within the eight-tool bound.
- V2 keeps verified realtime facts when historical or optional research domains are unavailable and labels each missing domain instead of blocking the whole answer.
- Realtime quote amounts have canonical yuan and 100-million-yuan fields; missing amounts remain missing and are never rendered as zero.
- Rocket detection uses rolling 1/3/5-minute price movement, one-minute amount increments, amount burst, and five-minute breakout. Daily percentage change is display-only.
- Full-market discovery runs every 60 seconds in 100-200-code batches; watch-pool and promoted candidates receive 10-second confirmation. Candidates expire after 15 minutes.
- Repeat alerts require a 10-minute cooldown, another 0.8% price advance, and renewed amount confirmation.
- `版本状态` exposes only a sanitized build, startup time, V2 rollout, LLM provider state, realtime source, and intraday V2 switch.
- V2 realtime replies use deterministic evidence rendering, so verified price, amount, quote time, source, and stale state survive even when the reasoner returns no prose.
- DeepSeek claim aliases are normalized before deterministic verification. A 20-second provider timeout is configured, with the same readable partial-research renderer as fallback.

Final local evidence on 2026-07-02:

- Full repository regression: 433/433 passed.
- Deterministic QA evaluation: 71/71 passed with zero over-refusal and no regressions.
- Live read-only `000977` quote: 63.79 yuan, 47.06 hundred-million yuan turnover, `a-stock-data/tencent`, quote time 2026-07-02 16:14:12, stock quote `ok` and `stale=false`.
- No-send QQ smoke resolved `浪潮信息现在多少钱` to `realtime_quote` and returned the verified price/amount. `分析浪潮信息` retained realtime evidence and evidence-checked DeepSeek interpretation.

Operational boundary:

- The old local candidate watcher remains available only as a source-failure fallback.
- Cloud code, private environment settings, and the official Bot process must be updated and restarted before QQ users see this version.
- No payment, broker connection, automated trading, or live order placement was added. All final menu and market actions remain manual.

## 22. Phase 32 Recent Daily Coverage Repair

Completed capability:

- Added one trusted coverage contract separating the file's maximum date from the latest report-safe trading date.
- Classified suspensions, delistings, listing windows, code transitions, duplicates, and unexplained gaps without fabricating OHLC rows.
- Added a backup-first repair command with dry-run, bounded target dates, validation, and before/after status artifacts.
- Health checks, Q&A, daily reports, morning briefings, and close reviews now consume the trusted effective date.

Verified state on 2026-07-11:

- Latest trusted daily date: 2026-07-10.
- Full-market cache coverage: 5,157 symbols and not stale.
- The independent full-market cache is explicitly distinguished from the incomplete Sequoia-X database.

## 23. Phase 33 Intraday Historical And Realtime Evidence

Completed capability:

- Stock research now combines a confirmed historical daily basis with a temporary intraday overlay.
- The daily basis exposes recent returns, trend, moving averages, drawdown, and other cache-backed factors using the trusted date from Phase 32.
- The intraday overlay exposes price, change, amount, quote time, short-window movement, source, and stale state; realtime failure degrades only this layer.
- DeepSeek receives the two layers as bounded evidence and cannot convert temporary intraday observations into confirmed historical facts.
- QQ copy describes specific missing domains and hides backend fields such as cache keys and sync-state names.

## 24. Phase 34 Limit-Up Sentiment Layer

Completed capability:

- Added normalized limit-up, open-board, limit-down, yesterday-limit-up, and limit-up-reason evidence.
- Added source protection, per-domain cache behavior, stale fallback, schema-drift detection, and isolated degradation.
- Computes limit-up/open-board/limit-down counts, open-board rate, yesterday-limit-up promotion rate, leading themes, leaders, and board quality.
- Integrated the layer into close review, intraday scan, sector movement analysis, and broad stock research without unrestricted full-market fan-out per question.

Live read-only evidence for 2026-07-10 contained 261 records: 92 limit-up, 91 open-board, 4 limit-down, and 74 yesterday-limit-up records. The computed promotion rate was 13.51%; no 403/429 was observed in that probe.

## 25. Phase 35 Market Heat, Interaction, And Concept Mapping

Completed capability:

- Added Eastmoney popularity rank as attention evidence, CNINFO interaction records with personal-data redaction, and stock-to-concept mapping with a local fallback.
- Added `market_heat`, `investor_interaction`, and `concept_hit` tools to broad stock analysis, theme queries, sector movement analysis, and intraday scans.
- Attribution now distinguishes event catalysts, attention, capital rotation, and technical rebound. Popularity is never treated as proof of price causality.
- The normalized heat schema is provider-neutral, but only the Eastmoney popularity adapter is currently connected; Tonghuashun is not claimed as active.

The 2026-07-11 forced probe for `000977` returned 50 fresh CNINFO interaction records and 49 fresh concept-hit records. The popularity endpoint used an explicit stale-cache fallback, so current heat must be treated as degraded until a fresh probe succeeds.

## 26. Phase 36 Evidence-Bound DeepSeek Research Template

Completed capability:

- Expanded the research answer contract to conclusion, confirmed facts, cross-section comparison, capital migration, scenarios, triggers, failure signals, watch points, and data gaps.
- DeepSeek receives a compact, balanced evidence pack only. Large tools are sampled by evidence type so one domain cannot crowd out every other domain.
- The senior-market prompt asks for concrete research language without trading instructions, raw backend fields, raw JSON, or unsupported causal claims.
- Claim verification blocks unsupported numbers, policy/overseas catalysts, contradictory realtime or fund-flow gaps, and high-risk trading language.
- If model scenarios contain unsupported thresholds, they are removed. When comparison and failure evidence are sufficient, the QQ renderer can still provide qualitative A/B/C paths without inventing prices or probabilities.

Final verification on 2026-07-11:

- Phase 36 targeted suite: 24 passed.
- Phase 32-35 cross-stage suite: 76 passed and 10 subtests passed.
- Deterministic Q&A evaluation: 71/71 passed; all tracked accuracy, evidence, and V2 safety rates were 100%, with zero over-refusal.
- Root project regression: 474 passed and 118 subtests passed.
- Root `pytest` discovery is now scoped to this project's `tests/`, so nested Sequoia-X, akquant, and rqalpha development suites do not pollute QQ Bot regression.

## 27. Workspace Hygiene

- Removed 19,518 untracked, reproducible 5/15/30/60-minute web K-line JSON files and two unreferenced generated web research-report artifacts.
- `web/assets/kline/` fell from about 12 GB to 849 MB, releasing roughly 11 GB.
- Stopped the legacy web intraday backfill process and removed only its `A_SHARE_INTRADAY_BATCH` ten-minute cron block so the deleted files are not regenerated.
- Preserved all tracked web samples, `outputs/` daily/intraday/selection/report caches, Sequoia-X, akquant, rqalpha, QQ runtime data, and user code.

Phases 32-36 remain research-only. They add no payment processing, broker connection, automated trading, live order placement, or automatic final action. All market decisions and actions remain manual.

## 28. Strict Data Trust Repair

Completed capability:

- Added an atomic per-trading-day trust ledger. A daily partition is published only when every missing symbol is explained and the eligible universe reaches 100% coverage.
- Recent-session repair now audits missing ledger records as well as physically small partitions, so a large but never-verified date is not silently trusted.
- Historical repair uses a-stock-data/mootdx first, dynamically replaces reachable-but-broken TDX servers, reuses one 30-day bar window across target dates, and queries BaoStock only for residual rows removed from TDX history.
- Listing dates, delisting dates, code changes, historical no-trade gaps, and source failures are separated. No OHLC row is fabricated for a suspension.
- Security-master refresh is coverage-gated and preserves the previous snapshot on failure.
- Entity mapping validates names, industries, concept joins, duplicate relationships, orphan rows, and per-stock freshness. Stale stocks are refreshed in bounded oldest-first batches without deleting their last usable mapping on request failure.
- Evidence records carry effective time and evidence kind. Historical daily facts and realtime overlays may coexist, while time-incompatible flow claims are blocked.

Verified state on 2026-07-13:

- The latest 10 completed XSHG sessions from 2026-06-29 through 2026-07-10 are all trusted with 100% eligible coverage and zero unexplained gaps.
- The price cache contains 1,172,687 rows with zero duplicate `(stock_code, date)` keys.
- Full-market concept mapping remains 5,175/5,175. The first rolling refresh updated 499 stocks; one timeout preserved its prior mapping, leaving the snapshot correctly marked degraded until the rolling refresh reaches 95% freshness.
- Full regression: 499 passed and 118 subtests passed.

This repair does not add payment processing, broker connectivity, automated trading, or live order placement. All final market actions remain manual.

## 29. Research Pro 2.0/2.1 Selective Migration And Final QA

Migration source:

- Old worktree: `<local-worktree>/a-share-lab/qq-intelligence-quality`.
- Old branch/HEAD: `codex/qq-intelligence-quality` at `f61bbd1f5dea`.
- The old worktree contained 5,214 modified and 125 untracked entries. It was not cherry-picked or copied wholesale because most generated K-line/dashboard changes were unrelated to QQ research.
- The current strict-data trust ledger, trading calendar, evidence-time rules, security master, daily cache, and data-quality behavior remained authoritative.

Migrated capability:

- All 15 `qq_bot/research_pro` modules: evidence packs, seven-dimension scoring, formal scorecard, capital timeline, catalyst library and conviction, policy/overseas mapping guards, Dragon-Tiger detail, A/B/C scenarios, cross-section matrix, capital migration, and deterministic/LLM writers.
- Research Data additions for endpoint coverage, news, corporate events, and Dragon-Tiger detail, while preserving the current gateway, cache, rate-limit, source-protection, limit-up sentiment, heat, interaction, concept, northbound, sector-flow, and strong-stock domains.
- Route/orchestration integration in `agent_query`, `agent_planner`, `message_handler`, `research_orchestrator`, `research_reasoner`, `llm_summarizer`, `qq_message_renderer`, `tools`, and `config`.
- Runtime theme mapping config, Research Pro PRDs/plans, the full Research Pro test family, legacy Research Data compatibility tests, and evaluation fixtures.

Conflict resolutions:

- Stock names, colloquial stock questions, and six-digit codes now use one deep-research route; the legacy help/menu branch cannot intercept them.
- A summary object exposes only its `text`; internal evidence IDs and Python/JSON structures remain private.
- Sector `boards` responses are normalized before rendering. Missing breadth, flow, price, and turnover remain `None`/unverified; real zero remains real zero.
- Realtime quote, historical daily, flow, announcement, financial, news, and industry times remain independent. Cross-time evidence is background, not a same-time causal claim.
- DeepSeek can only restate the evidence payload. Unsupported numbers, malformed JSON, missing keys, provider failures, or unsafe language trigger the deterministic Research Pro writer.
- Negative stock/sector moves are deductions or pressure evidence, never positive contributors. A down sector cannot be labeled as a capital attack or technical rebound.
- Repeated announcements no longer inflate catalyst strength as independent catalyst types. Labels are deduplicated and a one-type announcement cluster remains medium conviction.
- Weak evidence and negative momentum reduce the strong-continuation scenario weight. Scenario percentages are explicitly heuristic weights, not calibrated forecasts.
- Unverified leader names are shown as pending verification and are not counted as positive/leading evidence.

Verification on 2026-07-13:

- Research Pro/Research Data/routes/renderers directed suite: 169 passed and 10 subtests passed.
- Research Pro focused suite after semantic corrections: 95 passed.
- Final full repository regression: 628 passed and 118 subtests passed locally; the same 628 tests and 118 subtests passed on Tencent Cloud.
- Real no-send outputs:
  - `/tmp/qq_research_pro_acceptance_v4_1.txt`: `浪潮信息`.
  - `/tmp/qq_research_pro_acceptance_v4_2.txt`: `浪潮信息怎么样`; byte-identical to the first route.
  - `/tmp/qq_research_pro_acceptance_v5_sector.txt`: `今天锂电怎么看`.
- Output audit found no Python dictionaries, JSON, evidence IDs, backend/cache/tool fields, fabricated zero amounts, repeated missing-flow lines, unsupported catalysts, direct trading instructions, or guaranteed-return language.
- The real weak stock case now reports catalyst strength 45/100, quantity/price deductions correctly, and A/B/C weights 33/42/25 with an explicit no-strong-inference warning.
- The real negative sector case says the sector is down 4.65%, treats it as pressure/technical weakness, marks leader price and turnover unverified, and asks for stop-loss-of-momentum/flow-recovery evidence rather than describing an attack.

Daily-data and cloud acceptance on 2026-07-14:

- The 2026-07-13 full-market daily partition is trusted: 5,166 eligible symbols, 5,166 valid rows, 9 explained delisted symbols, zero unexplained gaps, and 100% eligible coverage.
- The candidate scanner now handles flat, one-way-up, and one-way-down RSI windows as 50, 100, and 0. This removes the pandas `NAType` failure without silently turning missing RSI into a low-position signal.
- A forced no-delivery research loop for 2026-07-13 completed all six steps: sync validation, freshness, candidate selection, professional signals, daily report, and trust alignment. It generated zero notifications.
- The cloud runtime imports all 15 Research Pro modules and runs the official entry path with build `rp21-20260714-628p`, Research V2 enabled, DeepSeek evidence-bound reasoning enabled, `a-stock-data` realtime routing enabled, and intraday V2 enabled.
- Actual official-entry no-send probes for `浪潮信息`, `浪潮信息怎么样`, `今天锂电怎么看`, and `半导体怎么看` returned Research Pro stock/sector reports rather than the legacy help or degraded placeholder response.
- `qq-bot.service` is enabled and active with one official bot process and zero systemd restarts at final acceptance.
- Remaining health degradations are explicit and isolated: the entity-mapping snapshot is older than its target refresh time, trusted runtime Q&A snapshots still need to accumulate through normal use, and the realtime sector source can lag during source-side updates. Daily data trust, market sync, scheduler jobs, research loop, daily report, reasoner, verifier, audit log, and outbox are healthy.

Safety boundary:

- No payment, brokerage connection, automated trading, live order placement, or automatic final market action was added.
- Private environment files, QQ openids, tokens, secrets, runtime state, and generated full-market web K-lines are excluded from deployment.
