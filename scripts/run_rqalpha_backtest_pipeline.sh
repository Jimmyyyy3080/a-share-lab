#!/usr/bin/env bash
# RQAlpha 本地历史回测一键检测与适配流程。
# 本脚本不接入自动交易，不做实盘下单，不调用真实账户，不发送 Telegram。

set -euo pipefail

ROOT_DIR="${A_SHARE_LAB_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
cd "${ROOT_DIR}"

if [[ -f "${ROOT_DIR}/.venv/bin/activate" ]]; then
  # 优先激活项目虚拟环境；RQAlpha 自身仍由脚本自动检测 repos/rqalpha/.venv。
  # shellcheck source=/dev/null
  source "${ROOT_DIR}/.venv/bin/activate"
fi

PYTHON_BIN="${PYTHON_BIN:-python}"

echo "[RQAlpha Pipeline] 使用 Python：$(${PYTHON_BIN} --version 2>&1)"
echo "[RQAlpha Pipeline] 开始检测 RQAlpha 环境并尝试 update-bundle..."
if "${PYTHON_BIN}" "${ROOT_DIR}/scripts/rqalpha_env_setup.py"; then
  echo "[RQAlpha Pipeline] 环境检测完成。"
else
  echo "[RQAlpha Pipeline] 环境检测脚本返回失败，但会继续生成回测适配报告。"
fi

echo "[RQAlpha Pipeline] 开始生成 RQAlpha 信号组合策略、配置与回测状态..."
if "${PYTHON_BIN}" "${ROOT_DIR}/scripts/rqalpha_signal_backtest_adapter.py"; then
  echo "[RQAlpha Pipeline] RQAlpha 适配器运行完成。"
else
  echo "[RQAlpha Pipeline] RQAlpha 适配器返回失败，请查看报告。"
fi

RQALPHA_ACTUAL_RUN="$("${PYTHON_BIN}" - <<'PY'
import json
from pathlib import Path
p = Path("outputs/rqalpha_backtest_status.json")
if not p.exists():
    print("0")
else:
    d = json.loads(p.read_text(encoding="utf-8"))
    run = d.get("run") or {}
    print("1" if run.get("attempted") and run.get("success") else "0")
PY
)"

LOCAL_BACKTEST_GENERATED="0"
if [[ "${RQALPHA_ACTUAL_RUN}" != "1" ]]; then
  echo "[RQAlpha Pipeline] RQAlpha 未实际运行，开始生成本地 CSV 简化组合回测..."
  if "${PYTHON_BIN}" "${ROOT_DIR}/scripts/local_signal_portfolio_backtest.py"; then
    LOCAL_BACKTEST_GENERATED="1"
    echo "[RQAlpha Pipeline] 本地简化组合回测已生成。"
  else
    echo "[RQAlpha Pipeline] 本地简化组合回测失败，请查看 outputs/local_signal_portfolio_backtest.md。"
  fi
fi

echo "[RQAlpha Pipeline] RQAlpha 是否实际运行：$([[ "${RQALPHA_ACTUAL_RUN}" == "1" ]] && echo "是" || echo "否")"
if [[ "${RQALPHA_ACTUAL_RUN}" != "1" ]]; then
  echo "[RQAlpha Pipeline] 是否生成本地简化组合回测：$([[ "${LOCAL_BACKTEST_GENERATED}" == "1" ]] && echo "是" || echo "否")"
fi

echo "[RQAlpha Pipeline] 报告位置："
echo "  - ${ROOT_DIR}/outputs/rqalpha_env_setup_report.md"
echo "  - ${ROOT_DIR}/outputs/rqalpha_backtest_report.md"
echo "  - ${ROOT_DIR}/outputs/local_signal_portfolio_backtest.md"

if [[ "${NO_OPEN:-0}" == "1" ]]; then
  echo "[RQAlpha Pipeline] NO_OPEN=1，跳过自动打开报告。"
elif command -v open >/dev/null 2>&1; then
  open "${ROOT_DIR}/outputs/rqalpha_env_setup_report.md" || true
  open "${ROOT_DIR}/outputs/rqalpha_backtest_report.md" || true
  if [[ -f "${ROOT_DIR}/outputs/local_signal_portfolio_backtest.md" ]]; then
    open "${ROOT_DIR}/outputs/local_signal_portfolio_backtest.md" || true
  fi
else
  echo "[RQAlpha Pipeline] 当前系统没有 open 命令，请手动查看上述 Markdown 报告。"
fi
