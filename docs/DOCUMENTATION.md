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
| `products/` | Категорії, підкатегорії та 1 627 сторінок товарів |
| `pages/`, `landingpages/` | Промосторінки та продуктові лендинги |
| `news/`, `news.html`, `events/`, `events.html`, `blogs/`, `blog.html` | Новини, події, блог |
| `downloads.html`, `downloads/ua/` | Завантаження: перекладені каталоги, листівки, сертифікати, умови |
| `imprint.html`, `agb.html`, `privacy-policy.html` | Вихідні дані, умови продажу, політика конфіденційності |
| `landing/` | Односторінковий лендинг (див. `landing/README.md`) |
| `build/` | CSS, JS, шрифти оригінального сайту + `build/js/ua-cyrillic.css` (Montserrat з кирилицею) і `build/js/ua-filters.js` (фільтри товарів) |
| `10 Bilder Website/`, `20 Bilder Produkte/`, `30 Dokumente Website/`, `REFCO Media database/`, `_default_upload_bucket/` | Фото та файли (назви тек як на refco.ch, щоб не ламати шляхи) |
| `certificate/`, `favicon/` | Сертифікат дистриб'ютора, іконки |
| `sitemap.xml`, `robots.txt`, `llms.txt`, `404.html` | Генеруються SEO-скриптом |
| `tools/postprocess/` | Скрипт виправлень після перебудови сторінок, дані фільтрів |
| `tools/seo/` | SEO-скрипт і його налаштування `config.json` |
| `deploy/` | Встановлення та оновлення на VPS (Nginx) |
| `docs/` | Ця документація |

Обсяг: близько 10 300 файлів, 580 МБ (з них ~300 МБ фото товарів, ~85 МБ PDF).

## 3. Як вносити зміни

### Текст, ціна, фото на окремій сторінці
1. Відредагувати потрібний `.html` (будь-яким редактором або прямо на GitHub).
2. Фото класти поруч з іншими в `20 Bilder Produkte/...` або `10 Bilder Website/...`, у HTML писати відносний шлях (`../20%20Bilder%20Produkte/...` зі сторінок у підтеках).
3. Запустити скрипти (Python 3.8+, без сторонніх бібліотек):
   ```bash
   python3 tools/postprocess/apply_fixes.py
   python3 tools/seo/apply_seo.py
   ```
4. Закомітити й запушити в `main`. GitHub Pages оновиться за 1-2 хвилини, VPS оновлюється командою `sudo refco-update` (або сам, якщо увімкнено автооновлення).

### Шапка, футер, меню
Вони продубльовані в кожній сторінці (сайт статичний). Масові зміни робити скриптом пошуку-заміни по всіх `*.html`, після цього запустити обидва скрипти з п.3. Лендинг `landing/index.html` має власну копію шапки й футера: перевірити його окремо.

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

**`tools/seo/apply_seo.py`** (запускати другим, безпечно повторювати):
- title, унікальні meta description, абсолютні canonical;
- Open Graph і Twitter Card (картинка `build/images/og-refco-ua.jpg`);
- JSON-LD: LocalBusiness, WebSite, Product, BreadcrumbList, Article, FAQPage;
- alt для фото товарів;
- генерує `sitemap.xml`, `robots.txt`, `llms.txt`, `404.html`, `favicon/site.webmanifest`;
- замінює стару адресу сайту (`legacy_base_urls`) на нову (`base_url`) у всіх сторінках.

Налаштування компанії і адреси сайту: `tools/seo/config.json` (`base_url`, назви, телефон, адреса, `same_as` для соцмереж і Google Business).

## 5. Перехід на власний домен

1. У `tools/seo/config.json`: `base_url` = нова адреса (наприклад `https://refco.com.ua/`), стару `https://victorklioba.github.io/refco/` залишити в `legacy_base_urls`.
2. `python3 tools/seo/apply_seo.py`, закомітити, запушити.
3. Опублікувати на VPS за [DEPLOY-VPS.md](DEPLOY-VPS.md) або підключити домен до GitHub Pages (файл `CNAME` + DNS).
4. Додати сайт у Google Search Console і Bing Webmaster Tools, надіслати `sitemap.xml`.
5. Посилання на Google Business, Facebook, LinkedIn вписати в `same_as`, перезапустити скрипт.

Без кроку 1 canonical, Open Graph, sitemap і `<base>` на сторінці 404 вказуватимуть на github.io.

## 6. Відомі обмеження

- Не заповнено ЄДРПОУ та e-mail компанії (вихідні дані, умови продажу).
- Умови продажу (`agb.html`) базові, варто погодити з юристом.
- У FAQ немає умов доставки, гарантії, оплати.
- Технічні PDF до товарів (`40 Dokumente Produkte`) відкриваються з refco.ch.
- GitHub Pages не дозволяє власні HTTP-заголовки (CSP тощо). На VPS базові заголовки безпеки налаштовані в `deploy/nginx-refco.conf`.
- Можливо ~87 МБ невикористаних фото: можна почистити окремо.
