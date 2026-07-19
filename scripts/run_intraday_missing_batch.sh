#!/usr/bin/env bash
# 分批补齐全市场 5/15/30/60 分钟线；带锁防止 cron 重叠。

set -euo pipefail

ROOT_DIR="${A_SHARE_LAB_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
LOG_DIR="${ROOT_DIR}/logs"
LOCK_DIR="${ROOT_DIR}/outputs/intraday_missing_batch.lock"
LOG_FILE="${LOG_DIR}/intraday_missing_batch_$(date +%F).log"
HISTORY_PID_FILE="${ROOT_DIR}/outputs/history_backfill_active.pid"
HISTORY_STATUS_FILE="${ROOT_DIR}/outputs/history_backfill_status_20220101_20250727.json"

mkdir -p "${LOG_DIR}" "${ROOT_DIR}/outputs"
cd "${ROOT_DIR}"

if [[ -f "${HISTORY_PID_FILE}" ]] && ps -p "$(cat "${HISTORY_PID_FILE}")" >/dev/null 2>&1; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] history backfill is running, skip intraday batch." >> "${LOG_FILE}"
  exit 0
fi

if [[ -f "${HISTORY_STATUS_FILE}" ]] && "${PYTHON_BIN:-python3}" - "${HISTORY_STATUS_FILE}" <<'PY'
import json
import sys
from pathlib import Path
try:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
except Exception:
    raise SystemExit(1)
raise SystemExit(0 if int(data.get("remaining_symbols") or 0) > 0 else 1)
PY
then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] history backfill has remaining symbols, skip intraday batch." >> "${LOG_FILE}"
  exit 0
fi

if ! mkdir "${LOCK_DIR}" 2>/dev/null; then
  LOCK_PID=""
  [[ -f "${LOCK_DIR}/pid" ]] && LOCK_PID="$(cat "${LOCK_DIR}/pid" 2>/dev/null || true)"
  if [[ -n "${LOCK_PID}" ]] && ps -p "${LOCK_PID}" >/dev/null 2>&1; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] intraday batch already running, skip. pid=${LOCK_PID}" >> "${LOG_FILE}"
    exit 0
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] remove stale intraday lock. pid=${LOCK_PID:-unknown}" >> "${LOG_FILE}"
  rm -rf "${LOCK_DIR}"
  if ! mkdir "${LOCK_DIR}" 2>/dev/null; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] intraday lock recreated by another process, skip." >> "${LOG_FILE}"
    exit 0
  fi
fi
echo "$$" > "${LOCK_DIR}/pid"
trap 'rm -f "${LOCK_DIR}/pid"; rmdir "${LOCK_DIR}" 2>/dev/null || true' EXIT

if [[ -f "${ROOT_DIR}/.venv/bin/activate" ]]; then
  # shellcheck source=/dev/null
  source "${ROOT_DIR}/.venv/bin/activate"
fi

PYTHON_BIN="${PYTHON_BIN:-python3}"
{
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] start intraday missing batch"
  "${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/intraday_missing_batch.py" --batch-size "${INTRADAY_BATCH_SIZE:-40}" --days "${INTRADAY_DAYS:-365}" --sleep "${INTRADAY_SLEEP:-0.03}" --import-timeout "${INTRADAY_IMPORT_TIMEOUT:-1800}"
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] end intraday missing batch"
} >> "${LOG_FILE}" 2>&1
