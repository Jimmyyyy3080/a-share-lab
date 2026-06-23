#!/usr/bin/env bash
# 卸载收盘后多时段自动尝试 crontab。
# 只删除标记块内任务，保留用户其他 crontab。

set -euo pipefail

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

awk -v start="${START_MARK}" -v end="${END_MARK}" '
  $0 ~ start { skipping=1; next }
  $0 ~ end { skipping=0; next }
  !skipping { print }
' "${TMP_CURRENT}" > "${TMP_NEW}"

crontab "${TMP_NEW}"

echo "已卸载 A股收盘后自动任务标记块。"
echo "当前 crontab："
crontab -l || true
