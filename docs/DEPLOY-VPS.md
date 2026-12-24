# Публікація сайту на VPS

Сайт статичний, тому на сервері потрібен лише Nginx. Скрипт `deploy/install.sh` все налаштовує однією командою: ставить Nginx, Git, rsync і (якщо є домен) Certbot, завантажує сайт з GitHub, копіює його у `/var/www/refco`, налаштовує Nginx і безкоштовний HTTPS від Let's Encrypt.

## Що потрібно

- VPS з Ubuntu 22.04/24.04 або Debian 12, від 1 ГБ RAM і 2 ГБ вільного диска.
- Доступ по SSH користувачем root або з правами sudo.
- Для HTTPS: домен, у DNS якого записи `A` для `домен` і `www.домен` вже вказують на IP сервера (перевірка: `ping refco.com.ua`).
- Відкриті порти 80 і 443 (у панелі хостера, якщо там є firewall).

## 1. Перше встановлення

Підключитись до сервера:

```bash
ssh root@IP_СЕРВЕРА
```

### Варіант А: з доменом і HTTPS (рекомендовано)

```bash
curl -fsSL https://raw.githubusercontent.com/victorklioba/refco/main/deploy/install.sh \
  | sudo DOMAIN=refco.com.ua EMAIL=you@example.com AUTO_UPDATE=1 bash
```

`refco.com.ua` і `you@example.com` замінити на свої. E-mail потрібен Let's Encrypt для листів про закінчення сертифіката. `AUTO_UPDATE=1` вмикає оновлення кожні 5 хвилин сайту з GitHub, без нього сайт оновлюється лише вручну.

### Варіант Б: без домену, за IP (для перевірки)

```bash
curl -fsSL https://raw.githubusercontent.com/victorklioba/refco/main/deploy/install.sh | sudo bash
```

Сайт відкриється на `http://IP_СЕРВЕРА/`. Домен і HTTPS можна додати пізніше, повторно запустивши варіант А.

Перше встановлення триває 3-10 хвилин (сайт займає ~600 МБ).

### Додаткові параметри

| Змінна | Значення |
|---|---|
| `DOMAIN` | домен без `www` |
| `EMAIL` | e-mail для Let's Encrypt |
| `WWW=0` | не підключати `www.домен` |
| `AUTO_UPDATE=1` | оновлення кожні 5 хвилин з GitHub (`/etc/cron.d/refco-update`) |
| `BRANCH` | гілка, з якої публікувати (за замовчуванням `main`) |

## 2. Оновлення сайту

Після push у `main` на GitHub:

```bash
ssh root@IP_СЕРВЕРА 'sudo refco-update'
```

Команда підтягує останню версію з GitHub і синхронізує веб-теку (видалені в репозиторії файли зникають і з сервера). Якщо увімкнено `AUTO_UPDATE=1`, це відбувається само кожні 5 хвилин (без змін у репозиторії нічого не копіюється), журнал: `/var/log/refco-update.log`.

## 3. Адреса сайту в SEO

Зроблено 16.12.2026: `base_url` = `https://refco.com.ua/`. Canonical, Open Graph, JSON-LD, sitemap, robots і сторінка 404 вказують на refco.com.ua. Якщо домен зміниться, повторити:

1. `tools/seo/config.json`: `"base_url": "https://refco.com.ua/"`, у `legacy_base_urls` залишити `https://victorklioba.github.io/refco/`.
2. `python3 tools/seo/apply_seo.py`, закомітити, запушити.
3. На сервері: `sudo refco-update`.

Копія на GitHub Pages після цього продовжить працювати, але пошуковики вважатимуть основним новий домен.

### Переадресація www на основний домен

Сайт має відкриватись за однією адресою (`https://refco.com.ua/`), а `www.refco.com.ua` переадресовувати туди кодом 301. Нові встановлення роблять це в Nginx (`deploy/nginx-refco.conf`).

Домен працює через Cloudflare, тому найпростіше зробити це там: Rules -> Redirect Rules -> шаблон "Redirect from WWW to root", статус 301. На сервері нічого міняти не треба.

Альтернатива на сервері (якщо сертифікат ставив certbot через install.sh): `sudo refco-update && sudo DOMAIN=refco.com.ua EMAIL=you@example.com bash /opt/refco/deploy/install.sh` перезапише конфігурацію Nginx і знову підключить наявний сертифікат.

## 4. Що де лежить на сервері

| Шлях | Що це |
|---|---|
| `/opt/refco` | Копія репозиторію (git) |
| `/var/www/refco` | Опублікований сайт (без `.git`, `tools/`, `deploy/`, `docs/`) |
| `/etc/nginx/sites-available/refco` | Конфігурація Nginx (шаблон: `deploy/nginx-refco.conf`) |
| `/usr/local/bin/refco-update` | Команда оновлення (`deploy/update.sh`) |
| `/etc/cron.d/refco-update` | Автооновлення (якщо увімкнено) |

Сертифікат HTTPS Certbot поновлює сам (systemd timer `certbot.timer`).

## 5. Перевірка і типові проблеми

```bash
curl -I https://refco.com.ua/              # має бути 200
sudo nginx -t                              # перевірка конфігурації
sudo tail -n 50 /var/log/nginx/error.log   # помилки Nginx
sudo certbot certificates                  # стан сертифіката
```

- **Certbot: "Timeout during connect" або "NXDOMAIN"**: DNS ще не вказує на сервер або закритий порт 80. Перевірити `A`-записи, почекати оновлення DNS, повторити команду встановлення.
- **Відкривається сторінка "Welcome to nginx"**: у DNS домен вказує на сервер, але в команді не було `DOMAIN=`. Повторити варіант А.
- **403 Forbidden**: `sudo refco-update` (перекопіює файли й виставить права).
- **На сервері вже є інший сайт**: скрипт не чіпає інші конфігурації Nginx (стандартну `default` прибирає лише у варіанті без домену).

## 6. Альтернатива: звичайний хостинг без SSH

Завантажити ZIP репозиторію (`Code` -> `Download ZIP` на GitHub), розпакувати і залити вміст у кореневу теку сайту на хостингу через FTP/файловий менеджер. Теки `tools/`, `deploy/`, `docs/` і `README.md` можна не завантажувати. Оновлення в цьому випадку теж вручну.

## Адмінка з входом за логіном і паролем

Після встановлення сайту: `deploy/admin-auth/setup.sh`, кроки в [ADMIN.md](ADMIN.md#вхід-за-логіном-і-паролем-основний-спосіб).

## Безпека

Після змін у `deploy/` на сервері потрібно один раз виконати (cron оновлює лише сам сайт):

```bash
sudo refco-update && sudo bash /opt/refco/deploy/harden.sh
```

Скрипт робить копію конфігу Nginx, вносить зміни, перевіряє `nginx -t` і в разі помилки повертає всі файли як були (те саме робить `admin-auth/setup.sh`, якщо Nginx не приймає налаштування адмінки або сервіс входу не стартує). Повторний запуск безпечний.

- **Заголовки** (HSTS, Content-Security-Policy, nosniff, X-Frame-Options, Permissions-Policy): `deploy/nginx/refco-headers.inc`. Щоб вбудувати відео чи скрипт з нового сервісу, спершу додати його адресу в CSP.
- **Справжні IP за Cloudflare**: `deploy/nginx/refco-realip.inc`, інакше блокування входу спрацьовує на адреси Cloudflare, спільні для всіх.
- **Завантажені файли без скриптів**: `deploy/nginx/refco-uploads.inc` віддає SVG і HTML з тек `build/uploads/` та `downloads/files/` із забороною скриптів (CSP `sandbox`).
- **Адмінка змінює лише контент**: сервіс входу пропускає до GitHub тільки файли `content/**.json` і завантаження, решта отримує 403 (докладно в `docs/ADMIN.md`). Журнал збережень і відмов: `journalctl -u refco-admin-auth`.
- **Автотести** (`tools/tests/`, workflow `Tests`): фільтр адмінки, очищення HTML, відсутність токенів і символічних посилань у репозиторії, закріплені Actions.
- **Код з репозиторію не виконується від root**: `refco-update` запускає `indexnow.py` від користувача `refco-sync` без прав.
- **Гілка за замовчуванням на GitHub має бути `main`**: інакше розклад `cms-build.yml` (автопублікація порад) не запускається.
