# Intraday Alert V2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade the lightweight intraday alert monitor into a more reliable realtime watch system with source adapters, watch-pool snapshots, sector/concept lift detection, evidence, aggregation, and health monitoring.

**Architecture:** Keep the existing `MarketWatcher` safety shell and cooldown behavior. Add a realtime source adapter layer, a watch-pool snapshot model, event detectors, and event aggregation. Every alert must pass data trust gates and include evidence.

**Tech Stack:** Python, existing `qq_bot/market_watcher.py`, existing `qq_bot/realtime_service.py`, future optional `a-stock-data` adapter, local artifacts, unittest/pytest-compatible tests.

---

## Scope

This plan implements C2. It does not add brokerage integration, automatic trading, or order placement. It does not make high-frequency trading decisions.

## Target Files

- Create `qq_bot/realtime_adapters.py`
- Create `qq_bot/watch_pool_snapshot.py`
- Create `qq_bot/alert_detectors.py`
- Create `qq_bot/alert_aggregator.py`
- Modify `qq_bot/market_watcher.py`
- Modify `qq_bot/response_templates.py` if alert evidence formatting needs expansion.
- Add tests in `tests/test_qq_bot_intraday_v2.py`

## Event Types

- `watch_pool_stock_move`
- `watch_pool_state_change`
- `sector_lift`
- `concept_lift`
- `source_fault`
- `source_stale`
- `alert_digest`

## Tasks

### Task 1: Add realtime source adapter boundary

- [ ] Add tests for successful quote fetch, source timeout, empty response, and disabled realtime source.
- [ ] Implement `qq_bot/realtime_adapters.py` with a common interface:

```python
class RealtimeAdapter:
    def quote(self, codes: list[str]) -> dict:
        ...

    def sectors(self) -> dict:
        ...
```

- [ ] Wrap existing `qq_bot/realtime_service.py` behind this adapter.
- [ ] Add a placeholder `AStockDataAdapter` behind a config flag, default off until dependency is verified.
- [ ] Do not call realtime APIs in tests.

### Task 2: Build watch-pool snapshots

- [ ] Add tests that snapshot loads current observation pool from local artifacts.
- [ ] Implement `qq_bot/watch_pool_snapshot.py`.
- [ ] Snapshot should include code, name, score, level, sector/concept, latest local date, and selected metrics.
- [ ] Add comparison logic for previous vs current snapshot: new entry, removed entry, score change, level change.
- [ ] Store runtime snapshots in memory for v1.

### Task 3: Detect stock movement events

- [ ] Add tests for price jump, volume/amount jump, stale quote time, and missing quote.
- [ ] Implement `watch_pool_stock_move` detector in `qq_bot/alert_detectors.py`.
- [ ] Detector must output the Phase 04 event contract plus evidence fields.
- [ ] Stale or missing realtime data must produce `source_stale` or `source_fault`, not stock alerts.

### Task 4: Detect sector and concept lifts

- [ ] Add tests for sector lift by short-window change, breadth, and lead-stock count.
- [ ] Implement `sector_lift` and `concept_lift` detectors.
- [ ] Use `a-stock-data` adapter when enabled; otherwise use existing realtime service or local board summary as degraded source.
- [ ] Evidence must include source, latest quote time, change metric, breadth, and lead names when available.

### Task 5: Aggregate and rate-limit alerts

- [ ] Add tests for duplicate suppression, per-target cooldown, max alerts per cycle, and digest creation.
- [ ] Implement `qq_bot/alert_aggregator.py`.
- [ ] Merge multiple stock events in the same sector into one digest when volume is high.
- [ ] Keep hard cap per check to avoid QQ spam.

### Task 6: Wire V2 into MarketWatcher

- [ ] Add tests that `MarketWatcher` can run V2 detectors in debug mode.
- [ ] Keep Phase 04 `check_intraday_alerts()` compatibility.
- [ ] Add config flag `QQ_BOT_INTRADAY_V2_ENABLED`, default `false`.
- [ ] When disabled, old lightweight monitor continues to work.
- [ ] When enabled, V2 detector output passes through trust gate, aggregation, formatting, and send path.

### Task 7: Add source health monitoring

- [ ] Add tests for repeated source failures and recovery.
- [ ] Track source failure count, empty response count, stale quote count, and last success time.
- [ ] Emit source health alerts only after threshold to avoid noise.
- [ ] Include health status in audit metadata where possible.

## Verification

- Run `python -m unittest tests.test_qq_bot_intraday_v2 -v`.
- Run `python -m unittest tests.test_qq_bot_intraday_alerts -v`.
- Run `python -m unittest discover tests -v`.
- Run a debug-mode simulated trading session with fake quote and sector responses.

## Acceptance Criteria

- C2 can use realtime adapter outputs without coupling business logic to vendor APIs.
- Watch-pool state changes are detectable.
- Sector/concept lifts are evidence-backed.
- Source failures are explicit and do not become false market alerts.
- Alert volume is bounded by cooldown, aggregation, and max-per-cycle limits.
- No trading instructions or order behavior are introduced.
