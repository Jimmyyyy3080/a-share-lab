# QQ Research Agent V2 Verification

## Verification Snapshot

- Branch: `codex/daily-ops-hardening`
- Verified base commit: `abe487d7`
- Verification time: 2026-07-02 01:35 Asia/Shanghai
- Delivery channel: official QQ Bot only for this phase
- Presentation: answer-first QQ briefings without Markdown bold markers or backend field names

## Automated Verification

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 scripts/evaluate_qq_bot_qa.py --mode deterministic --fail-on-regression
python3 scripts/qq_bot_health_check.py --text
```

Results:

- Full repository suite: 402/402 passed in 56.216 seconds.
- Deterministic QA evaluation: 67/67 passed.
- Intent, exact entity, alias entity, tool plan, refusal, evidence completeness, V2 safety, and total case pass rate: 100%.
- Health check: no failed required check; overall `degraded` because the local daily cache remained at 2026-06-26, the 2026-07-01 daily report was absent, trusted snapshots had not yet accumulated, and the realtime sector component was degraded.
- Real DeepSeek no-send smoke after enabling JSON Output: one round, four tools, `fallback_used=false`, reasoner `ok`, claim verification `rewrite`.

## Read-Only Source Checks

Realtime command:

```bash
python3 scripts/qq_bot_realtime_check.py --code 300390 --json
```

- Stock `300390`: `ok`, source `a-stock-data/tencent`.
- Quote time: 2026-07-01 16:14:06.
- `quote_stale=false` after close means the latest completed quote was usable; it does not mean the market was trading.
- Sector component: `degraded`, `sector_stale=true`.

Research-domain command:

```bash
python3 scripts/qq_bot_research_data_check.py 300390 \
  --domains announcements,financials,capital_flow,industry,reports,sector_flow,northbound,dragon_tiger,strong_stocks \
  --force-refresh
```

| Domain | Status | Records | Source | As of | Note |
|---|---:|---:|---|---|---|
| announcements | ok | 30 | cninfo | 2026-06-22 | metadata only |
| financials | ok | 1 | mootdx_finance | 2026-03-31 | report period inferred |
| capital_flow | ok | 150 | eastmoney_fund_flow_and_margin | 2026-07-01 | normalized to yuan |
| industry | ok | 101 | eastmoney_industry | 2026-07-02 | fetch-date semantics |
| reports | ok | 5 | eastmoney_report_metadata | 2026-06-06 | metadata only; PDF disabled |
| sector_flow | empty | 0 | a-stock-data/eastmoney-sector | unavailable | stock-code target does not identify a sector |
| northbound | ok | 262 | a-stock-data/hexin-hsgt | 2026-07-02 | cache persists a bounded 200-record copy |
| dragon_tiger | empty | 0 | a-stock-data/eastmoney-dragon-tiger | unavailable | no matching current-date rows in this probe |
| strong_stocks | ok | 217 | a-stock-data/hexin-hot-stock | 2026-07-02 | cache persists a bounded 200-record copy |

Oversized successful responses remain complete for the current request. Their local cached copy is capped at 200 records and carries `cache_truncated`; this replaces the previous `cache_write_failed` degradation.

## Rollout State

- Supported modes: `off`, `shadow`, `canary`, `on`.
- Current private local configuration has `QQ_BOT_LLM_ENABLED=true` and provider `deepseek`.
- The private local configuration was updated to `QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT=on` after the live no-send smoke passed. The official Bot must be restarted before the running process uses it.
- Cloud deployment has its own environment file and must be updated separately. `canary` accepts hashed actor keys only; raw QQ IDs are forbidden.
- Multi-chunk official replies use a unique `msg_seq` for every chunk and retain one final fixed risk line.

## Cleanup Review

- Scanner: `scripts/audit_repository_cleanup.py`.
- Manifest: `docs/cleanup/2026-07-qq-agent-v2-cleanup-manifest.md`.
- Result: 34 reviewed paths, 1 referenced keep, 33 manual reviews, 0 proven deletion candidates.
- No new file was deleted. Pre-existing missing tracked files were not restored or staged as this phase's deletions.

## Hard Boundaries

- No payment integration.
- No broker connection.
- No automatic trading.
- No live order placement.
- No tracked credential or real token storage.
- Every final market action remains manual and outside the Bot.
