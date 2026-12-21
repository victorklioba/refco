#!/usr/bin/env bash
# Перше встановлення сайту REFCO Україна на VPS (Ubuntu 22.04/24.04, Debian 12).
# Запуск на VPS від root або через sudo:
#
#   curl -fsSL https://raw.githubusercontent.com/victorklioba/refco/main/deploy/install.sh \
#     | sudo DOMAIN=refco.com.ua EMAIL=you@example.com bash
#
# Змінні:
#   DOMAIN       домен сайту без www (порожньо: сайт відкривається за IP, без HTTPS)
#   EMAIL        e-mail для Let's Encrypt (потрібен разом з DOMAIN)
#   WWW=0        не додавати www.DOMAIN (за замовчуванням додається)
#   AUTO_UPDATE=1  кожні 5 хвилин підтягувати свіжу версію з GitHub (cron)
#   REPO, BRANCH джерело коду (за замовчуванням victorklioba/refco, main)
set -euo pipefail

DOMAIN="${DOMAIN:-}"
EMAIL="${EMAIL:-}"
WWW="${WWW:-1}"
AUTO_UPDATE="${AUTO_UPDATE:-0}"
REPO="${REPO:-https://github.com/victorklioba/refco.git}"
BRANCH="${BRANCH:-main}"
SRC=/opt/refco
WEB=/var/www/refco
CONF=/etc/nginx/sites-available/refco

[ "$(id -u)" -eq 0 ] || { echo "Запустіть через sudo"; exit 1; }
if [ -n "$DOMAIN" ] && [ -z "$EMAIL" ]; then
  echo "Для HTTPS вкажіть EMAIL=... разом з DOMAIN=..."; exit 1
fi

echo "==> Пакети: nginx, git, rsync${DOMAIN:+, certbot}"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q nginx git rsync ${DOMAIN:+certbot python3-certbot-nginx}

echo "==> Код сайту в $SRC (~600 МБ, кілька хвилин)"
if [ -d "$SRC/.git" ]; then
  git -C "$SRC" fetch -q --depth 1 origin "$BRANCH"
  git -C "$SRC" reset -q --hard FETCH_HEAD
else
  git clone -q --depth 1 --branch "$BRANCH" "$REPO" "$SRC"
fi

echo "==> Скрипт оновлення /usr/local/bin/refco-update"
install -m 755 "$SRC/deploy/update.sh" /usr/local/bin/refco-update
/usr/local/bin/refco-update --no-fetch

echo "==> Nginx"
NAMES="_"
if [ -n "$DOMAIN" ]; then
  NAMES="$DOMAIN"; [ "$WWW" = "1" ] && NAMES="$DOMAIN www.$DOMAIN"
fi
install -m 644 "$SRC/deploy/nginx/refco-headers.inc" "$SRC/deploy/nginx/refco-realip.inc" /etc/nginx/snippets/
sed "s/__SERVER_NAME__/$NAMES/" "$SRC/deploy/nginx-refco.conf" > "$CONF"
ln -sf "$CONF" /etc/nginx/sites-enabled/refco
[ -z "$DOMAIN" ] && rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl enable --now nginx
systemctl reload nginx

if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow 'Nginx Full' >/dev/null
fi

if [ -n "$DOMAIN" ]; then
  echo "==> HTTPS (Let's Encrypt). DNS-записи A для $NAMES мають уже вказувати на цей сервер"
  CERT_ARGS=(-d "$DOMAIN"); [ "$WWW" = "1" ] && CERT_ARGS+=(-d "www.$DOMAIN")
  certbot --nginx "${CERT_ARGS[@]}" -m "$EMAIL" --agree-tos -n --redirect
fi

if [ "$AUTO_UPDATE" = "1" ]; then
  echo "*/5 * * * * root /usr/local/bin/refco-update >> /var/log/refco-update.log 2>&1" > /etc/cron.d/refco-update
  echo "==> Автооновлення кожні 5 хвилин увімкнено (/etc/cron.d/refco-update)"
fi

IP=$(hostname -I 2>/dev/null | awk '{print $1}')
echo
echo "Готово. Сайт: ${DOMAIN:+https://$DOMAIN/}${DOMAIN:-http://$IP/}"
echo "Оновити до свіжої версії з GitHub: sudo refco-update"
