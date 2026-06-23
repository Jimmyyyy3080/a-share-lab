#!/usr/bin/env bash
# 卸载稳定版 baostock 每日自动更新 crontab。
# 只删除标记块内任务，保留用户其他 crontab。

set -euo pipefail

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

awk -v start="${START_MARK}" -v end="${END_MARK}" '
  $0 ~ start { skipping=1; next }
  $0 ~ end { skipping=0; next }
  !skipping { print }
' "${TMP_CURRENT}" > "${TMP_NEW}"

crontab "${TMP_NEW}"

echo "已卸载稳定版 baostock 每日自动任务。"
echo "当前 crontab："
crontab -l || true
