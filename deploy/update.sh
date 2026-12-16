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
  # cron запускає це кожні 5 хвилин: якщо нових комітів немає, нічого не робимо
  if [ "$(git -C "$SRC" rev-parse HEAD)" = "$(git -C "$SRC" rev-parse FETCH_HEAD)" ] && [ -f "$WEB/index.html" ] && [ "${FORCE:-0}" != "1" ]; then
    exit 0
  fi
  git -C "$SRC" reset -q --hard FETCH_HEAD
fi

mkdir -p "$WEB"
# У веб-теку потрапляє лише сам сайт: без git, службових скриптів і документації.
rsync -a --delete \
  --exclude='.git' --exclude='.nojekyll' --exclude='tools/' \
  --exclude='deploy/' --exclude='docs/' --exclude='README.md' --exclude='CNAME' \
  "$SRC/" "$WEB/"
chown -R www-data:www-data "$WEB" 2>/dev/null || true

# Повідомити Bing/IndexNow про нові й змінені сторінки (вимкнути: INDEXNOW=0)
if [ "${INDEXNOW:-1}" = "1" ] && command -v python3 >/dev/null; then
  python3 "$SRC/tools/seo/indexnow.py" --web "$WEB" || true
fi

echo "$(date '+%F %T') оновлено до $(git -C "$SRC" log -1 --format='%h %s' | cut -c1-90)"
