#!/usr/bin/env bash
# 安装 A股日常流水线 crontab。
# 只写入定时任务，不执行流水线；保留用户已有 crontab。

set -euo pipefail

ROOT_DIR="${A_SHARE_LAB_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
PIPELINE="${ROOT_DIR}/scripts/auto_daily_a_share_pipeline.sh"
START_MARK="A_SHARE_DAILY_PIPELINE_START"
END_MARK="A_SHARE_DAILY_PIPELINE_END"
CRON_LINE="0 20 * * * /bin/bash ${PIPELINE}"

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

# 删除旧的同名任务块，保留用户其他 crontab 内容。
awk -v start="${START_MARK}" -v end="${END_MARK}" '
  $0 ~ start { skipping=1; next }
  $0 ~ end { skipping=0; next }
  !skipping { print }
' "${TMP_CURRENT}" > "${TMP_NEW}"

{
  cat "${TMP_NEW}"
  echo "# ${START_MARK}"
  echo "${CRON_LINE}"
  echo "# ${END_MARK}"
} | crontab -

echo "已安装 A股日常流水线 crontab，默认每天 20:00 执行。"
echo "当前 crontab："
crontab -l
