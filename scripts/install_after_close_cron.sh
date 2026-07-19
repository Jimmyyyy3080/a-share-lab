#!/usr/bin/env bash
# 安装收盘后多时段自动尝试 crontab。
# 只写入定时任务，不执行流水线；保留用户已有 crontab。

set -euo pipefail

ROOT_DIR="${A_SHARE_LAB_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
PIPELINE="${ROOT_DIR}/scripts/after_close_auto_pipeline.sh"
START_MARK="A_SHARE_AFTER_CLOSE_START"
END_MARK="A_SHARE_AFTER_CLOSE_END"
TMP_CURRENT="$(mktemp)"
TMP_NEW="$(mktemp)"

cleanup() {
  rm -f "${TMP_CURRENT}" "${TMP_NEW}"
}
trap cleanup EXIT

if crontab -l > "${TMP_CURRENT}" 2>/dev/null; then
  :
else
  : > "${TMP_CURRENT}"
fi

# 删除旧的收盘后自动任务块，保留用户其他 crontab 内容。
awk -v start="${START_MARK}" -v end="${END_MARK}" '
  $0 ~ start { skipping=1; next }
  $0 ~ end { skipping=0; next }
  !skipping { print }
' "${TMP_CURRENT}" > "${TMP_NEW}"

{
  cat "${TMP_NEW}"
  echo "# ${START_MARK}"
  echo "40 15 * * * /bin/bash ${PIPELINE}"
  echo "30 16 * * * /bin/bash ${PIPELINE}"
  echo "30 17 * * * /bin/bash ${PIPELINE}"
  echo "30 18 * * * /bin/bash ${PIPELINE}"
  echo "0 20 * * * /bin/bash ${PIPELINE}"
  echo "# ${END_MARK}"
} | crontab -

echo "已安装 A股收盘后多时段自动尝试任务。"
echo "执行时段：15:40、16:30、17:30、18:30、20:00。"
echo "当前 crontab："
crontab -l
