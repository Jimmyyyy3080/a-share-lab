#!/usr/bin/env bash
# 分批回补 2022-01-01 到当前主缓存起点前的全市场日线。

set -euo pipefail

ROOT_DIR="${A_SHARE_LAB_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
LOG_DIR="${ROOT_DIR}/logs"
LOCK_DIR="${ROOT_DIR}/outputs/history_backfill_2022.lock"
PID_FILE="${ROOT_DIR}/outputs/history_backfill_active.pid"
LOG_FILE="${LOG_DIR}/history_backfill_2022_$(date +%F).log"

mkdir -p "${LOG_DIR}" "${ROOT_DIR}/outputs"
cd "${ROOT_DIR}"

if [[ -f "${ROOT_DIR}/outputs/history_backfill_status_20220101_20250727.json" ]]; then
  if "${PYTHON_BIN:-python3}" - "${ROOT_DIR}/outputs/history_backfill_status_20220101_20250727.json" <<'PY'
import json
import sys
from pathlib import Path
try:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
except Exception:
    raise SystemExit(1)
raise SystemExit(0 if data.get("merged") else 1)
PY
  then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] history already merged, skip." >> "${LOG_FILE}"
    exit 0
  fi
fi

if ! mkdir "${LOCK_DIR}" 2>/dev/null; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] history backfill already running, skip." >> "${LOG_FILE}"
  exit 0
fi
trap 'rm -f "${PID_FILE}"; rmdir "${LOCK_DIR}" 2>/dev/null || true' EXIT
echo "$$" > "${PID_FILE}"

if [[ -f "${ROOT_DIR}/.venv/bin/activate" ]]; then
  # shellcheck source=/dev/null
  source "${ROOT_DIR}/.venv/bin/activate"
fi

PYTHON_BIN="${PYTHON_BIN:-python3}"
{
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] start history backfill 2022 batch"
  "${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/backfill_full_market_history.py" \
    --start-date "${HISTORY_START_DATE:-2022-01-01}" \
    --end-date "${HISTORY_END_DATE:-2025-07-27}" \
    --resume \
    --merge \
    --batch-size "${HISTORY_BATCH_SIZE:-40}" \
    --sleep "${HISTORY_SLEEP:-0.05}"
  if "${PYTHON_BIN}" - "${ROOT_DIR}/outputs/history_backfill_status_20220101_20250727.json" <<'PY'
import json
import sys
from pathlib import Path
try:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
except Exception:
    raise SystemExit(1)
raise SystemExit(0 if data.get("merged") else 1)
PY
  then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] history merged, rebuild visual dashboard data"
    "${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/build_visual_dashboard_data.py"
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] end history backfill 2022 batch"
} >> "${LOG_FILE}" 2>&1
