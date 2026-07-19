# QQ Bot Research Pro 2.1 PRD

## 1. Document Information

- Product: a-share-lab QQ A-share research Agent
- Version: v0.3.1
- Scope: Phase 38-42
- Upstream: Research Pro 2.0 capital timeline, catalyst pack, policy/overseas mapping, Dragon Tiger detail, formal scorecard, scenario probability model
- Product boundary: research observation and data organization only; no buy/sell instruction, no public registration, no payment integration, no brokerage connection, no automatic trading, no live order placement, no personalized advisory service, and no return promise

## 2. Product Goal

Research Pro 2.1 upgrades the assistant from "evidence-rich structured answer" to "desk-style market research brief".

The target output should feel closer to the user's Wenzhi AI reference style:

1. It identifies who is leading, who is following, who is falling behind, and who looks falsely strong.
2. It explains whether funds are shifting across broad directions or rotating inside the same theme.
3. It turns catalysts into a conviction stack instead of a flat list.
4. It connects scorecard, capital timeline, catalysts, cross-section, and scenarios into one coherent judgment.
5. It says what to watch next in concrete market terms while keeping every final action manual.

The LLM may polish language only inside the evidence boundary. It must not invent catalysts, figures, probabilities, seat names, prices, or conclusions unsupported by local evidence.

## 3. Users And Jobs

- Internal owner: asks "浪潮信息怎么看", "半导体怎么看", "科技和老登谁强", "今天资金往哪走" and expects a concise but opinionated research brief.
- Advanced QQ user: wants direct structure judgment, not backend diagnostics or generic "证据不足".
- Operator: needs deterministic, testable logic so output quality can improve without unsafe LLM guessing.
- Evaluator: needs fixed screenshot-style cases to compare answer quality before and after the change.

## 4. Current Baseline

Research Pro 2.0 already provides:

- multi-day capital timeline;
- catalyst pack and attribution;
- policy and overseas mapping guardrails;
- Dragon Tiger detail;
- formal seven-dimension scorecard;
- A/B/C scenario probabilities;
- basic cross-section leader/follower/laggard/false-strength output;
- QQ-native writer that avoids backend field names and high-risk trading wording.

The remaining gap is coherence and market feel: the bot can list evidence, but it does not yet consistently explain the market structure like a human desk researcher.

## 5. Scope

### 5.1 In scope

1. Cross-section matrix:
   - rank directions by price, capital, breadth, leadership, and catalyst support;
   - separate broad direction, sector, and theme rows when data exists;
   - label leader, follower, laggard, false strength, and watch-only rows;
   - expose short reasons for each role.

2. Capital migration story:
   - identify likely source and destination of funds;
   - classify internal rotation, mainline shift, broad rotation, weak no-direction, or risk-off outflow;
   - explain whether the move is confirmed by breadth and leaders.

3. Catalyst conviction layer:
   - aggregate catalyst pack items into a strength score and driver stack;
   - distinguish verified catalysts, watch-only mappings, stale context, and missing evidence;
   - convert "暂无明确事件催化" into a more useful statement: no verified external event, current move is mainly capital/technical/sector rotation.

4. Wenzhi-style QQ writer:
   - conclusion first, then evidence, then judgment, then next watch points;
   - direct but compliant voice, with light emoji and no Markdown heading markers;
   - output sections should include market structure, capital migration, catalyst stack, cross-section matrix, formal scorecard, scenario paths, and confirmation/failure signals.

5. Evaluation:
   - fixed cases for stock, sector, cross-theme comparison, capital migration, and weak-evidence cases;
   - assert no backend terms, no forbidden trading words, no fabricated catalysts, and no zero-rendered missing values.

### 5.2 Out of scope

- Real payment processing.
- Public registration.
- Brokerage API, order submission, order simulation, or automatic trading.
- Unbounded web search per QQ question.
- Paid-news redistribution.
- Full PDF corpus ingestion.
- Any LLM-only conclusion that bypasses deterministic evidence.

## 6. Data Contracts

### 6.1 Cross-section matrix

Each row may contain:

- `name`
- `category`
- `theme_family`
- `change_pct`
- `main_flow_1d_yi`
- `main_flow_3d_yi`
- `main_flow_5d_yi`
- `breadth`
- `leader_count`
- `amount_yi`
- `catalyst_score`

Derived fields:

- `momentum_score`
- `capital_score`
- `breadth_score`
- `leadership_score`
- `catalyst_score`
- `total_score`
- `role`
- `reason`

### 6.2 Capital migration story

Output fields:

- `migration_type`
- `from`
- `to`
- `summary`
- `evidence_lines`
- `watch_points`
- `confidence`

Allowed migration types:

- `internal_rotation`
- `mainline_shift`
- `broad_rotation`
- `weak_no_direction`
- `risk_off_outflow`

### 6.3 Catalyst conviction

Output fields:

- `score`
- `level`
- `verified_drivers`
- `watch_only_drivers`
- `missing_drivers`
- `dominant_driver`
- `summary`
- `confidence`

Allowed levels:

- `strong`
- `medium`
- `weak`
- `none`

## 7. Data Source Strategy

Research Pro 2.1 uses existing local evidence first:

- Tencent realtime quote and amount;
- Eastmoney capital flow and sector ranking through existing adapters;
- CNINFO announcements;
- mootdx/Sina financial snapshots;
- Dragon Tiger metadata;
- local catalyst mapping config;
- existing Research Pro evidence packs and scorecards.

No new external endpoint is required for 2.1. If a domain is missing, the writer must say which confirmation is absent and continue with the verified structure.

## 8. User Experience

Expected stock answer shape:

1. Title
2. One-line conclusion
3. What is happening now
4. Market structure: who leads, follows, lags, and looks falsely strong
5. Capital migration: where money is flowing
6. Catalyst stack: what is verified, what is only watch-only
7. Scorecard: seven dimensions with compact interpretation
8. Scenario paths: A/B/C probabilities with trigger and failure signals
9. What to watch next
10. Short compliance note

Expected tone:

- like a desk researcher briefing the owner;
- direct, concrete, and compact;
- not a brokerage report;
- not a backend log;
- no action instruction or return promise.

## 9. Compliance And Safety

- Every output remains research-only.
- No output may say buy, sell, recommend, guaranteed, must enter, follow order, or similar high-risk language.
- LLM receives only bounded evidence packs and safe style instructions.
- No token, secret, credential, cookie, QQ openid, or payment identifier is sent to LLM or stored in tracked files.
- Missing evidence must stay visible and must not be replaced by invented certainty.

## 10. Evaluation

Add deterministic tests for:

- cross-section matrix labels leader, follower, laggard, false strength, and watch-only rows;
- capital migration distinguishes internal rotation from broad shift and weak no-direction;
- catalyst conviction gives higher strength to verified multi-source drivers than watch-only mappings;
- writer renders Wenzhi-style sections without backend terms or forbidden trading words;
- weak-evidence answers do not fabricate catalysts or render missing numeric values as zero;
- scenario and scorecard sections remain compatible with Research Pro 2.0.

Acceptance targets:

- 100% no forbidden trading language in deterministic tests.
- 100% no backend terms in QQ-facing Research Pro output.
- 100% no fabricated catalyst in writer tests.
- Cross-section role labels are deterministic.
- Capital migration story always includes at least one concrete watch point.

## 11. Rollout

Roll out in five phases:

1. Phase 38: cross-section matrix.
2. Phase 39: capital migration story.
3. Phase 40: catalyst conviction layer.
4. Phase 41: Wenzhi-style Research Pro writer.
5. Phase 42: evaluation, regression, and consolidation update.

This PRD does not deploy the bot by itself. The official QQ Bot must be synced and restarted separately after the branch is merged.
