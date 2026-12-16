#!/usr/bin/env bash
# Оновлення сайту на VPS до останньої версії з GitHub (гілка main).
# Після install.sh доступний як команда: sudo refco-update
# --no-fetch  лише скопіювати вже завантажений код у веб-теку
set -euo pipefail

SRC="${SRC:-/opt/refco}"
WEB="${WEB:-/var/www/refco}"
BRANCH="${BRANCH:-main}"

if [ "${1:-}" != "--no-fetch" ]; then
  git -C "$SRC" fetch -q --depth 1 origin "$BRANCH"
  git -C "$SRC" reset -q --hard FETCH_HEAD
fi

mkdir -p "$WEB"
# У веб-теку потрапляє лише сам сайт: без git, службових скриптів і документації.
rsync -a --delete \
  --exclude='.git' --exclude='.nojekyll' --exclude='tools/' \
  --exclude='deploy/' --exclude='docs/' --exclude='README.md' --exclude='CNAME' \
  "$SRC/" "$WEB/"
chown -R www-data:www-data "$WEB" 2>/dev/null || true

echo "$(date '+%F %T') оновлено до $(git -C "$SRC" log -1 --format='%h %s' | cut -c1-90)"
