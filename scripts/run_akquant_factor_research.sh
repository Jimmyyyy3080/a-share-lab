#!/usr/bin/env bash
# AKQuant 独立因子研究一键脚本。
# 本脚本不接日报主流程，不接自动交易，不做实盘下单。

set -euo pipefail

ROOT_DIR="${A_SHARE_LAB_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
cd "${ROOT_DIR}"

if [[ -f "${ROOT_DIR}/.venv/bin/activate" ]]; then
  # shellcheck source=/dev/null
  source "${ROOT_DIR}/.venv/bin/activate"
fi

PYTHON_BIN="${PYTHON_BIN:-python}"

echo "[AKQuant Factor] 使用 Python：$(${PYTHON_BIN} --version 2>&1)"
echo "[AKQuant Factor] 开始检查 AKQuant 环境..."
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/akquant_env_check.py"

echo "[AKQuant Factor] 开始计算独立多因子评分..."
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/akquant_factor_adapter.py"

echo "[AKQuant Factor] 完成。报告路径："
echo "  - ${ROOT_DIR}/outputs/akquant_env_report.md"
echo "  - ${ROOT_DIR}/outputs/akquant_factor_report.md"
echo "  - ${ROOT_DIR}/outputs/akquant_factor_scores.csv"
echo
echo "边界声明：本脚本不构成投资建议，不做自动交易，不做实盘下单，不调用真实账户。"
