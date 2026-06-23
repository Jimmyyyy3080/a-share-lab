#!/usr/bin/env bash
# 安装稳定版 baostock 每日自动更新 crontab。
# 只写入定时任务，不立即执行；保留用户已有 crontab。

set -euo pipefail

ROOT_DIR="/Users/chenliangyuan/Desktop/ai-butler/a-share-lab"
PIPELINE="${ROOT_DIR}/scripts/daily_stable_baostock_pipeline.sh"
START_MARK="A_SHARE_STABLE_DAILY_BAOSTOCK_START"
END_MARK="A_SHARE_STABLE_DAILY_BAOSTOCK_END"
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

# 删除旧稳定版任务块，保留用户其他 crontab。
awk -v start="${START_MARK}" -v end="${END_MARK}" '
  $0 ~ start { skipping=1; next }
  $0 ~ end { skipping=0; next }
  !skipping { print }
' "${TMP_CURRENT}" > "${TMP_NEW}"

{
  cat "${TMP_NEW}"
  echo "# ${START_MARK}"
  echo "30 18 * * * /bin/bash ${PIPELINE}"
  echo "30 21 * * * /bin/bash ${PIPELINE}"
  echo "# ${END_MARK}"
} | crontab -

echo "已安装稳定版 baostock 每日自动任务。"
echo "执行时段：18:30、21:30。"
echo "当前 crontab："
crontab -l
