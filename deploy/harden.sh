#!/usr/bin/env bash
# Посилення безпеки вже встановленого сайту на VPS. Повторний запуск безпечний.
#
#   sudo refco-update && sudo bash /opt/refco/deploy/harden.sh
#
# Що робить: оновлює команду refco-update, додає заголовки безпеки й справжні IP за Cloudflare,
# переадресацію www, закриває /content/, оновлює сервіс входу в адмінку (якщо він встановлений).
# Змінює наявний конфіг Nginx (рядки certbot лишаються), копія: /etc/nginx/sites-available/refco.bak-*
# Якщо nginx -t не проходить, повертає попередні файли.
set -euo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

SRC="${SRC:-/opt/refco}"
CONF=/etc/nginx/sites-available/refco
SNIP=/etc/nginx/snippets

[ "$(id -u)" -eq 0 ] || { echo "Запустіть через sudo"; exit 1; }
[ -f "$CONF" ] || { echo "Немає $CONF: спершу deploy/install.sh"; exit 1; }

BAK="$CONF.bak-$(date +%s)"
cp -p "$CONF" "$BAK"
mkdir -p "$SNIP"
install -m 644 "$SRC/deploy/nginx/refco-headers.inc" "$SRC/deploy/nginx/refco-realip.inc" "$SNIP/"

python3 - "$CONF" <<'PY'
import re
import sys

path = sys.argv[1]
s = open(path, encoding='utf-8').read()
# старі заголовки -> один спільний файл
s = re.sub(r'^[ \t]*add_header (?:X-Content-Type-Options|Referrer-Policy|X-Frame-Options)\b.*\n', '', s, flags=re.M)
if 'refco-realip.inc' not in s:
    s = re.sub(r'^([ \t]*)root /var/www/refco;',
               r'\g<0>\n\1include /etc/nginx/snippets/refco-headers.inc;\n\1include /etc/nginx/snippets/refco-realip.inc;',
               s, flags=re.M)
s = re.sub(r'^([ \t]*)add_header Cache-Control "public";(?!\s*include)',
           r'\g<0>\n\1include /etc/nginx/snippets/refco-headers.inc;', s, flags=re.M)
# www -> основний домен: ім'я з конфігу, а не з запиту
s = s.replace('return 301 https://$1$request_uri;', 'return 301 https://$server_name$request_uri;')
if '^www' not in s:
    s = re.sub(r'^([ \t]*)location / \{',
               r'\1if ($host ~* ^www\\.) {\n\1    return 301 https://$server_name$request_uri;\n\1}\n\n\g<0>',
               s, count=1, flags=re.M)
s = s.replace('^/(tools|deploy|docs)/', '^/(tools|deploy|docs|content)/')
open(path, 'w', encoding='utf-8').write(s)
PY

if ! nginx -t; then
  cp -p "$BAK" "$CONF"
  echo "Nginx не прийняв зміни, повернуто попередній конфіг. Сайт працює як раніше."
  exit 1
fi
systemctl reload nginx

echo "==> Команда refco-update"
install -m 755 "$SRC/deploy/update.sh" /usr/local/bin/refco-update
/usr/local/bin/refco-update --no-fetch

if [ -f /etc/nginx/conf.d/refco-admin.conf ]; then
  echo "==> Вхід в адмінку"
  bash "$SRC/deploy/admin-auth/setup.sh"
fi

echo
echo "Готово. Перевірка: curl -sI https://ДОМЕН/ | grep -i strict-transport"
echo "Адмінам треба один раз увійти знову. Попередній конфіг Nginx: $BAK"
