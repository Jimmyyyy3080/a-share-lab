#!/usr/bin/env bash
# Cron-safe wrapper for the stable daily baostock pipeline.

set -euo pipefail

ROOT_DIR="${A_SHARE_LAB_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
LOCK_DIR="${ROOT_DIR}/outputs/stable_daily.lock"
TIMEOUT_SECONDS="${STABLE_DAILY_TIMEOUT_SECONDS:-18000}"
LOG_DIR="${ROOT_DIR}/logs"
SAFE_LOG_FILE="${LOG_DIR}/stable_daily_safe_$(date +%F).log"

cd "${ROOT_DIR}"
mkdir -p "${LOG_DIR}" "${ROOT_DIR}/outputs"
PYTHON_BIN="${PYTHON_BIN:-python3}"
exec >> "${SAFE_LOG_FILE}" 2>&1

exec "${PYTHON_BIN}" "${ROOT_DIR}/scripts/cron_safe_runner.py" \
  --lock-dir "${LOCK_DIR}" \
  --timeout "${TIMEOUT_SECONDS}" \
  -- \
  /bin/bash "${ROOT_DIR}/scripts/daily_stable_baostock_pipeline.sh"
