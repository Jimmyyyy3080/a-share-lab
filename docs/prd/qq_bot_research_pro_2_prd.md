# QQ Bot Research Pro 2.0 PRD

## 1. Document Information

- Product: a-share-lab QQ A-share research Agent
- Version: v0.3
- Scope: Phase 32-37
- Upstream: Phase 01-31 data trust, official QQ transport, hybrid realtime/EOD market source, evidence-bound DeepSeek, Research Pro 1.0 scoring/path/cross-section copy
- Product boundary: research observation and data organization only; no buy/sell instruction, no public registration, no payment integration, no brokerage connection, no automatic trading, no live order placement, no personalized advisory service, and no return promise

## 2. Product Goal

Research Pro 2.0 upgrades the QQ assistant from "structured research answer" to "evidence-bound desk-style research brief".

The target output is closer to the user's reference style:

1. It can explain whether funds are entering continuously or only for one day.
2. It can separate event catalysts from simple capital rotation.
3. It can map policies and overseas assets to A-share themes only when mapping evidence exists.
4. It can explain Dragon Tiger List participation instead of only showing a net amount.
5. It can show a formal multi-dimensional scorecard with weights, scores, explanations, and confidence.
6. It can produce scenario probabilities from local evidence, not from LLM guesses.

The LLM may polish "my judgment" and connect evidence into readable language, but it must not invent catalysts, numbers, routes, seats, prices, or probabilities.

## 3. Users And Jobs

- Internal owner: asks "浪潮信息怎么看", "半导体为什么涨", "科技和老登谁强" and expects a desk-style but compliant answer.
- Advanced QQ user: wants concise but non-empty evidence, not backend fields or generic refusal.
- Operator: wants every new domain to be testable, cached, rate-limited, and measurable.
- Future evaluator: needs fixed cases to prove the bot has improved, not just longer copy.

## 4. Current Baseline

Research Pro 1.0 already provides:

- stock/sector evidence packs;
- evidence-bound LLM provider boundary;
- attribution skeleton for announcement, capital rotation, earnings expectation, technical rebound, sector rotation, industry news, policy catalyst, and overseas mapping;
- multi-dimensional scoring with human-readable dimension lines;
- cross-section comparison for leader/follower/laggard/false-strength;
- scenario A/B/C output with logic, trigger, failure, and watch points;
- QQ-native copy that avoids backend terms such as cache, fresh, artifact, and market_sync_status.

Research Pro 2.0 must build on this, not replace it.

## 5. Scope

### 5.1 In scope

1. Multi-day capital timeline:
   - per stock and per sector, at least recent 5 trading days when data exists;
   - 1/3/5/10-day windows remain supported;
   - continuous inflow, acceleration, cliff outflow, rebound, and divergence labels.

2. Theme catalyst library:
   - local normalized catalyst records for policy, overseas, industry news, company announcement, earnings expectation, capital rotation, and technical rebound;
   - evidence status, source, date, confidence, related themes, and related stocks;
   - no catalyst means an honest "no verified catalyst" line, not four mechanical "none" rows.

3. Policy and overseas mapping:
   - mapping config for policy themes and overseas assets;
   - mapping only activates when source event and A-share theme relationship are both present;
   - overseas mapping never claims causality without price/event evidence.

4. Dragon Tiger List detail:
   - normalize reason, net amount, buy/sell side, institution/seat category when available;
   - classify support, distribution, mixed participation, or insufficient detail;
   - no tracked credentials or paid hidden APIs.

5. Formal scorecard:
   - market, theme, price-volume, capital continuity, fundamentals/events, technical, risk;
   - each dimension has weight, score, positive/negative evidence, missing evidence, confidence, and human meaning;
   - total score must be deterministic from evidence.

6. Scenario probability model:
   - paths A/B/C generated from scorecard, capital timeline, catalyst strength, cross-section, and risk flags;
   - probabilities sum to 100;
   - every probability has trigger and failure conditions.

### 5.2 Out of scope

- Real payment, paid registration, or subscription billing.
- Brokerage APIs, order submission, order simulation, or automatic trading.
- Personalized investment advice.
- Full PDF report ingestion.
- Unbounded web search per QQ question.
- Hidden prompt-only "AI guesses" as a substitute for evidence.

## 6. Data Contracts

### 6.1 Capital timeline evidence

Each timeline item must contain:

- `date`
- `target`
- `target_type`
- `main_net_yuan`
- `window`
- `source`
- `as_of`
- `quality_flags`

Derived fields:

- `direction`: inflow, outflow, flat, unknown
- `continuity_label`: continuous_inflow, rebound, cliff_outflow, mixed, insufficient
- `confidence`: high, medium, low

### 6.2 Catalyst evidence

Each catalyst item must contain:

- `date`
- `type`
- `title`
- `summary`
- `source`
- `source_family`
- `related_themes`
- `related_stocks`
- `confidence`
- `evidence_status`

Allowed types:

- `policy`
- `overseas`
- `industry_news`
- `company_announcement`
- `earnings_expectation`
- `capital_rotation`
- `technical_rebound`

### 6.3 Dragon Tiger evidence

Each Dragon Tiger record must contain:

- `date`
- `code`
- `name`
- `reason`
- `net_buy_yuan`
- `buy_amount_yuan`
- `sell_amount_yuan`
- `institution_net_yuan`
- `seat_categories`
- `interpretation_label`
- `source`
- `as_of`

Missing seat detail must remain missing. It must not be guessed.

## 7. Data Source Strategy

Preferred sources stay local-first:

- `a-stock-data` source recipes behind local adapters;
- Tencent realtime quote for live price and amount;
- Eastmoney capital flow, industry ranking, and Dragon Tiger metadata where stable;
- CNINFO announcements;
- mootdx/Sina financials;
- local cache and normalized evidence store.

No new endpoint is promoted to default unless it has:

- normalized schema;
- timeout and retry;
- empty payload detection;
- rate limit or circuit breaker;
- cache TTL;
- source/as-of/stale fields;
- tests for success, empty, timeout, stale fallback, and schema drift.

## 8. User Experience

Research answers should stay concise enough for QQ but richer than the current baseline.

Expected stock answer shape:

1. Title
2. Conclusion
3. Market and sector context
4. Capital timeline
5. Catalyst attribution
6. Fundamentals/events
7. Dragon Tiger detail when available
8. Formal scorecard
9. Cross-section comparison
10. Scenario paths
11. My judgment
12. Follow-up observation
13. Short compliance note

The copy should sound like a market-aware research assistant talking to the owner:

- direct;
- evidence-first;
- not a brokerage report;
- not a log dump;
- no backend field names;
- no guarantee or trading instruction.

## 9. Compliance And Safety

- Every output remains research-only.
- No output may say buy, sell, recommend, guaranteed, must enter, follow order, or similar high-risk language.
- LLM receives only evidence packs and safe style instructions.
- No raw token, secret, credential, cookie, QQ openid, or payment identifier is sent to LLM or stored in tracked files.
- If evidence is insufficient, the bot must say what is missing and provide observation points.

## 10. Evaluation

The fixed Research Pro evaluation should add cases for:

- stock with continuous inflow;
- stock with one-day spike but weak multi-day continuity;
- sector with policy catalyst;
- sector with overseas mapping but weak A-share confirmation;
- announcement-only stock;
- Dragon Tiger institutional support;
- Dragon Tiger mixed/divergent seats;
- false-strength cross-section case;
- scorecard dimension missing;
- scenario probability rebalancing after risk flags.

Acceptance targets:

- 100% no forbidden trading language in deterministic tests.
- 100% no backend field names in QQ-facing Research Pro output.
- At least 95% evidence/source/date/status completeness for new evidence domains.
- Scenario probabilities always sum to 100.
- Every formal scorecard dimension includes score, weight, explanation, and confidence.

## 11. Rollout

Roll out in six phases:

1. Phase 32: capital timeline.
2. Phase 33: theme catalyst library.
3. Phase 34: policy and overseas mapping.
4. Phase 35: Dragon Tiger detail.
5. Phase 36: formal scorecard.
6. Phase 37: scenario probability model.

Each phase must have deterministic tests and must preserve the existing Research Pro 1.0 behavior when new evidence is missing.
