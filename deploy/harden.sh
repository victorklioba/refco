#!/usr/bin/env bash
# Посилення безпеки вже встановленого сайту на VPS. Повторний запуск безпечний.
#
#   sudo refco-update && sudo bash /opt/refco/deploy/harden.sh
#
# Що робить: оновлює команду refco-update, додає заголовки безпеки й справжні IP за Cloudflare,
# переадресацію www, закриває /content/, знешкоджує скрипти в завантажених файлах, оновлює сервіс
# входу в адмінку (якщо він встановлений).
# Змінює наявний конфіг Nginx (рядки certbot лишаються), копія: /etc/nginx/sites-available/refco.bak-*
# Якщо Nginx не приймає зміни, усі файли повертаються як були.
set -euo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

SRC="${SRC:-/opt/refco}"
CONF=/etc/nginx/sites-available/refco
SNIP=/etc/nginx/snippets
INCS=(refco-headers.inc refco-realip.inc refco-uploads.inc)

[ "$(id -u)" -eq 0 ] || { echo "Запустіть через sudo"; exit 1; }
[ -f "$CONF" ] || { echo "Немає $CONF: спершу deploy/install.sh"; exit 1; }

BAK="$CONF.bak-$(date +%s)"
cp -p "$CONF" "$BAK"
KEEP="$(mktemp -d)"
trap 'rm -rf "$KEEP"' EXIT
mkdir -p "$SNIP"
for f in "${INCS[@]}"; do
  if [ -f "$SNIP/$f" ]; then cp -p "$SNIP/$f" "$KEEP/$f"; fi
done
restore() {
  cp -p "$BAK" "$CONF"
  for f in "${INCS[@]}"; do
    if [ -f "$KEEP/$f" ]; then cp -p "$KEEP/$f" "$SNIP/$f"; else rm -f "$SNIP/$f"; fi
  done
}
for f in "${INCS[@]}"; do
  install -m 644 "$SRC/deploy/nginx/$f" "$SNIP/$f"
done

if ! python3 - "$CONF" "$SRC/tools/seo/config.json" "${INCS[@]}" <<'PY'
import json
import re
import sys

path, site, incs = sys.argv[1], sys.argv[2], sys.argv[3:]
s = open(path, encoding='utf-8').read()
# основний домен: перше ім'я без www із server_name, а якщо сайт поставлено без домену - з налаштувань сайту
names = [n for line in re.findall(r'^[ \t]*server_name\s+([^;]+);', s, flags=re.M) for n in line.split()]
main = next((n for n in names if re.fullmatch(r'(?!www\.)[a-z0-9-]+(\.[a-z0-9-]+)+', n)), '') \
    or json.load(open(site, encoding='utf-8'))['base_url'].split('//')[1].strip('/')
# старі заголовки -> один спільний файл
s = re.sub(r'^[ \t]*add_header (?:X-Content-Type-Options|Referrer-Policy|X-Frame-Options)\b.*\n', '', s, flags=re.M)
# спільні файли одразу після root: вони мають стояти перед location для статичних файлів
for inc in reversed(incs):
    if inc not in s:
        s = re.sub(r'^([ \t]*)root /var/www/refco;',
                   lambda m: f'{m.group(0)}\n{m.group(1)}include /etc/nginx/snippets/{inc};', s, flags=re.M)
if not all(inc in s for inc in incs):
    sys.exit('У конфігу немає рядка "root /var/www/refco;": його змінювали вручну')
s = re.sub(r'^([ \t]*)add_header Cache-Control "public";(?!\s*include)',
           r'\g<0>\n\1include /etc/nginx/snippets/refco-headers.inc;', s, flags=re.M)
# www -> основний домен: ім'я з конфігу, а не з запиту
s = re.sub(r'return 301 https://\$(?:1|server_name)\$request_uri;', f'return 301 https://{main}$request_uri;', s)
if '^www' not in s:
    s = re.sub(r'^([ \t]*)location / \{',
               lambda m: f'{m.group(1)}if ($host ~* ^www\\.) {{\n{m.group(1)}    return 301 https://{main}$request_uri;'
                         f'\n{m.group(1)}}}\n\n{m.group(0)}',
               s, count=1, flags=re.M)
s = s.replace('^/(tools|deploy|docs)/', '^/(tools|deploy|docs|content)/')
open(path, 'w', encoding='utf-8').write(s)
PY
then
  restore
  echo "Конфіг Nginx не вдалося змінити, усе повернуто як було. Сайт працює як раніше."
  exit 1
fi

if ! nginx -t; then
  restore
  echo "Nginx не прийняв зміни, усе повернуто як було. Сайт працює як раніше."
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
