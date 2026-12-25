#!/usr/bin/env bash
# Вхід в адмінку https://ДОМЕН/admin/ за логіном і паролем.
# Запускати на VPS після deploy/install.sh. Повторний запуск безпечний (оновлює налаштування).
#
#   sudo ADMIN_LOGIN=логін bash /opt/refco/deploy/admin-auth/setup.sh
#
# Скрипт сам запитає токен бота GitHub (введення приховане, у історію команд він не потрапляє).
# Якщо Nginx не приймає нові налаштування або сервіс входу не стартує, усе повертається як було.
#
# Змінні:
#   GITHUB_TOKEN  fine-grained токен GitHub лише на репозиторій refco, Contents: Read and write.
#                 Можна не вказувати: перший раз скрипт запитає, далі лишається попередній.
#   NEW_TOKEN=1   замінити токен: скрипт запитає новий замість попереднього.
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

NGX_ADMIN=/etc/nginx/conf.d/refco-admin.conf
if [ -z "${GITHUB_TOKEN:-}" ] && [ "${NEW_TOKEN:-0}" != "1" ] && [ -f "$NGX_ADMIN" ]; then
  GITHUB_TOKEN="$(sed -n '/refco_github_token/,/}/s/^ *default "\(.*\)";$/\1/p' "$NGX_ADMIN" | head -n 1)"
fi
if [ -z "${GITHUB_TOKEN:-}" ] && (exec < /dev/tty) 2>/dev/null; then
  read -rsp "Токен бота GitHub (github_pat_...): " GITHUB_TOKEN < /dev/tty; echo
fi
[ -n "${GITHUB_TOKEN:-}" ] || { echo "Потрібен GITHUB_TOKEN"; exit 1; }
case "$GITHUB_TOKEN" in *[!A-Za-z0-9_-]*) echo "Недопустимі символи в токені"; exit 1;; esac

# Файли, які змінює скрипт: копії для відкату
SNIP_ADMIN=/etc/nginx/snippets/refco-admin.conf
SNIP_PROXY=/etc/nginx/snippets/refco-admin-github-proxy.inc
KEEP="$(mktemp -d)"
trap 'rm -rf "$KEEP"' EXIT
UNIT=/etc/systemd/system/refco-admin-auth.service
TOUCHED=("$NGX_ADMIN" "$SNIP_ADMIN" "$SNIP_PROXY" "$SITE_CONF" "$APP" "$UNIT")
for i in "${!TOUCHED[@]}"; do
  if [ -f "${TOUCHED[$i]}" ]; then cp -p "${TOUCHED[$i]}" "$KEEP/$i"; fi
done
# Чи відповідає сервіс входу: без сесії /admin-auth/check має дати 401
service_ok() {
  python3 - <<'PY'
import sys, time, urllib.error, urllib.request
direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for _ in range(20):
    try:
        direct.open('http://127.0.0.1:4181/admin-auth/check', timeout=3)
    except urllib.error.HTTPError as e:
        sys.exit(0 if e.code == 401 else 1)
    except OSError:
        time.sleep(0.5)
sys.exit(1)
PY
}
# Відкат: попередні файли і попередній сервіс входу (чекаємо, поки він знову відповідає)
restore() {
  for i in "${!TOUCHED[@]}"; do
    if [ -f "$KEEP/$i" ]; then cp -p "$KEEP/$i" "${TOUCHED[$i]}"; else rm -f "${TOUCHED[$i]}"; fi
  done
  systemctl daemon-reload || true
  if [ -f "$APP" ]; then
    systemctl restart refco-admin-auth || true
    service_ok || echo "Увага: сервіс входу не відповідає. Журнал: journalctl -u refco-admin-auth -n 30"
  fi
}

# Попередній варіант (вхід через Google), якщо його встановлювали
if systemctl list-unit-files refco-oauth2-proxy.service >/dev/null 2>&1; then
  systemctl disable --now refco-oauth2-proxy 2>/dev/null || true
  rm -f /etc/systemd/system/refco-oauth2-proxy.service
fi

echo "==> Сервіс входу refco-admin-auth"
id refco-admin >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin refco-admin
install -d -m 750 -o root -g refco-admin "$ETC"
python3 -c 'import ast, sys; ast.parse(open(sys.argv[1], encoding="utf-8").read())' "$HERE/refco-admin-auth.py" \
  || { echo "Python на сервері застарий для сервісу входу, нічого не змінено"; exit 1; }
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

cat > "$UNIT" <<EOF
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
MemoryMax=400M

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable -q refco-admin-auth
if ! systemctl restart refco-admin-auth || ! service_ok; then
  restore
  echo "Новий сервіс входу не стартував, повернуто попередню версію. Журнал: journalctl -u refco-admin-auth -n 30"
  exit 1
fi

echo "==> Nginx"
(umask 077; cat > "$NGX_ADMIN" <<EOF
# Згенеровано deploy/admin-auth/setup.sh. Токен бота GitHub для адмінки: не показувати нікому.
map "" \$refco_github_token {
    default "$GITHUB_TOKEN";
}
upstream refco_github_api {
    server api.github.com:443;
    keepalive 4;
}
# через REST API GitHub адмінка лише читає (0 = дозволено); зберігає вона через GraphQL,
# де кожну зміну перевіряє сервіс входу
map \$request_method \$refco_gh_deny {
    default 1;
    GET 0;
    HEAD 0;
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
install -m 644 "$HERE/nginx-admin.conf" "$SNIP_ADMIN"
install -m 644 "$HERE/github-proxy.inc" "$SNIP_PROXY"
if ! grep -q 'snippets/refco-admin' "$SITE_CONF"; then
  # у кожен server-блок сайту (той, що має root /var/www/refco)
  sed -i 's|^\(\s*\)root /var/www/refco;|&\n\1include /etc/nginx/snippets/refco-admin*.conf;|' "$SITE_CONF"
fi
if ! nginx -t; then
  restore
  echo "Nginx не прийняв нові налаштування адмінки, повернуто попередні. Сайт і адмінка працюють як раніше."
  exit 1
fi
systemctl reload nginx

if [ -n "${ADMIN_LOGIN:-}" ]; then
  echo "==> Адмін $ADMIN_LOGIN"
  /usr/local/bin/refco-admin-passwd add "$ADMIN_LOGIN" < /dev/tty
fi

echo
echo "Готово. Адмінка: https://$(grep -m1 -o 'server_name [^;_]*' "$SITE_CONF" | awk '{print $2}')/admin/"
echo "Адміни: sudo refco-admin-passwd add <логін> | del <логін> | list"
