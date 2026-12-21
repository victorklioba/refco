#!/usr/bin/env bash
# Оновлення сайту на VPS до останньої версії з GitHub (гілка main).
# Після install.sh доступний як команда: sudo refco-update
# --no-fetch  лише скопіювати вже завантажений код у веб-теку
set -euo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin  # у cron короткий PATH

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
# Символічні посилання не копіюються: через них можна було б віддати назовні файли сервера.
rsync -a --no-links --delete --delete-excluded \
  --exclude='.git' --exclude='.github' --exclude='.gitignore' --exclude='/content/' --exclude='.nojekyll' --exclude='/tools/' \
  --exclude='/deploy/' --exclude='/docs/' --exclude='README.md' --exclude='CNAME' \
  "$SRC/" "$WEB/"
# Nginx лише читає сайт, писати у веб-теку може тільки root
chown -R root:root "$WEB"
chmod -R u=rwX,go=rX "$WEB"

# Код з репозиторію не запускається від root: редактор адмінки чи витік токена бота
# не мають давати доступ до сервера. Тому окремий користувач без прав.
RUN_AS=refco-sync
STATE=/var/lib/refco
if ! id "$RUN_AS" >/dev/null 2>&1; then
  useradd --system --no-create-home --shell /usr/sbin/nologin "$RUN_AS"
fi
install -d -m 755 -o "$RUN_AS" "$STATE"
chown -R "$RUN_AS" "$STATE"

# Повідомити Bing/IndexNow про нові й змінені сторінки (вимкнути: INDEXNOW=0)
if [ "${INDEXNOW:-1}" = "1" ] && command -v python3 >/dev/null; then
  (cd / && runuser -u "$RUN_AS" -- env -i PATH=/usr/bin:/bin LANG=C.UTF-8 \
    timeout 120 python3 -I "$SRC/tools/seo/indexnow.py" --web "$WEB") || true
fi

echo "$(date '+%F %T') оновлено до $(git -C "$SRC" log -1 --format='%h %s' | cut -c1-90)"
