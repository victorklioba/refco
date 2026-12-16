#!/usr/bin/env bash
# Вхід в адмінку https://ДОМЕН/admin/ через Google-акаунт (oauth2-proxy + Nginx).
# Запускати на VPS після deploy/install.sh. Повторний запуск безпечний (оновлює налаштування).
#
#   sudo GOOGLE_CLIENT_ID=... GOOGLE_CLIENT_SECRET=... GITHUB_TOKEN=github_pat_... \
#        ADMIN_EMAILS="a@gmail.com,b@gmail.com" bash /opt/refco/deploy/admin-google/setup.sh
#
# Змінні:
#   GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET  OAuth client (тип Web application) з Google Cloud Console,
#                                           Authorized redirect URI: https://ДОМЕН/oauth2/callback
#   GITHUB_TOKEN   fine-grained токен GitHub лише на репозиторій refco, Contents: Read and write
#   ADMIN_EMAILS   кому дозволено вхід, через кому (потім список: /etc/refco/admin-emails.txt)
#   DOMAIN         домен сайту (за замовчуванням refco.com.ua)
# Будь-яку змінну можна пропустити при повторному запуску: залишиться попереднє значення.
set -euo pipefail

O2P_VERSION=7.15.6
declare -A O2P_SHA=(
  [amd64]=91b3e86d9c2de679a516e6696704e3fd1acf67e8b8f7be77b618f086f72fb1f0
  [arm64]=3593e50daa517eaa8f8d0966b95786a61a4cdf491694dc9091b8cd32daa85d56
)
DOMAIN="${DOMAIN:-refco.com.ua}"
SRC="${SRC:-/opt/refco}"
ETC=/etc/refco
CFG=$ETC/oauth2-proxy.cfg
EMAILS=$ETC/admin-emails.txt
SITE_CONF=/etc/nginx/sites-available/refco
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

[ "$(id -u)" -eq 0 ] || { echo "Запустіть через sudo"; exit 1; }
[ -f "$SITE_CONF" ] || { echo "Немає $SITE_CONF: спершу deploy/install.sh"; exit 1; }
mkdir -p "$ETC"

old() { [ -f "$CFG" ] && sed -n "s/^$1 = \"\(.*\)\"$/\1/p" "$CFG" || true; }
GOOGLE_CLIENT_ID="${GOOGLE_CLIENT_ID:-$(old client_id)}"
GOOGLE_CLIENT_SECRET="${GOOGLE_CLIENT_SECRET:-$(old client_secret)}"
COOKIE_SECRET="$(old cookie_secret)"
[ -n "$COOKIE_SECRET" ] || COOKIE_SECRET="$(head -c 32 /dev/urandom | base64 | tr -d '\n' | tr '+/' '-_' | head -c 32)"
if [ -z "${GITHUB_TOKEN:-}" ] && [ -f /etc/nginx/conf.d/refco-admin.conf ]; then
  GITHUB_TOKEN="$(sed -n 's/^ *default "\(.*\)";$/\1/p' /etc/nginx/conf.d/refco-admin.conf)"
fi
[ -n "$GOOGLE_CLIENT_ID" ] && [ -n "$GOOGLE_CLIENT_SECRET" ] || { echo "Потрібні GOOGLE_CLIENT_ID і GOOGLE_CLIENT_SECRET"; exit 1; }
[ -n "${GITHUB_TOKEN:-}" ] || { echo "Потрібен GITHUB_TOKEN"; exit 1; }
case "$GITHUB_TOKEN$GOOGLE_CLIENT_ID$GOOGLE_CLIENT_SECRET" in *\"*|*\\*|*\ *) echo "Недопустимі символи в ключах"; exit 1;; esac

echo "==> oauth2-proxy v$O2P_VERSION"
ARCH=$(dpkg --print-architecture 2>/dev/null || uname -m)
case "$ARCH" in x86_64) ARCH=amd64;; aarch64) ARCH=arm64;; esac
[ -n "${O2P_SHA[$ARCH]:-}" ] || { echo "Архітектура $ARCH не підтримується"; exit 1; }
if ! /usr/local/bin/oauth2-proxy --version 2>/dev/null | grep -q "v$O2P_VERSION"; then
  TMP=$(mktemp -d)
  NAME="oauth2-proxy-v$O2P_VERSION.linux-$ARCH"
  curl -fsSL -o "$TMP/o2p.tgz" "https://github.com/oauth2-proxy/oauth2-proxy/releases/download/v$O2P_VERSION/$NAME.tar.gz"
  echo "${O2P_SHA[$ARCH]}  $TMP/o2p.tgz" | sha256sum -c --quiet
  tar xzf "$TMP/o2p.tgz" -C "$TMP"
  install -m 755 "$TMP/$NAME/oauth2-proxy" /usr/local/bin/oauth2-proxy
  rm -rf "$TMP"
fi
id oauth2-proxy >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin oauth2-proxy

echo "==> Список адмінів $EMAILS"
if [ -n "${ADMIN_EMAILS:-}" ]; then
  echo "$ADMIN_EMAILS" | tr ',; ' '\n\n\n' | sed '/^$/d' | tr 'A-Z' 'a-z' | sort -u > "$EMAILS"
fi
[ -s "$EMAILS" ] || { echo "Список адмінів порожній: вкажіть ADMIN_EMAILS"; exit 1; }
sed 's/^/    /' "$EMAILS"

umask 077
cat > "$CFG" <<EOF
# Згенеровано deploy/admin-google/setup.sh
provider = "google"
client_id = "$GOOGLE_CLIENT_ID"
client_secret = "$GOOGLE_CLIENT_SECRET"
cookie_secret = "$COOKIE_SECRET"
redirect_url = "https://$DOMAIN/oauth2/callback"
http_address = "127.0.0.1:4180"
reverse_proxy = true
trusted_proxy_ips = ["127.0.0.1/32", "::1/128"]
approval_prompt = "auto"
authenticated_emails_file = "$EMAILS"
upstreams = ["static://202"]
set_xauthrequest = true
cookie_name = "_refco_admin"
cookie_secure = true
cookie_samesite = "lax"
cookie_expire = "168h"
cookie_refresh = "1h"
skip_provider_button = true
whitelist_domains = ["$DOMAIN"]
EOF
chown oauth2-proxy:oauth2-proxy "$CFG"
chmod 644 "$EMAILS"
umask 022

cat > /etc/systemd/system/refco-oauth2-proxy.service <<EOF
[Unit]
Description=oauth2-proxy: вхід в адмінку REFCO через Google
After=network-online.target
Wants=network-online.target

[Service]
User=oauth2-proxy
ExecStart=/usr/local/bin/oauth2-proxy --config=$CFG
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable -q refco-oauth2-proxy
systemctl restart refco-oauth2-proxy

echo "==> Nginx"
umask 077
cat > /etc/nginx/conf.d/refco-admin.conf <<EOF
# Згенеровано deploy/admin-google/setup.sh. Токен бота GitHub для адмінки: не показувати нікому.
map "" \$refco_github_token {
    default "$GITHUB_TOKEN";
}
upstream refco_github_api {
    server api.github.com:443;
    keepalive 4;
}
EOF
umask 022
install -m 644 "$HERE/nginx-admin.conf" /etc/nginx/snippets/refco-admin.conf
install -m 644 "$HERE/github-proxy.inc" /etc/nginx/snippets/refco-admin-github-proxy.inc
if ! grep -q 'snippets/refco-admin' "$SITE_CONF"; then
  cp "$SITE_CONF" "$SITE_CONF.bak-$(date +%s)"
  # у кожен server-блок сайту (той, що має root /var/www/refco)
  sed -i 's|^\(\s*\)root /var/www/refco;|&\n\1include /etc/nginx/snippets/refco-admin*.conf;|' "$SITE_CONF"
fi
nginx -t
systemctl reload nginx

echo
echo "Готово. Адмінка: https://$DOMAIN/admin/ (вхід через Google)"
echo "Додати чи прибрати адміна: sudo nano $EMAILS (один e-mail на рядок, перезапуск не потрібен)"
