# Документація проєкту REFCO Україна

## 1. Що це за проєкт

Статичний сайт для ТОВ «КЛІМАТ ЕКО ПРИЛАД» (CLIMATE ECO DEVICE), авторизованого преміум-дистриб'ютора REFCO в Україні з 2027 року. За основу взято сайт швейцарського виробника refco.ch: верстку, стилі, фото й структуру збережено, тексти перекладено українською, контакти замінено на українського дистриб'ютора.

Контакти на сайті: м. Львів, вул. Данила Апостола, 7, +380 73 981 4779. Сертифікат дистриб'ютора: `certificate/` (показаний на головній і в «Контактах»).

Що свідомо прибрано на прохання замовника: верхня панель, розділ «Про нас», «Контактні особи», форми зворотного зв'язку, пошук Algolia, список бажань, вхід у кабінет, перемикач мов, Google Analytics і cookie-банер REFCO, вакансії, модель REFTUNE.

## 2. Структура репозиторію

| Шлях | Вміст |
|---|---|
| `index.html` | Головна |
| `kontakty.html` | Контакти, сертифікат, FAQ |
| `partnery.html` | Дистриб'ютори та партнери з картою (генерується з адмінки) |
| `admin/` | Адмінка (Sveltia CMS), див. [ADMIN.md](ADMIN.md) |
| `content/` | Дані, які редагує адмінка (JSON): партнери, новини, сторінки, контакти, FAQ |
| `products/` | Категорії, підкатегорії та 1 627 сторінок товарів |
| `pages/`, `landingpages/` | Промосторінки та продуктові лендинги |
| `news/`, `news.html` | Новини (`events.html` лише переадресовує на новини) |
| `porady/`, `porady.html` | Поради майстру: генерує `tools/cms/build.py` з `content/porady/` (адмінка → «Поради»), автопублікація о 15:00 за Києвом. Колишній блог (3 перекладені статті REFCO) видалено 2026-12-16, `blog.html` переадресовує сюди |
| `downloads.html`, `downloads/ua/` | Завантаження: перекладені каталоги, листівки, сертифікати, умови |
| `imprint.html`, `agb.html`, `privacy-policy.html` | Вихідні дані, умови продажу, політика конфіденційності |
| `build/` | CSS, JS, шрифти оригінального сайту + `build/js/ua-cyrillic.css` (Montserrat з кирилицею) і `build/js/ua-filters.js` (фільтри товарів) |
| `10 Bilder Website/`, `20 Bilder Produkte/`, `30 Dokumente Website/`, `REFCO Media database/`, `_default_upload_bucket/` | Фото та файли (назви тек як на refco.ch, щоб не ламати шляхи) |
| `certificate/`, `favicon/` | Сертифікат дистриб'ютора, іконки |
| `sitemap.xml`, `robots.txt`, `llms.txt`, `404.html` | Генеруються SEO-скриптом |
| `tools/cms/` | Генератор сторінок з `content/` (запускати першим) |
| `build/uploads/`, `build/vendor/leaflet/` | Фото з адмінки, бібліотека карти |
| `build/vendor/uikit/`, `build/js/ua-app.js`, `build/js/ua-app.css` | UIkit 3.25.34 (меню, слайдери, вкладки, галерея), фірмові іконки `ref-*` і три власні компоненти сайту |
| `.github/workflows/cms-build.yml` | Автоперебудова після змін в адмінці |
| `tools/postprocess/` | Скрипт виправлень після перебудови сторінок, дані фільтрів |
| `tools/seo/` | SEO-скрипт і його налаштування `config.json` |
| `deploy/` | Встановлення та оновлення на VPS (Nginx) |
| `tools/tests/`, `.github/workflows/tests.yml` | Автотести безпеки: що може зберігати адмінка, очищення HTML у текстах, гігієна репозиторію. Запуск: `python3 -m unittest discover -s tools/tests` |
| `docs/` | Ця документація |

Обсяг: близько 10 300 файлів, 580 МБ (з них ~300 МБ фото товарів, ~85 МБ PDF).

## 3. Як вносити зміни

### Через адмінку (рекомендовано)
Партнери, новини, контакти, FAQ, юридичні й додаткові сторінки редагуються на https://refco.com.ua/admin/. Інструкція: [ADMIN.md](ADMIN.md). Блоки між коментарями `<!--cms:...-->` у HTML вручну не редагувати.

### Текст, ціна, фото на окремій сторінці
1. Відредагувати потрібний `.html` (будь-яким редактором або прямо на GitHub).
2. Фото класти поруч з іншими в `20 Bilder Produkte/...` або `10 Bilder Website/...`, у HTML писати відносний шлях (`../20%20Bilder%20Produkte/...` зі сторінок у підтеках).
3. Запустити скрипти (Python 3.8+, без сторонніх бібліотек):
   ```bash
   python3 tools/cms/build.py
   python3 tools/postprocess/apply_fixes.py
   python3 tools/postprocess/switch_uikit.py
   python3 tools/seo/apply_seo.py
   ```
4. Закомітити й запушити в `main`. GitHub Pages оновиться за 1-2 хвилини, VPS оновлюється командою `sudo refco-update` (або сам, якщо увімкнено автооновлення).

### Шапка, футер, меню
Вони продубльовані в кожній сторінці (сайт статичний). Масові зміни робити скриптом пошуку-заміни по всіх `*.html`, після цього запустити обидва скрипти з п.3.

### Нові товари або повна перебудова з refco.ch
Конвеєр завантаження й перекладу сторінок (crawl, mirror, переклад, постобробка) у репозиторії не зберігається. Під час перебудови треба повторно застосувати рішення з розділу 1, потім `apply_fixes.py` і `apply_seo.py`.

### Переклад PDF
Конвеєр перекладу PDF (PyMuPDF + OCR) лежить у спільних файлах проєкту `catalogues/pipeline/`, не в репозиторії. Готові PDF лежать у `downloads/ua/`.

## 4. Службові скрипти

**`tools/postprocess/apply_fixes.py`** (запускати першим, безпечно повторювати):
- прибирає Pimcore targeting (cookie відстеження відвідувачів);
- вмикає фільтри товарів у 15 категоріях (`filters.json` + `build/js/ua-filters.js`);
- додає `rel="noopener noreferrer"` до зовнішніх посилань у новій вкладці;
- виправляє шляхи з `/...`, які ламались у підтеці;
- замінює e-mail REFCO Швейцарія на сторінку «Контакти», перекладає залишки «No».

**`tools/postprocess/switch_uikit.py`** (після `apply_fixes.py`, безпечно повторювати): підключає на всіх сторінках UIkit з `build/vendor/uikit/` і `build/js/ua-app.js` та `ua-app.css` з позначкою версії `?v=`. Старий скомпільований бандл refco.ch (Vue 2, Algolia, Uppy, UIkit 3.15, 1 МБ) видалено. Оновити UIkit: `npm pack uikit`, скопіювати `dist/js/uikit.min.js` і `dist/js/uikit-icons.min.js` у `build/vendor/uikit/`, запустити скрипт і перевірити меню, слайдер, вкладки товару й галерею. Стилі сайту (`build/js/app.*.css`) зібрані під UIkit 3.15, розбіжності з новою версією закриває `ua-app.css`.

**`tools/postprocess/apply_shop.py`** (викликається з `apply_fixes.py`): кнопки «Дізнатися ціну» й нижня панель на телефоні, пошук за артикулом (індекс `build/js/ua-search-index.json`), блоки «Для кого» та описи дрібних деталей, українські листівки в документах, сумісні товари, блок замовлення. Тексти редагуються в `tools/postprocess/shop_texts.json`, телефон береться з `content/settings/company.json`. Вставки стоять між маркерами `<!--shop:...-->`: вручну в HTML їх не правити.

**`tools/seo/apply_seo.py`** (запускати другим, безпечно повторювати):
- title до ~70 символів, унікальні meta description до 160 символів (стільки показує Google), абсолютні canonical;
- Open Graph і Twitter Card (картинка `build/images/og-refco-ua.jpg`);
- JSON-LD: LocalBusiness, WebSite, Product, BreadcrumbList, Article, Event (виставки), FAQPage;
- alt для фото (товари, картки новин, слайдер, блок «Головне», логотип);
- `loading="lazy"` для всіх фото, крім логотипа і перших двох у `<main>` (швидкість, Core Web Vitals);
- коди підтвердження Google Search Console і Bing (`google_site_verification`, `bing_site_verification` у `config.json`) на головній;
- генерує `sitemap.xml`, `robots.txt`, `llms.txt`, `404.html`, `favicon/site.webmanifest`, файл ключа IndexNow;
- замінює стару адресу сайту (`legacy_base_urls`) на нову (`base_url`) у всіх сторінках.

Налаштування компанії і адреси сайту: `tools/seo/config.json` (`base_url`, назви, телефон, адреса, `same_as` для соцмереж і Google Business).

**`tools/seo/indexnow.py`**: після кожного `refco-update` на VPS надсилає в IndexNow (Bing, а через нього пошук ChatGPT/Copilot) нові й змінені сторінки з `sitemap.xml`. Ключ `indexnow_key` у `config.json`, файл ключа лежить у корені сайту. Вимкнути: `INDEXNOW=0`.

**Дати в `sitemap.xml`**: `<lastmod>` кожної сторінки змінюється лише тоді, коли змінився її власний текст. Відбитки сторінок і дати лежать у `tools/seo/sitemap-state.json` (файл оновлює сам скрипт, редагувати вручну не треба). Нова порада чи новина більше не «оновлює» всі 1 784 адреси, тож IndexNow надсилає тільки справді нові й змінені сторінки.

**`tools/qa/check_links.py`**: перевіряє, що всі внутрішні посилання, картинки, стилі й документи ведуть на наявні файли. Запускається в GitHub Actions після кожної зміни сайту (`site-check.yml`) і після перебудови з адмінки (`cms-build.yml`). Локально: `python3 tools/qa/check_links.py`.

**`tools/qa/monitor.py`** і `.github/workflows/monitor.yml`: кожні 30 хвилин перевіряє живий сайт: чи відкриваються головні сторінки, чи сервер віддає останню версію з `main` (ловить зупинку автооновлення на VPS) і чи вийшли поради, час яких настав. Якщо щось не так, у репозиторії з'являється issue «Моніторинг: проблема на сайті» (GitHub надсилає лист власнику репозиторію), а коли все відновилось, issue закривається саме.

## 5. Власний домен

Сайт працює на https://refco.com.ua/ (з 16.12.2026, `base_url` вже змінено, кроки 1-2 виконано). Порядок дій на випадок зміни домену:

1. У `tools/seo/config.json`: `base_url` = нова адреса (наприклад `https://refco.com.ua/`), стару `https://victorklioba.github.io/refco/` залишити в `legacy_base_urls`.
2. `python3 tools/seo/apply_seo.py`, закомітити, запушити.
3. Опублікувати на VPS за [DEPLOY-VPS.md](DEPLOY-VPS.md) або підключити домен до GitHub Pages (файл `CNAME` + DNS).
4. Додати сайт у Google Search Console і Bing Webmaster Tools (найпростіше: перевірка через DNS у Cloudflare; або код з мета-тега вписати в `config.json` і перезапустити скрипт), надіслати `sitemap.xml`.
5. Посилання на Google Business, Facebook, LinkedIn вписати в `same_as`, перезапустити скрипт.

Без кроку 1 canonical, Open Graph, sitemap і `<base>` на сторінці 404 вказуватимуть на github.io.

## 6. Відомі обмеження

- Не заповнено ЄДРПОУ та e-mail компанії (вихідні дані, умови продажу).
- Умови продажу (`agb.html`) базові, варто погодити з юристом.
- У FAQ немає умов доставки, гарантії, оплати.
- Технічні PDF до товарів (`40 Dokumente Produkte`) відкриваються з refco.ch.
- GitHub Pages не дозволяє власні HTTP-заголовки (CSP тощо). На VPS базові заголовки безпеки налаштовані в `deploy/nginx-refco.conf`.
- Можливо ~87 МБ невикористаних фото: можна почистити окремо.
