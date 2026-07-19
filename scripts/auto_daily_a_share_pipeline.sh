#!/usr/bin/env bash
# A股日常自动流水线。
# 本脚本只做数据更新、报告生成和本地回测验证；不接入自动交易，不做实盘下单。

set -euo pipefail

ROOT_DIR="${A_SHARE_LAB_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
TODAY="$(date +%F)"
LOG_DIR="${ROOT_DIR}/logs"
LOG_FILE="${LOG_DIR}/auto_daily_a_share_${TODAY}.log"

mkdir -p "${LOG_DIR}"
cd "${ROOT_DIR}"

# 同时输出到终端和日志文件，方便 cron 后排查。
exec > >(tee -a "${LOG_FILE}") 2>&1

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"
}

if [[ -f "${ROOT_DIR}/.venv/bin/activate" ]]; then
  # shellcheck source=/dev/null
  source "${ROOT_DIR}/.venv/bin/activate"
fi

PYTHON_BIN="${PYTHON_BIN:-python}"
REPORT_DOCX="${ROOT_DIR}/outputs/a_share_daily_report_${TODAY}.docx"

log "开始 A股日常流水线。"
log "项目目录：${ROOT_DIR}"
log "日志文件：${LOG_FILE}"
log "Python：$(${PYTHON_BIN} --version 2>&1)"

log "步骤 1/4：极速日常行情增量更新。"
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/update_market_daily_fast.py" --source auto --days 3 --resume

log "步骤 2/4：数据新鲜度检查。"
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/check_data_freshness.py"

log "步骤 3/4：生成完整日报（跳过 Telegram，Sequoia-X 离线安全模式）。"
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" "${ROOT_DIR}/scripts/daily_a_share_report.sh"

log "步骤 4/4：运行 RQAlpha / 本地组合回测 pipeline（失败不影响主流程）。"
if NO_OPEN=1 RQALPHA_UPDATE_BUNDLE_TIMEOUT="${RQALPHA_UPDATE_BUNDLE_TIMEOUT:-30}" "${ROOT_DIR}/scripts/run_rqalpha_backtest_pipeline.sh"; then
  log "RQAlpha / 本地组合回测 pipeline 已完成。"
else
  log "RQAlpha / 本地组合回测 pipeline 失败；已继续保留日报结果，请查看对应报告。"
fi

log "流水线完成。"
log "输出路径："
log "- 日志：${LOG_FILE}"
log "- 极速更新报告：${ROOT_DIR}/outputs/daily_fast_update_report.md"
log "- 数据新鲜度报告：${ROOT_DIR}/outputs/data_freshness.md"
log "- Word 日报：${REPORT_DOCX}"
log "- RQAlpha 报告：${ROOT_DIR}/outputs/rqalpha_backtest_report.md"
log "- 本地组合回测报告：${ROOT_DIR}/outputs/local_signal_portfolio_backtest.md"

cat <<EOF

日常流水线已结束。
- 日志路径：${LOG_FILE}
- daily_fast_update_report.md：${ROOT_DIR}/outputs/daily_fast_update_report.md
- data_freshness.md：${ROOT_DIR}/outputs/data_freshness.md
- Word 日报：${REPORT_DOCX}
- rqalpha_backtest_report.md：${ROOT_DIR}/outputs/rqalpha_backtest_report.md
- local_signal_portfolio_backtest.md：${ROOT_DIR}/outputs/local_signal_portfolio_backtest.md

边界声明：本流水线不构成投资建议，不做自动交易，不做实盘下单，不调用真实账户。
EOF
