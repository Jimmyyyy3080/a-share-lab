#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SSH_KEY="${1:-${A_SHARE_LAB_SSH_KEY:-}}"
SERVER="${2:-${A_SHARE_LAB_SERVER:-}}"
REMOTE_DIR="${3:-${A_SHARE_LAB_REMOTE_DIR:-/home/ubuntu/a-share-lab}}"
LOCAL_CACHE="$PROJECT_ROOT/outputs/full_market_recent_price_cache.csv"
REMOTE_CACHE="$REMOTE_DIR/outputs/full_market_recent_price_cache.csv"
REMOTE_INCOMING="$REMOTE_CACHE.incoming"

if [[ -z "$SSH_KEY" || -z "$SERVER" ]]; then
  printf 'Usage: %s <ssh-key-path> <user@host> [remote-dir]\n' "$0" >&2
  exit 2
fi
if [[ ! -f "$SSH_KEY" ]]; then
  printf 'SSH key not found: %s\n' "$SSH_KEY" >&2
  exit 2
fi
if [[ ! -s "$LOCAL_CACHE" ]]; then
  printf 'Local cache not found or empty: %s\n' "$LOCAL_CACHE" >&2
  exit 2
fi

ssh -i "$SSH_KEY" -o BatchMode=yes -o StrictHostKeyChecking=no "$SERVER" "mkdir -p '$REMOTE_DIR/outputs' '$REMOTE_DIR/data'"

rsync -az --partial --progress \
  -e "ssh -i $SSH_KEY -o BatchMode=yes -o StrictHostKeyChecking=no" \
  "$LOCAL_CACHE" "$SERVER:$REMOTE_INCOMING"

LOCAL_SHA="$(shasum -a 256 "$LOCAL_CACHE" | cut -d ' ' -f 1)"
REMOTE_SHA="$(ssh -i "$SSH_KEY" -o BatchMode=yes -o StrictHostKeyChecking=no "$SERVER" "sha256sum '$REMOTE_INCOMING' | cut -d ' ' -f 1")"
if [[ "$LOCAL_SHA" != "$REMOTE_SHA" ]]; then
  printf 'SHA-256 mismatch; incoming cache retained for resume.\n' >&2
  exit 3
fi

ssh -i "$SSH_KEY" -o BatchMode=yes -o StrictHostKeyChecking=no "$SERVER" "mv '$REMOTE_INCOMING' '$REMOTE_CACHE'"

for metadata in "$PROJECT_ROOT/data/stock_basic_cache.csv" "$PROJECT_ROOT/outputs/stock_basic_cache.csv"; do
  if [[ -s "$metadata" ]]; then
    rsync -az --partial \
      -e "ssh -i $SSH_KEY -o BatchMode=yes -o StrictHostKeyChecking=no" \
      "$metadata" "$SERVER:$REMOTE_DIR/data/stock_basic_cache.csv"
    break
  fi
done

printf 'Verified cache deployed: %s\n' "$REMOTE_CACHE"
printf 'SHA-256: %s\n' "$LOCAL_SHA"
