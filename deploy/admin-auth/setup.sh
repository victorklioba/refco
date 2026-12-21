#!/usr/bin/env bash
# Вхід в адмінку https://ДОМЕН/admin/ за логіном і паролем.
# Запускати на VPS після deploy/install.sh. Повторний запуск безпечний (оновлює налаштування).
#
#   sudo GITHUB_TOKEN=github_pat_... ADMIN_LOGIN=логін bash /opt/refco/deploy/admin-auth/setup.sh
#
# Змінні:
#   GITHUB_TOKEN  fine-grained токен GitHub лише на репозиторій refco, Contents: Read and write.
#                 При повторному запуску можна не вказувати: залишиться попередній.
#   ADMIN_LOGIN   (необов'язково) створити адміна з цим логіном: скрипт попросить пароль.
# Далі адміни керуються командою refco-admin-passwd (add / del / list).
set -euo pipefail

SRC="${SRC:-/opt/refco}"
ETC=/etc/refco
SITE_CONF=/etc/nginx/sites-available/refco
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP=/usr/local/lib/refco/refco-admin-auth.py

[ "$(id -u)" -eq 0 ] || { echo "Запустіть через sudo"; exit 1; }
[ -f "$SITE_CONF" ] || { echo "Немає $SITE_CONF: спершу deploy/install.sh"; exit 1; }
command -v python3 >/dev/null || apt-get install -y -q python3

if [ -z "${GITHUB_TOKEN:-}" ] && [ -f /etc/nginx/conf.d/refco-admin.conf ]; then
  GITHUB_TOKEN="$(sed -n 's/^ *default "\(.*\)";$/\1/p' /etc/nginx/conf.d/refco-admin.conf)"
fi
[ -n "${GITHUB_TOKEN:-}" ] || { echo "Потрібен GITHUB_TOKEN"; exit 1; }
case "$GITHUB_TOKEN" in *\"*|*\\*|*\ *|*\;*) echo "Недопустимі символи в токені"; exit 1;; esac

# Попередній варіант (вхід через Google), якщо його встановлювали
if systemctl list-unit-files refco-oauth2-proxy.service >/dev/null 2>&1; then
  systemctl disable --now refco-oauth2-proxy 2>/dev/null || true
  rm -f /etc/systemd/system/refco-oauth2-proxy.service
fi

echo "==> Сервіс входу refco-admin-auth"
id refco-admin >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin refco-admin
install -d -m 750 -o root -g refco-admin "$ETC"
install -D -m 755 "$HERE/refco-admin-auth.py" "$APP"
if [ ! -f "$ETC/admin-auth.secret" ]; then
  (umask 027; head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$ETC/admin-auth.secret")
fi
[ -f "$ETC/admin-users.json" ] || echo '{}' > "$ETC/admin-users.json"
chown root:refco-admin "$ETC/admin-auth.secret" "$ETC/admin-users.json"
chmod 640 "$ETC/admin-auth.secret" "$ETC/admin-users.json"

cat > /usr/local/bin/refco-admin-passwd <<EOF
#!/bin/sh
# Адміни сайту: refco-admin-passwd add <логін> | del <логін> | list
[ "\$(id -u)" -eq 0 ] || { echo "Запустіть через sudo"; exit 1; }
exec python3 $APP "\$@"
EOF
chmod 755 /usr/local/bin/refco-admin-passwd

cat > /etc/systemd/system/refco-admin-auth.service <<EOF
[Unit]
Description=Вхід в адмінку REFCO за логіном і паролем
After=network.target

[Service]
User=refco-admin
Group=refco-admin
ExecStart=/usr/bin/python3 $APP serve
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadOnlyPaths=$ETC
CapabilityBoundingSet=
PrivateDevices=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
RestrictSUIDSGID=true
LockPersonality=true
MemoryMax=256M

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable -q refco-admin-auth
systemctl restart refco-admin-auth

echo "==> Nginx"
(umask 077; cat > /etc/nginx/conf.d/refco-admin.conf <<EOF
# Згенеровано deploy/admin-auth/setup.sh. Токен бота GitHub для адмінки: не показувати нікому.
map "" \$refco_github_token {
    default "$GITHUB_TOKEN";
}
upstream refco_github_api {
    server api.github.com:443;
    keepalive 4;
}
# що адмінці дозволено робити через REST API GitHub (0 = дозволено)
map "\$request_method:\$uri" \$refco_gh_deny {
    default 1;
    "~^(GET|HEAD):" 0;
    "~^POST:/admin-api/github/api/v3/repos/victorklioba/refco/(git/(blobs|trees|commits)|dispatches)\$" 0;
    "~^PATCH:/admin-api/github/api/v3/repos/victorklioba/refco/git/refs/heads/main\$" 0;
}
# шлях до GitHub без змін: \$1 у rewrite кодує його повторно (%3A -> %253A)
map \$request_uri \$refco_gh_path {
    default "";
    "~^/admin-api/github/api/v3(?<refco_gh_p>/repos/victorklioba/refco(?:/[^?]*)?)(?:\?|\$)" \$refco_gh_p;
}
# ліміт лише на надсилання форми входу (POST), не на її відкриття
map \$request_method \$refco_admin_login_key {
    POST \$binary_remote_addr;
    default "";
}
limit_req_zone \$refco_admin_login_key zone=refco_admin_login:1m rate=10r/m;
EOF
)
install -m 644 "$HERE/nginx-admin.conf" /etc/nginx/snippets/refco-admin.conf
install -m 644 "$HERE/github-proxy.inc" /etc/nginx/snippets/refco-admin-github-proxy.inc
if ! grep -q 'snippets/refco-admin' "$SITE_CONF"; then
  cp "$SITE_CONF" "$SITE_CONF.bak-$(date +%s)"
  # у кожен server-блок сайту (той, що має root /var/www/refco)
  sed -i 's|^\(\s*\)root /var/www/refco;|&\n\1include /etc/nginx/snippets/refco-admin*.conf;|' "$SITE_CONF"
fi
nginx -t
systemctl reload nginx

if [ -n "${ADMIN_LOGIN:-}" ]; then
  echo "==> Адмін $ADMIN_LOGIN"
  /usr/local/bin/refco-admin-passwd add "$ADMIN_LOGIN" < /dev/tty
fi

echo
echo "Готово. Адмінка: https://$(grep -m1 -o 'server_name [^;_]*' "$SITE_CONF" | awk '{print $2}')/admin/"
echo "Адміни: sudo refco-admin-passwd add <логін> | del <логін> | list"
