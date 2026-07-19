# QQ Bot Research Intelligence Recovery PRD

## 1. Document Information

- Product: a-share-lab QQ A-share research bot
- Version: v0.4
- Scope: Phase 32-36
- Date: 2026-07-10
- Owner: internal research user
- Upstream: Phase 01-31 data trust, daily research assistant, official QQ bot, hybrid realtime market data, Research Pro Q&A, a-stock-data core research domains, Q&A evaluation
- Product boundary: research observation and data organization only; no broker connection, no automatic trading, no live order placement, no payment implementation, no personalized investment advisory service, and no return promise

## 2. Background

The current QQ bot already has a usable research automation foundation:

- local full-market historical daily cache;
- Tencent realtime quote plus mootdx fallback;
- daily reports and scheduled push pipeline;
- evidence-bound DeepSeek Q&A;
- a-stock-data core domains for announcements, financials, capital flow, industry, reports, dragon tiger, and strong-stock data;
- compliance filters and audit records.

However, recent user testing exposed five quality gaps:

1. Recent daily cache coverage can be incomplete, causing Q&A, daily reports, and cross-section comparison to fall back to old effective dates.
2. During trading hours, Q&A sometimes presents data limitations too bluntly instead of clearly combining historical daily data with intraday realtime evidence.
3. Intraday market feel is still weak because the full limit-up sentiment layer is not complete.
4. Theme attribution is not rich enough because market heat, investor interaction, and concept-hit evidence are not yet in the main evidence chain.
5. DeepSeek output is still too structured and cautious in places, lacking a senior market operator's free-form scenario reasoning style.

This phase fixes those five gaps in order.

## 3. Product Goal

Upgrade the QQ bot from "can answer with evidence" to "can produce a readable intraday research interpretation with current enough data, explicit evidence boundaries, and stronger scenario reasoning."

The target experience:

> A user asks "浪潮信息怎么看" during market hours. The bot reads historical daily cache up to the latest trusted full trading day, overlays today's realtime quote and intraday state, compares related sectors and peers, checks funds, announcements, reports, dragon tiger, limit-up sentiment, market heat, and catalysts, then answers with conclusion, facts, cross-section, path scenarios, failure signals, and follow-up observations.

## 4. Non-Goals

- Do not recommend buy/sell actions.
- Do not generate personalized portfolio or position advice.
- Do not connect broker APIs.
- Do not place orders automatically or manually through the bot.
- Do not implement payment, public registration, or public subscription checkout.
- Do not fabricate policy, overseas, announcement, or performance catalysts when evidence is missing.
- Do not bulk-send copyrighted research PDF full text into QQ messages. PDF files may be downloaded, cached, linked, or sent as files when allowed by the transport layer and source terms.

## 5. User Stories

### 5.1 Intraday stock question

As the internal user, when I ask "浪潮信息现在怎么看" during trading hours, I want the bot to use:

- historical daily data up to the latest complete trusted trade date;
- today's realtime price, volume, and intraday movement;
- sector and peer comparison;
- capital flow and theme evidence;
- clear caveats about temporary intraday indicators.

### 5.2 Daily report and morning briefing

As the internal user, I want early-morning and after-close messages to stop showing stale or overly technical fields, and instead read like a senior quant research assistant:

- conclusion first;
- market state in plain Chinese;
- strongest directions;
- funding and sentiment;
- what to watch next;
- short compliance note.

### 5.3 Intraday sentiment scan

As the internal user, I want the bot to understand market temperature through:

- limit-up pool;
- open-board pool;
- limit-down pool;
- yesterday limit-up feedback;
- limit-up reason and board quality.

### 5.4 Theme attribution

As the internal user, I want the bot to explain theme moves with real evidence from:

- announcements;
- reports;
- news;
- investor interaction;
- popularity ranking;
- concept-hit mapping;
- capital rotation;
- overseas or policy mapping when evidence exists.

### 5.5 Free-form reasoning

As the internal user, I want DeepSeek to write more like a market-aware research operator, not a database logger:

- who leads;
- who follows;
- who falls behind;
- where the money migrated from;
- path A/B/C;
- trigger conditions;
- failure signals.

## 6. Functional Requirements

### FR1: Repair recent full-market daily coverage

The system must detect whether the latest trade date coverage is complete enough for research use.

It must report:

- latest cache date;
- latest trusted effective date;
- total listed universe;
- latest-date covered symbols;
- missing symbols split into explained and unexplained groups;
- coverage ratio;
- whether Q&A/reporting may use the date.

If recent dates are incomplete, the system must support safe backfill/rebuild and validation without overwriting unrelated user files.

Acceptance:

- Q&A and daily reports no longer silently eat stale effective dates.
- The bot can explain "daily basis up to X; intraday realtime up to Y" in Chinese.
- No synthetic OHLC rows are created for suspended or delisted stocks.

### FR2: Use historical daily plus intraday realtime evidence

During trading hours, stock Q&A must combine two evidence layers:

1. Historical daily basis: moving averages, RPS, trend, drawdown, recent return, and factor context from the latest trusted full trading day.
2. Intraday overlay: realtime price, change, volume/amount, quote time, stale flag, 1-minute/5-minute movement when available, and temporary intraday interpretation.

The answer must clearly mark today's intraday indicators as temporary and subject to after-close recalculation.

Acceptance:

- The bot never says or implies "cannot use history during market hours."
- The bot does not treat an unfinished intraday price as a confirmed daily close.
- Missing realtime data degrades only the intraday section, not the historical daily section.

### FR3: Complete limit-up sentiment layer

Add production-safe adapters and evidence contracts for a-stock-data V3.3 strong-stock endpoints:

- Eastmoney limit-up pool;
- Eastmoney open-board pool;
- Eastmoney limit-down pool;
- Eastmoney yesterday-limit-up pool;
- Tonghuashun limit-up reason/reveal when stable.

The layer must produce:

- limit-up count;
- open-board count and open-board rate;
- limit-down count;
- yesterday limit-up promotion and feedback;
- leading themes;
- leading stocks;
- reason/theme attribution;
- board quality signals.

Acceptance:

- Intraday scan and close review can explain market sentiment with more than simple gainers.
- Rocket alerts and sector alerts can reference board sentiment when available.
- Endpoint failures are isolated and cached.

### FR4: Complete market heat and interaction layer

Add production-safe adapters and evidence contracts for:

- CNINFO/互动易 investor interaction;
- Tonghuashun hot ranking;
- Eastmoney popularity ranking;
- Eastmoney concept-hit mapping.

The layer must support:

- company reply evidence;
- popularity rank and rank change;
- concept labels and concept hit confidence;
- theme heat comparison;
- query-time attribution for "why did this theme move."

Acceptance:

- Theme answers no longer default too often to "no clear catalyst" when heat or interaction evidence exists.
- The system still says "no clear event catalyst" when evidence is actually missing.
- Heat ranking is treated as attention evidence, not causal proof.

### FR5: Upgrade DeepSeek output template

DeepSeek must receive a sanitized, bounded, evidence-only pack and follow a stricter research reasoning schema:

- conclusion;
- confirmed facts;
- cross-section comparison;
- capital migration;
- path scenarios;
- trigger conditions;
- failure signals;
- what to watch next;
- data gaps.

The final QQ message must be readable:

- no raw backend keys such as `cache`, `fresh`, `market_sync_status`, `runtime_status`;
- no markdown tables that break QQ readability unless short;
- no raw JSON;
- no "buy/sell/guaranteed return" language;
- concise but not empty.

Acceptance:

- The answer feels like a senior market briefing, not a log dump.
- Unsupported scenarios are either omitted or explicitly labeled as low-confidence.
- Numeric claims are claim-verified against evidence.

## 7. Data Strategy

### 7.1 Canonical daily basis

The canonical daily basis remains the local full-market cache:

- `outputs/full_market_recent_price_cache.csv` for raw daily OHLCV;
- `outputs/full_market_qfq_price_cache.csv` or adjusted view for return, moving average, and RPS calculations when coverage is healthy;
- `outputs/index_recent_price_cache.csv` for index context.

The latest trusted effective date is determined by validation coverage, not simply the maximum date present in the file.

### 7.2 Intraday overlay

Intraday overlay uses realtime quotes and optional minute snapshots:

- Tencent quote primary;
- mootdx fallback;
- a-stock-data wrapper where appropriate;
- stale detection by quote time and trading session.

### 7.3 a-stock-data V3.3 additions

This phase promotes these endpoint groups:

- strong-stock sentiment: limit-up, open-board, limit-down, yesterday limit-up, limit-up reason;
- market heat: hot ranking, popularity ranking;
- interaction: investor Q&A;
- concept hit: stock-to-concept heat mapping.

### 7.4 Cache and source protection

Every external domain must use:

- timeout;
- bounded retry;
- cache TTL;
- source attribution;
- empty payload detection;
- circuit breaker where rate limits or 403/429 can occur;
- no credential persistence.

## 8. Product Copy Principles

All QQ research messages should follow:

1. Conclusion first.
2. Use plain Chinese for market state.
3. Separate confirmed facts from interpretation.
4. Say what matters next.
5. Use "temporary intraday judgment" for unfinished trading-day data.
6. Keep risk note short.

Default risk line:

> 仅供研究观察，不构成投资建议，需结合人工复核。

## 9. Compliance

The system must not output:

- direct buy/sell instruction;
- position sizing instruction;
- guaranteed return;
- live order placement;
- broker connection;
- paid advisory promise;
- "带单" or similar high-risk phrasing.

Research PDF handling:

- allowed: list, link, cache path, file sending when source and QQ transport allow it;
- disallowed: bulk copying full copyrighted text into QQ message body;
- optional: metadata and file delivery without LLM analysis.

## 10. Metrics

### Data metrics

- latest trusted trade date;
- latest full-market coverage ratio;
- unexplained missing count;
- realtime quote success rate;
- source timeout/rate-limit count;
- cache hit rate;
- cold and warm latency P95.

### Q&A quality metrics

- entity resolution accuracy;
- tool-plan accuracy;
- evidence completeness;
- grounded answer rate;
- over-refusal rate;
- unsupported claim rate;
- average and P95 latency;
- DeepSeek token cost.

### Message quality metrics

- no raw backend field leakage;
- conclusion present;
- confirmed facts present;
- cross-section present when peers exist;
- path scenario present when evidence is sufficient;
- risk line present.

## 11. Phase Plan

- Phase 32: Recent daily coverage repair.
- Phase 33: Historical daily plus intraday realtime evidence contract.
- Phase 34: Limit-up sentiment layer.
- Phase 35: Market heat and interaction layer.
- Phase 36: DeepSeek free-form research reasoning template.

## 12. Acceptance Criteria For This PRD

- Recent daily coverage can be repaired and explained.
- Intraday Q&A uses historical daily data plus realtime overlay.
- Limit-up sentiment is available for intraday scan, close review, and Q&A.
- Market heat and interaction evidence are available for attribution.
- DeepSeek answers use a senior research briefing structure and remain evidence-bound.
- No automatic trading, broker integration, or payment implementation is introduced.
