#!/usr/bin/env bash
# 极速行情更新与新鲜度报告入口。
# 本脚本不修改 Sequoia-X 核心代码，不写入 Sequoia-X 数据库，不做自动交易。

set -euo pipefail

ROOT_DIR="${A_SHARE_LAB_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
cd "${ROOT_DIR}"

if [[ -f "${ROOT_DIR}/.venv/bin/activate" ]]; then
  # shellcheck source=/dev/null
  source "${ROOT_DIR}/.venv/bin/activate"
fi

PYTHON_BIN="${PYTHON_BIN:-python}"

"${PYTHON_BIN}" "${ROOT_DIR}/scripts/update_market_daily_fast.py" --source auto --days 3 --resume
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/check_data_freshness.py"

echo "极速更新报告：${ROOT_DIR}/outputs/daily_fast_update_report.md"
echo "AkShare 快照报告：${ROOT_DIR}/outputs/akshare_latest_snapshot_report.md"
echo "数据新鲜度报告：${ROOT_DIR}/outputs/data_freshness.md"
