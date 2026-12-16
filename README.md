# REFCO: українська версія сайту

Точна копія сайту [refco.ch](https://refco.ch) з перекладом українською: оригінальна верстка, стилі, шрифти, фото та логотип, змінено лише тексти.

Сайт: https://victorklioba.github.io/refco/ · Лендинг: https://victorklioba.github.io/refco/landing/

## Що всередині
- Сайт ТОВ «КЛІМАТ ЕКО ПРИЛАД», авторизованого преміум-дистриб'ютора REFCO в Україні (сертифікат у `certificate/`).
- Головна, повний каталог: 15 категорій, 98 підкатегорій і 1 627 сторінок товарів українською, новини, події, блог, завантаження, контакти, 3 продуктові лендинги.
- Розділ «Про нас», «Контактні особи» та форми зворотного зв'язку прибрано на прохання замовника.
- Фото товарів і PDF-документи підвантажуються з оригінального refco.ch, щоб не роздувати репозиторій.
- Для кирилиці підключено Montserrat (Google Fonts): `build/js/ua-cyrillic.css`.

## SEO, соцмережі та AI-пошук
Шар SEO генерує скрипт `tools/seo/apply_seo.py` (налаштування в `tools/seo/config.json`). Він безпечний для повторного запуску і робить:
- заголовки й унікальні meta description для всіх сторінок, абсолютні canonical;
- Open Graph і Twitter Card (брендова картинка `build/images/og-refco-ua.jpg`, шаблон `tools/seo/og-image.html`);
- JSON-LD: LocalBusiness (компанія), WebSite, Product, BreadcrumbList, Article, FAQPage (блок «Поширені запитання» у Контактах);
- alt для фото товарів;
- `sitemap.xml`, `robots.txt`, `llms.txt`, `404.html`, `favicon/site.webmanifest`.

Запускати після будь-яких змін сторінок: `python3 tools/seo/apply_seo.py`

## Виправлення після перебудови сторінок
Після будь-якої перебудови сторінок спершу запустити `python3 tools/postprocess/apply_fixes.py`, потім SEO-скрипт. Скрипт безпечний для повторного запуску і робить:
- прибирає Pimcore targeting (ставив cookie з ідентифікатором відвідувача на рік, що суперечило політиці конфіденційності);
- вмикає фільтри товарів у категоріях: дані фільтрів у `tools/postprocess/filters.json`, фільтрування в браузері через `build/js/ua-filters.js`;
- додає `rel="noopener noreferrer"` до зовнішніх посилань у новій вкладці, виправляє шляхи `/...`, що ламались під `/refco/`;
- замінює e-mail REFCO Швейцарія для паспортів безпеки на сторінку «Контакти», перекладає залишки «No» у характеристиках.

### Перехід на власний домен
1. У `tools/seo/config.json` вписати нову адресу в `base_url` (наприклад `https://refco.com.ua/`), стару залишити в `legacy_base_urls`.
2. Створити файл `CNAME` з доменом і налаштувати DNS за інструкцією GitHub Pages.
3. Запустити скрипт, закомітити, додати сайт у Google Search Console і Bing Webmaster Tools, надіслати `sitemap.xml`.
4. Посилання на профіль Google Business, Facebook, LinkedIn додати в `same_as` у config.json і перезапустити скрипт.
