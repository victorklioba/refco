# Адмінка сайту

Адреса: **https://refco.com.ua/admin/**

Адмінка зроблена на [Sveltia CMS](https://github.com/sveltia/sveltia-cms) (MIT, файли лежать у `admin/`, нічого не підвантажується з чужих серверів, крім бібліотеки транслітерації для адрес сторінок). Бази даних і серверного коду немає: кожне збереження в адмінці стає комітом у гілку `main` цього репозиторію, далі сторінки перебудовуються автоматично.

## Що можна редагувати

| Розділ адмінки | Що змінюється на сайті |
|---|---|
| Дистриб'ютори та партнери | Сторінка `partnery.html`: карта (OpenStreetMap), фільтри за типом і областю, картки компаній. Пункт «Партнери» в меню всіх сторінок |
| Новини | Нова сторінка `news/<адреса>.html`, картка зверху на «Новинах» і на головній (там 3 останні) |
| Сторінки | Тексти «Вихідних даних», «Умов продажу», «Політики конфіденційності» |
| Додаткові сторінки | Нові сторінки (наприклад «Доставка і оплата»), за бажанням кнопка у футері |
| Налаштування → Контакти компанії | Блок контактів у «Контактах», футер кожної сторінки, соцмережі, дані для Google. Змінений телефон, адреса чи назва замінюються в текстах усіх сторінок |
| Налаштування → Поширені запитання | FAQ на сторінці «Контакти» і розмітка FAQ для Google |
| Налаштування → Сторінка «Партнери» | Заголовок, вступ і заклик унизу сторінки партнерів |

Сторінки товарів (1 627 шт.), події й старі новини адмінка не редагує: це перекладені копії refco.ch, їх змінюють як описано в [DOCUMENTATION.md](DOCUMENTATION.md).

## Вхід через Google (основний спосіб)

Адмін відкриває https://refco.com.ua/admin/, обирає свій Google-акаунт і одразу потрапляє в адмінку. Пускає лише e-mail зі списку на сервері. Акаунт GitHub редакторам не потрібен: зміни комітить сервер токеном бота, а в повідомленні коміту видно e-mail автора.

Як це влаштовано: [oauth2-proxy](https://oauth2-proxy.github.io/oauth2-proxy/) на VPS перевіряє вхід Google, Nginx пускає до `/admin/` і `/admin-api/` лише після нього і підписує запити до GitHub токеном бота (`deploy/admin-google/`).

### Налаштування (один раз)

1. **Google Cloud Console** (https://console.cloud.google.com/), будь-який Google-акаунт:
   - створити проєкт, наприклад `refco-admin`;
   - *APIs & Services → OAuth consent screen*: тип **External**, назва «REFCO адмінка», e-mail підтримки; статус можна залишити *Testing* і додати адмінів у *Test users*, або натиснути *Publish app* (для входу лише з e-mail і профілем перевірка Google не потрібна);
   - *Credentials → Create credentials → OAuth client ID*: тип **Web application**, *Authorized redirect URIs*: `https://refco.com.ua/oauth2/callback` → зберегти **Client ID** і **Client secret**.
2. **Токен бота GitHub** (власник репозиторію `victorklioba`): https://github.com/settings/personal-access-tokens/new → Repository access: *Only select repositories* → `refco` → Permissions → Repository → **Contents: Read and write** → строк дії до року → Generate.
3. **На VPS**:
   ```bash
   sudo refco-update
   sudo GOOGLE_CLIENT_ID='...' GOOGLE_CLIENT_SECRET='...' GITHUB_TOKEN='github_pat_...' \
        ADMIN_EMAILS='адмін@gmail.com' bash /opt/refco/deploy/admin-google/setup.sh
   ```
   Скрипт ставить oauth2-proxy (з перевіркою контрольної суми), сервіс `refco-oauth2-proxy`, Nginx-налаштування й перезавантажує Nginx. Повторний запуск безпечний; змінні, які не вказано, залишаються попередніми.

### Адміни

Список: `/etc/refco/admin-emails.txt`, один e-mail на рядок. Змінюється на льоту, без перезапуску:
```bash
sudo nano /etc/refco/admin-emails.txt
```
Вхід діє 7 днів, потім Google запитає знову. Прибраний зі списку e-mail втрачає доступ протягом години.

### Коли спливе токен бота

Створити новий (крок 2) і виконати `sudo GITHUB_TOKEN='новий' bash /opt/refco/deploy/admin-google/setup.sh`.

### Що бачить відвідувач без доступу

`/admin/` переадресовує на вхід Google; чужий e-mail отримує відмову oauth2-proxy. `/admin-api/` без входу відповідає 401, а запити не до репозиторію `victorklioba/refco` блокуються.

## Запасний вхід токеном GitHub

Працює, коли Google-вхід не налаштований (наприклад, на копії сайту на GitHub Pages): https://github.com/settings/personal-access-tokens/new (Contents: Read and write на `refco`) → у адмінці **Sign In Using Access Token**. Інші редактори (collaborators репозиторію) використовують classic-токен зі scope `public_repo`. Токен зберігається лише в браузері.

## Як працювати

- **Партнер на карті.** У полі «Позначка на карті» знайти місце (пошук або масштаб) і клацнути: позначка зберігається як координати. Без позначки компанія є лише в списку.
- **Фото.** Завантажуються в `build/uploads/`, великі фото автоматично стискаються до 1600 px у WebP. Логотип партнера краще PNG/SVG з прозорим тлом.
- **Текст** (новини, сторінки) пишеться у візуальному редакторі. Для сторінок розділи починаються із заголовка рівня 2.
- **Приховати** партнера чи новину без видалення: зняти «Показувати на сайті» / «Опубліковано».
- **Історія і відкат.** Кожна зміна є комітом «Адмінка: ...» у GitHub. Відкотити: GitHub → Commits → потрібний коміт → Revert, або виправити в адмінці ще раз.

## Як зміна потрапляє на сайт

1. Адмінка комітить JSON у `content/` (і фото в `build/uploads/`).
2. GitHub Action **CMS build** (`.github/workflows/cms-build.yml`) запускає `tools/cms/build.py`, `tools/postprocess/apply_fixes.py`, `tools/seo/apply_seo.py` і комітить готові сторінки (коміт «Адмінка: перебудова сторінок»). Хід видно у вкладці Actions репозиторію, займає 1-2 хв.
3. VPS забирає зміни командою `sudo refco-update`. Щоб це відбувалося само, кожні 5 хвилин:
   ```bash
   echo "*/5 * * * * root /usr/local/bin/refco-update >> /var/log/refco-update.log 2>&1" | sudo tee /etc/cron.d/refco-update
   ```

## Для розробника

- Конфігурація адмінки: `admin/config.yml` (колекції, поля, підписи українською). Схема перевіряється файлом `schema/sveltia-cms.json` з npm-пакета `@sveltia/cms`.
- Генератор: `tools/cms/build.py` (Python 3.8+, без залежностей). Запуск локально:
  ```bash
  python3 tools/cms/build.py && git add -A && python3 tools/postprocess/apply_fixes.py && python3 tools/seo/apply_seo.py
  ```
- Згенеровані фрагменти в HTML обгорнуті коментарями `<!--cms:назва-->...<!--/cms:назва-->` (`footer-contacts`, `socials`, `footer-pages`, `contacts`, `news`, `home-news`, `page`, `partners-page`). Не редагуйте вміст між ними вручну: його перезапише генератор.
- `tools/cms/state.json`: попередні контакти (для заміни старого телефону/адреси) і список сторінок, які створив генератор (якщо запис видалили в адмінці, сторінку буде видалено).
- Карта: Leaflet 1.9.4 у `build/vendor/leaflet/`, логіка в `build/js/ua-partners.js`, стилі `build/js/ua-cms.css`. Тайли OpenStreetMap.
- Оновити Sveltia CMS: `npm pack @sveltia/cms`, скопіювати `dist/sveltia-cms.js` і `dist/chunks/` (без `.map`) в `admin/`.
- Google-вхід: `admin/index.html` питає `/admin-api/github/api/v3/user`; якщо сервер уже впустив користувача, адмінка стартує з `api_root` = `/admin-api/github` і службовим токеном у браузері (справжній токен додає Nginx). Інакше звичайний вхід токеном. Nginx: `deploy/admin-google/nginx-admin.conf`, `github-proxy.inc`; у `deploy/nginx-refco.conf` є `include /etc/nginx/snippets/refco-admin*.conf;`.
- Перевірено локально з Nginx і oauth2-proxy v7.15.6: переадресація на Google, 401 без входу, профіль з e-mail, REST-запити до репозиторію. Запити GraphQL до GitHub із середовища розробки перевірити не вдалося: перший вхід на VPS є фінальною перевіркою.
