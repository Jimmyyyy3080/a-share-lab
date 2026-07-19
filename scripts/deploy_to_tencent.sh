#!/bin/bash
# ============================================================
# 部署 QQ选股机器人 到腾讯云服务器
# 用法: ./scripts/deploy_to_tencent.sh <ssh_key_path> <user@host> [remote_dir]
# 也可通过 A_SHARE_LAB_SSH_KEY / A_SHARE_LAB_SERVER 配置
# ============================================================

set -euo pipefail

SSH_KEY="${1:-${A_SHARE_LAB_SSH_KEY:-}}"
SERVER="${2:-${A_SHARE_LAB_SERVER:-}}"
REMOTE_DIR="${3:-${A_SHARE_LAB_REMOTE_DIR:-/home/ubuntu/a-share-lab}}"
REMOTE_VENV="${A_SHARE_LAB_REMOTE_VENV:-/home/ubuntu/venv/qq_bot/bin/activate}"

if [[ -z "$SSH_KEY" || -z "$SERVER" ]]; then
  printf 'Usage: %s <ssh-key-path> <user@host> [remote-dir]\n' "$0" >&2
  exit 2
fi

echo "=== 1. 同步项目代码（排除大文件） ==="
rsync -avz \
  -e "ssh -i $SSH_KEY -o StrictHostKeyChecking=no" \
  --exclude='.git' \
  --exclude='.venv' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='.DS_Store' \
  --exclude='outputs/full_market_recent_price_cache.csv' \
  --exclude='outputs/*.docx' \
  --exclude='outputs/*.md' \
  --exclude='web/' \
  --exclude='repos/' \
  --exclude='logs/' \
  --exclude='.playwright-cli' \
  --exclude='github-skills/' \
  --exclude='Sequoia-X/' \
  --exclude='tasks/' \
  --exclude='tests/' \
  --exclude='data/' \
  "$(dirname "$0")/.."/ "$SERVER:$REMOTE_DIR/"

echo "=== 2. 部署 systemd 服务文件 ==="
ssh -i "$SSH_KEY" "$SERVER" "
sudo cp $REMOTE_DIR/napcat.service.template /etc/systemd/system/qq-napcat.service 2>/dev/null || true
sudo cp $REMOTE_DIR/qq-bot.service.template /etc/systemd/system/qq-bot.service 2>/dev/null || true
"

echo "=== 3. 安装 Python 依赖 ==="
ssh -i "$SSH_KEY" "$SERVER" "
source $REMOTE_VENV && pip install -r $REMOTE_DIR/qq_bot/requirements.txt --quiet
"

echo "=== 4. 创建数据目录 ==="
ssh -i "$SSH_KEY" "$SERVER" "
mkdir -p $REMOTE_DIR/outputs $REMOTE_DIR/data $REMOTE_DIR/qq_bot/data
"

echo ""
echo "=== ✅ 部署完成 ==="
echo ""
echo "后续步骤(在服务器上执行)："
echo "  1. 运行 NapCat 扫码登录 QQ"
echo "     cd /home/ubuntu/Napcat && bash ./napcat.sh"
echo ""
echo "  2. 测试机器人（debug模式，不依赖NapCat连接）"
echo "     ssh -i $SSH_KEY $SERVER"
echo "     source $REMOTE_VENV"
echo "     cd $REMOTE_DIR && python -c \"from qq_bot.bot import main; main(debug=True, run_forever=False)\""
echo ""
echo "  3. 启动正式服务"
echo "     sudo systemctl daemon-reload"
echo "     sudo systemctl enable qq-napcat qq-bot"
echo "     sudo systemctl start qq-napcat"
echo "     # 扫码登录 NapCat 后启动机器人"
echo "     sudo systemctl start qq-bot"
