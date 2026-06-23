# Agent Backend Priorities Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Finish the remaining backend foundation priorities before investing in UI, accounts, authorization, or packaging.

**Architecture:** Keep the backend local-first and file-artifact driven. `scripts/run_agent_backend.py` remains the orchestrator; config and tests are added around it; `outputs/agent_stock_pool.json` becomes the stable read model for future API/UI work.

**Tech Stack:** Python 3, pandas, JSON/CSV artifacts, existing shell/Python scripts, local `outputs/` status files.

---

## Current State

- Completed Priority 1: unified backend orchestrator via `scripts/run_agent_backend.py`.
- Completed most of Priority 2: unified backend status via `outputs/agent_backend_status.json`.
- Partially completed Priority 3: backend no longer depends on Hermes by default, but `scripts/daily_a_share_report.sh` still hard-fails if Hermes is missing.
- Completed Priority 4: standard stock pool via `scripts/build_agent_stock_pool.py`, `outputs/agent_stock_pool.csv`, and `outputs/agent_stock_pool.json`.
- Not completed Priority 5: backtest validation is not yet a hard scoring gate.
- Not completed Priority 6: config center does not yet exist.
- Not completed Priority 7: smoke tests do not yet exist.

---

### Task 1: Add Backend Config Center

**Files:**
- Create: `config/agent_backend.yml`
- Modify: `scripts/run_agent_backend.py`
- Modify: `scripts/build_agent_stock_pool.py`

- [ ] **Step 1: Create `config/agent_backend.yml`**

```yaml
market:
  min_coverage_ratio: 0.85
  stale_days_limit: 3
  risk_off_allowed_action: observe_only

price_validation:
  high_price_notice: 200
  suspicious_close_review: 500
  daily_return_review_threshold: 0.30
  extreme_daily_return_block_threshold: 10.0

scoring:
  professional_weight: 0.40
  akq_weight: 0.25
  technical_weight: 0.15
  sector_weight: 0.20
  max_score: 100

outputs:
  agent_stock_pool_top_n: 5137
  report_generation_default: false
```

- [ ] **Step 2: Add a tiny config loader in `scripts/run_agent_backend.py`**

Add a `read_backend_config()` helper that reads YAML if available, falls back to the defaults above, and stores the resolved config path in `agent_backend_status.json`.

- [ ] **Step 3: Use config in `scripts/build_agent_stock_pool.py`**

Replace hard-coded score weights and `risk_off` action with values from `config/agent_backend.yml`.

- [ ] **Step 4: Verify**

Run:

```bash
python3 -m py_compile scripts/run_agent_backend.py scripts/build_agent_stock_pool.py
python3 scripts/build_agent_stock_pool.py
python3 scripts/run_agent_backend.py --skip-update --skip-backtests --no-visual-data --step-timeout 600
```

Expected:
- Exit code `0`.
- `outputs/agent_stock_pool_status.json` has `success=true`.
- `outputs/agent_backend_status.json` has `status=success`.

---

### Task 2: Remove Hermes As A Report Single Point Of Failure

**Files:**
- Modify: `scripts/daily_a_share_report.sh`
- Verify: `outputs/a_share_daily_report_YYYY-MM-DD.md`

- [ ] **Step 1: Change missing Hermes behavior**

When `HERMES_BIN` is missing, do not `fail`. Instead set `HERMES_UNAVAILABLE=1` and jump directly to the existing fallback report generation branch.

- [ ] **Step 2: Preserve visible warning**

Ensure fallback reports include:

```text
Hermes 未可用，本报告使用本地规则模板生成。
```

- [ ] **Step 3: Verify without Hermes**

Run:

```bash
HERMES_BIN=/not/found SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

Expected:
- Exit code `0`.
- Markdown and Word report are generated.
- Report includes the Hermes fallback warning.

---

### Task 3: Make Validation Results Affect Stock Pool Actions

**Files:**
- Modify: `scripts/build_agent_stock_pool.py`
- Read: `outputs/akquant_factor_forward_return.csv`
- Read: `outputs/local_signal_portfolio_backtest_status.json`

- [ ] **Step 1: Load validation artifacts**

Add optional reads for AKQ forward return and local portfolio backtest status.

- [ ] **Step 2: Add validation fields**

Add these columns to `outputs/agent_stock_pool.csv`:

```text
validation_status
validation_reason
recent_signal_quality
```

- [ ] **Step 3: Gate weak validation**

If a validation artifact is missing, set `validation_status=unknown`, but do not block. If a validation artifact shows failure or stale date, downgrade `allowed_action` from `watch_with_limits` to `review_only`.

- [ ] **Step 4: Verify**

Run:

```bash
python3 scripts/build_agent_stock_pool.py
python3 - <<'PY'
import pandas as pd
df = pd.read_csv("outputs/agent_stock_pool.csv")
assert {"validation_status", "validation_reason", "recent_signal_quality"} <= set(df.columns)
print(df[["stock_code", "allowed_action", "validation_status"]].head().to_string(index=False))
PY
```

Expected:
- Command exits `0`.
- New validation columns exist.

---

### Task 4: Add Backend Smoke Test

**Files:**
- Create: `scripts/test_backend_smoke.py`

- [ ] **Step 1: Create smoke checks**

The script should assert:

```text
outputs/full_market_recent_price_cache.csv exists
outputs/price_cache_validation.json is_valid is true
outputs/data_freshness.json full_market_cache.latest_trade_date exists
outputs/agent_backend_status.json status is success or success_with_warnings
outputs/agent_stock_pool.csv exists and has required columns
no broker/trading credential files are required
```

- [ ] **Step 2: Verify**

Run:

```bash
python3 scripts/test_backend_smoke.py
```

Expected:
- Exit code `0`.
- Script prints a compact backend readiness summary.

---

### Task 5: Point Agent API At Standard Stock Pool

**Files:**
- Modify: `scripts/agent_api_server.py`

- [ ] **Step 1: Add `agent_stock_pool()` reader**

Read `outputs/agent_stock_pool.json` and fall back to `visual_screener_data.json` only if the standard pool is missing.

- [ ] **Step 2: Add endpoint**

Expose:

```text
GET /api/agent/stock-pool
```

Return:

```json
{
  "meta": {},
  "items": []
}
```

- [ ] **Step 3: Use standard pool for default focus**

In `agent_answer()`, when no stock code is provided, choose the first non-blocked item from `agent_stock_pool.json`.

- [ ] **Step 4: Verify**

Run:

```bash
python3 scripts/agent_api_server.py --port 8766
curl -s 'http://127.0.0.1:8766/api/agent/stock-pool' | python3 -m json.tool | head -40
```

Expected:
- JSON returns `meta` and `items`.
- First item date is `2026-06-22` or later.

