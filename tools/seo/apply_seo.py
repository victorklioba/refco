#!/usr/bin/env python3
"""SEO / social / AI-search layer for the REFCO UA static site.

Idempotent: run it again any time (after a rebuild, new pages, or a domain change).
To move to a custom domain: put the new address into config.json "base_url",
add the old one to "legacy_base_urls", create CNAME, then run:

    python3 tools/seo/apply_seo.py

What it does for every *.html page:
  - normalises <title> (no "REFCO Manufacturing Ltd."), writes meta description,
    absolute canonical, Open Graph + Twitter Card, JSON-LD (Organization/LocalBusiness,
    WebSite, Product, BreadcrumbList, FAQPage) inside <!--seo-->...<!--/seo-->;
  - fills empty alt on product images;
  - rewrites legacy base URLs to base_url.
It also regenerates sitemap.xml, robots.txt, llms.txt, 404.html, favicon/site.webmanifest
and the IndexNow key file. Search Console / Bing Webmaster codes: put them into config.json
("google_site_verification", "bing_site_verification") and rerun: they go into the home page.
Descriptions are capped at 160 characters and titles at ~70 (what Google shows); images get
alt text and native lazy loading (except the logo and the first two images in <main>).
"""
import datetime
import hashlib
import html
import json
import os
import re
import sys
from urllib.parse import quote, urljoin

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
CFG = json.load(open(os.path.join(os.path.dirname(__file__), 'config.json'), encoding='utf-8'))
# Company data and FAQ edited in the admin (/admin -> content/settings/) override config.json
_COMPANY = os.path.join(ROOT, 'content', 'settings', 'company.json')
if os.path.exists(_COMPANY):
    _c = json.load(open(_COMPANY, encoding='utf-8'))
    for _k in ('legal_name', 'legal_name_full', 'phone_display', 'street', 'city', 'email'):
        if _c.get(_k):
            CFG[_k] = _c[_k]
    if _c.get('phone_display'):
        _d = re.sub(r'\D', '', _c['phone_display'])
        CFG['phone'] = '+' + ('38' + _d if _d.startswith('0') and len(_d) == 10 else _d)
    if _c.get('same_as'):
        CFG['same_as'] = [u for u in _c['same_as'] if u]
BASE = CFG['base_url'].rstrip('/') + '/'
SITE = CFG['site_name']
SUFFIX = ' | ' + SITE
EXCLUDE_DIRS = {'.git', 'tools', 'node_modules', 'admin', 'content', 'deploy', 'docs', '.github'}
SKIP_FILES = {'404.html'}
TODAY = datetime.date.today().isoformat()

BIZ_DESC = ("Авторизований преміум-дистриб'ютор REFCO в Україні: швейцарські інструменти "
            "та компоненти для холодильної техніки, кондиціювання й теплових насосів (HVAC/R).")
CONTACT_TAIL = (f"Офіційний дистриб'ютор REFCO в Україні {CFG['legal_name']}, "
                f"{CFG['city']}, {CFG['phone_display']}.")
# Google shows ~155-160 characters of a description: keep the page-specific part first
DESC_MAX = 160
SHORT_TAIL = f"Офіційний дистриб'ютор в Україні, {CFG['city']}, {CFG['phone_display']}."
TITLE_MAX = 70
UA_MONTHS = {'січня': 1, 'лютого': 2, 'березня': 3, 'квітня': 4, 'травня': 5, 'червня': 6, 'липня': 7,
             'серпня': 8, 'вересня': 9, 'жовтня': 10, 'листопада': 11, 'грудня': 12}

LISTING_DESC = {
    'news.html': 'Новини REFCO: нові інструменти для HVAC/R, виставки, нагороди й події компанії. ' + CONTACT_TAIL,
    'porady.html': 'Поради майстру: вакуумування, пошук витоків, заправка холодоагенту, монтаж і діагностика кондиціонерів та теплових насосів. Нова порада щовівторка. ' + CONTACT_TAIL,
    'events.html': 'Події та виставки публікуються в розділі «Новини».',
    'downloads.html': 'Каталоги, інструкції з експлуатації, листівки й технічна документація REFCO для завантаження. ' + CONTACT_TAIL,
}

FAQ = [
    ("Де купити інструменти REFCO в Україні?",
     f"Офіційно продукцію REFCO в Україні постачає {CFG['legal_name']}, авторизований "
     f"преміум-дистриб'ютор REFCO. Офіс: м. {CFG['city']}, {CFG['street']}. "
     f"Телефон: {CFG['phone_display']}."),
    ("Чи є КЛІМАТ ЕКО ПРИЛАД офіційним дистриб'ютором REFCO?",
     "Так. REFCO Manufacturing Ltd. (Гітцкірх, Швейцарія) видала ТОВ «КЛІМАТ ЕКО ПРИЛАД» "
     "сертифікат авторизованого преміум-дистриб'ютора повного асортименту REFCO в Україні "
     "на 2027 рік. Сертифікат опубліковано на цій сторінці."),
    ("Хто виробляє інструменти REFCO?",
     "REFCO Manufacturing Ltd., швейцарська компанія з Гітцкірха, що з 1972 року виробляє "
     "інструменти та компоненти для HVAC/R. З 1996 року REFCO входить до WIKA Group."),
    ("Як замовити товар REFCO або отримати консультацію?",
     f"Зателефонуйте за номером {CFG['phone_display']}. На сторінці кожного товару є кнопка "
     "«Дізнатися ціну»: назвіть модель і артикул, і ми підкажемо ціну, наявність та умови."),
    ("Де знайти інструкції, технічні дані й каталоги REFCO?",
     "Технічні дані та документи є на сторінці кожного товару, а каталоги, інструкції "
     "й листівки зібрано в розділі «Завантаження»."),
]
_FAQ = os.path.join(ROOT, 'content', 'settings', 'faq.json')
if os.path.exists(_FAQ):
    _items = json.load(open(_FAQ, encoding='utf-8')).get('items') or []
    if _items:
        FAQ = [(i['q'], i['a']) for i in _items if i.get('q') and i.get('a')]


def esc(s):
    return html.escape(s, quote=False).replace('"', "&quot;")


def text(fragment):
    t = re.sub(r'<script.*?</script>|<style.*?</style>|<svg.*?</svg>', ' ', fragment, flags=re.S)
    t = re.sub(r'<[^>]+>', ' ', t)
    return re.sub(r'\s+', ' ', html.unescape(t)).strip()


def trim(s, n):
    s = s.strip()
    if len(s) <= n:
        return s
    cut = s[:n - 1].rsplit(' ', 1)[0].rstrip(',;:.-')
    return cut + '…'


def fit(lead, tail, n=DESC_MAX):
    lead = lead.strip()
    if len(lead) + 1 + len(tail) <= n:
        return f'{lead} {tail}'
    room = n - 1 - len(tail)
    return f'{trim(lead, room)} {tail}' if room >= 60 else trim(lead, n)


def url_for(rel):
    rel = rel.replace(os.sep, '/')
    if rel == 'index.html':
        return BASE
    if rel.endswith('/index.html'):
        rel = rel[:-len('index.html')]
    return BASE + quote(rel, safe='/~-_.')


def abs_url(href, page_rel):
    if href.startswith('http'):
        return href
    page_url = BASE + quote(page_rel.replace(os.sep, '/'), safe='/~-_.')
    u = urljoin(page_url, href)
    return u[:-len('index.html')] if u.endswith('/index.html') else u


def strip_brand(t):
    t = html.unescape(t).strip()
    for pat in [r'\s*\|\s*REFCO Manufacturing Ltd\.?$', r'^REFCO Manufacturing Ltd\.?\s*\|\s*',
                r'\s*\|\s*ТОВ «КЛІМАТ ЕКО ПРИЛАД»$', re.escape(SUFFIX) + '$',
                r'\s*[|I]\s*REFCO$', r':\s*купити в Україні$']:
        t = re.sub(pat, '', t).strip()
    return '' if t in ('REFCO Manufacturing Ltd.', 'REFCO Manufacturing Ltd', 'REFCO') else t


def ld(obj):
    s = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    return f'<script type="application/ld+json">{s}</script>'


ORG_ID = BASE + '#organization'
# hand-written category titles (synonyms buyers search for) and guides, see postprocess/apply_categories.py
CATEGORY_TEXTS = json.load(open(os.path.join(os.path.dirname(__file__), 'category_texts.json'), encoding='utf-8'))
GENERIC_CATS = set()  # category names used by 2+ categories, filled in main()


def business():
    d = {
        '@context': 'https://schema.org', '@type': 'LocalBusiness', '@id': ORG_ID,
        'name': CFG['legal_name'], 'legalName': CFG['legal_name_full'],
        'alternateName': CFG['alt_names'], 'description': BIZ_DESC, 'url': BASE,
        'logo': BASE + 'build/images/logo.798d0593.svg', 'image': BASE + CFG['default_image'],
        'telephone': CFG['phone'],
        **({'email': CFG['email']} if CFG.get('email') else {}),
        'address': {'@type': 'PostalAddress', 'streetAddress': CFG['street'],
                    'addressLocality': CFG['city'], 'addressCountry': CFG['country']},
        'areaServed': {'@type': 'Country', 'name': 'Україна'},
        'brand': {'@type': 'Brand', 'name': 'REFCO'},
        'knowsAbout': ['HVAC/R', 'інструменти для холодильної техніки', 'манометричні колектори',
                       'вакуумні насоси', 'заправні ваги', 'течошукачі', 'конденсатні насоси'],
    }
    if CFG.get('same_as'):
        d['sameAs'] = CFG['same_as']
    return d


def breadcrumbs(s, rel, cur_name):
    m = re.search(r'<ul class="uk-breadcrumb[^"]*">(.*?)</ul>', s, re.S)
    if not m:
        return None
    items = []
    for li in re.findall(r'<li[^>]*>(.*?)</li>', m.group(1), re.S):
        a = re.search(r'href="([^"]+)"', li)
        name = text(li)
        if not name:
            continue
        items.append((name, abs_url(a.group(1), rel) if a else url_for(rel)))
    if len(items) < 2:
        return None
    items.insert(0, ('Головна', BASE))
    return {'@context': 'https://schema.org', '@type': 'BreadcrumbList',
            'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'name': n, 'item': u}
                                for i, (n, u) in enumerate(items)]}


def meta_val(s, attr, key):
    m = (re.search(rf'<meta\s+content="([^"]*)"\s+{attr}="{re.escape(key)}"\s*/?>', s, re.S) or
         re.search(rf'<meta\s+{attr}="{re.escape(key)}"\s+content="([^"]*)"\s*/?>', s, re.S))
    return html.unescape(m.group(1)).strip() if m else ''


def rebase(u):
    for old in CFG.get('legacy_base_urls', []) + [BASE]:
        old = old.rstrip('/') + '/'
        if u.startswith(old):
            return BASE + u[len(old):]
    return u


def classify(rel):
    r = rel.replace(os.sep, '/')
    if r.startswith('products/') and '~p' in r:
        return 'product'
    if r.startswith('products/') and ('~c' in r or r.endswith('index.html')):
        return 'category'
    if r.startswith(('news/', 'porady/')):
        return 'article'
    return r


def fill_alts(s, kind, model, name):
    def card(m):
        art = m.group(0)
        h = re.search(r'<h[2-4][^>]*>(.*?)</h[2-4]>', art, re.S)
        label = text(h.group(1)) if h else ''
        sub = re.search(r'</h[2-4]>\s*(?:<[^>]+>\s*)*([^<]{8,})<', art)
        if sub and label and len(label) < 30:
            label = f'{label} - {text(sub.group(1))}'
        if not label:
            return art
        return re.sub(r'<img alt="" ', f'<img alt="{esc(trim(label, 120))}" ', art)
    s = re.sub(r'<article\b.*?</article>', card, s, flags=re.S)

    def block(m):  # "Головне" highlight teaser and header slider items: label = their own text
        b = m.group(0)
        if '<img alt="" ' not in b:
            return b
        hs = [text(x) for x in re.findall(r'<h[1-3][^>]*>(.*?)</h[1-3]>', b, re.S)]
        lead = re.search(r'uk-margin-large-top">([^<]{12,})<', b)
        label = text(lead.group(1)).split(':')[0] if lead else ' - '.join(h for h in hs[:2] if h)
        if not label:
            return b
        return re.sub(r'<img alt="" ', f'<img alt="{esc(trim(label, 120))}" ', b)
    s = re.sub(r'<div class="uk-grid uk-grid-collapse tm-highlight".*?</picture>', block, s, flags=re.S)
    s = re.sub(r'<li class="uk-width-1-1 uk-cover-container">.*?</li>', block, s, flags=re.S)
    s = s.replace('alt="REFCO Manufacturing Ltd." height=', f'alt="{esc(SITE)}" height=')
    if kind == 'product' and model:
        start = s.find('tm-product-detail')
        end = s.find('<h2', start)
        if start > 0 and end > start:
            label = esc(trim(f'{model} - {name}' if name else model, 120))
            seg = re.sub(r'<img alt="" (?!<img|class="uk-cover"|[^>]*90_Hazard_Symbols)',
                         f'<img alt="{label}" ', s[start:end])
            s = s[:start] + seg + s[end:]
    return s


def lazy_images(s):
    """Native lazy loading for every image except the logo and the first two in <main>
    (hero / main product photo), so the largest contentful paint is not delayed."""
    main = s.find('<main')
    seen = [0]

    def one(m):
        tag = m.group(0)
        if 'loading=' in tag or 'logo.' in tag:
            return tag
        if m.start() > main >= 0 and seen[0] < 2:
            seen[0] += 1
            return tag
        return tag.replace('<img ', '<img decoding="async" loading="lazy" ', 1)
    return re.sub(r'<img\b[^>]*>', one, s)


def event_ld(body, url, img, desc):
    main = body[body.find('<main'):body.find('</main>')]
    parts = [p for p in (text(x) for x in re.split(r'<[^>]+>', main)) if p]
    m = None
    for p in parts:
        m = re.fullmatch(r'(\d{1,2})\s*-\s*(\d{1,2})\s+(\S+)\s+(\d{4})', p)
        if m and m.group(3) in UA_MONTHS:
            break
        m = None
    if not m:
        return None
    d1, d2, mon, y = int(m.group(1)), int(m.group(2)), UA_MONTHS[m.group(3)], int(m.group(4))
    rest = [p for p in parts[parts.index(m.group(0)) + 1:] if p != 'Назад до огляду']
    name, place = (rest + ['', ''])[:2]
    if not name or not place:
        return None
    city_country = [x.strip() for x in place.split(',') if x.strip()]
    return {'@context': 'https://schema.org', '@type': 'Event', 'name': name,
            'startDate': f'{y:04d}-{mon:02d}-{d1:02d}', 'endDate': f'{y:04d}-{mon:02d}-{d2:02d}',
            'eventStatus': 'https://schema.org/EventScheduled',
            'eventAttendanceMode': 'https://schema.org/OfflineEventAttendanceMode',
            'location': {'@type': 'Place', 'name': place,
                         'address': {'@type': 'PostalAddress',
                                     'addressLocality': city_country[0] if city_country else place,
                                     **({'addressCountry': city_country[1]} if len(city_country) > 1 else {})}},
            'image': img, 'description': trim(desc, 200), 'url': url,
            'organizer': {'@type': 'Organization', 'name': 'REFCO Manufacturing Ltd.', 'url': 'https://www.refco.ch/'}}


DUP_TITLES = set()


def product_meta(body, base_t, with_art=False):
    h1m = re.search(r'<h1[^>]*>(.*?)</h1>', body, re.S)
    model = (text(h1m.group(1)) if h1m else '') or base_t
    art = name = ''
    pm = re.search(r'<h1[^>]*>.*?</h1>\s*<div><span class="uk-text-semibold">([^<]*)</span></div>\s*<div>.*?</div>\s*<div>(.*?)</div>', body, re.S)
    if pm:
        art = text(pm.group(1))
        name = text(pm.group(2))
    if not name:
        lm = re.search(r'uk-container-xsmall"><div><p>(.*?)</p>', body, re.S)
        name = trim(text(lm.group(1)), 160) if lm else ''
    head = f'{model} (арт. {art})' if with_art and art else model
    room = max(24, TITLE_MAX - len(SUFFIX) - len(head) - 3)
    title = f'{head} - {trim(name, room)}' if name and name != model else head
    return model, art, name, title


def process(rel, generic_descs, data):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding='utf-8').read()
    orig = s
    for old in CFG.get('legacy_base_urls', []):
        old = old.rstrip('/') + '/'
        if old != BASE:
            s = s.replace(old, BASE)
    head_end = s.find('</head>')
    if head_end < 0 or '<title>' not in s[:head_end]:
        return None
    kind = classify(rel)
    head = s[:head_end]
    body = s[head_end:]

    title_raw = re.search(r'<title>(.*?)</title>', head, re.S).group(1)
    old_desc = meta_val(head, 'name', 'description')
    old_ogt = meta_val(head, 'property', 'og:title')
    old_img = meta_val(head, 'property', 'og:image')
    h1m = re.search(r'<h1[^>]*>(.*?)</h1>', body, re.S)
    h1 = text(h1m.group(1)) if h1m else ''
    base_t = strip_brand(title_raw) or h1

    model = name = art = ''
    if kind == 'product':
        model, art, name, title = product_meta(body, base_t)
        if title in DUP_TITLES and art:  # two products share a model name: tell them apart by article
            title = product_meta(body, base_t, with_art=True)[3]
        lead = f'{model}' + (f' (арт. {art})' if art else '') + (f': {name.rstrip(".")}.' if name else '.')
        desc = fit(lead + ' Оригінал REFCO (Швейцарія).', SHORT_TAIL)
        page_title = title + SUFFIX
        og_title = title
    elif rel == 'index.html':
        page_title = "REFCO Україна: офіційний дистриб'ютор швейцарських інструментів HVAC/R"
        og_title = page_title
        desc = ("Оригінальні інструменти REFCO (Швейцарія) для холодильної техніки, кондиціювання "
                "й теплових насосів: манометричні колектори, вакуумні насоси, заправні ваги, "
                "течошукачі, конденсатні насоси. " + SHORT_TAIL)
    elif rel == 'kontakty.html':
        page_title = "Контакти: офіційний дистриб'ютор REFCO у Львові" + SUFFIX
        og_title = "Контакти офіційного дистриб'ютора REFCO в Україні"
        desc = (f"{CFG['legal_name']}: авторизований преміум-дистриб'ютор REFCO в Україні. "
                f"м. {CFG['city']}, {CFG['street']}, тел. {CFG['phone_display']}. Консультації й замовлення.")
    elif rel.replace(os.sep, '/') == 'landing/index.html':
        page_title = html.unescape(title_raw).strip()
        og_title = strip_brand(page_title) or page_title
        desc = old_desc
    elif kind == 'category':
        cat = h1 or base_t
        if rel.replace(os.sep, '/') == 'products/index.html':
            page_title = 'Каталог продукції REFCO' + SUFFIX
            og_title = 'Каталог продукції REFCO'
            lead = 'Повний каталог інструментів і компонентів REFCO для HVAC/R.'
        else:
            bcx = breadcrumbs(body, rel, cat)
            names = [i['name'] for i in bcx['itemListElement']] if bcx else []
            if len(names) >= 4 and cat in GENERIC_CATS:
                cat = f'{cat}: {names[-2]}'
            cid = re.search(r'~(c\d+)\.html$', rel)
            custom = CATEGORY_TEXTS.get(cid.group(1), {}).get('title') if cid else None
            page_title = custom or f'{cat}: купити в Україні' + SUFFIX
            if not custom and len(page_title) > TITLE_MAX:
                page_title = cat + SUFFIX
            og_title = f'{cat} REFCO'
            lead = old_desc.split(' Офіційний дистриб')[0] if old_desc and old_desc not in generic_descs else ''
            if lead.startswith(f'{h1}: інструменти та компоненти REFCO'):
                lead = ''
            if not lead:
                lead = f'{cat}: інструменти та компоненти REFCO для HVAC/R.'
        desc = fit(lead, SHORT_TAIL)
    else:
        if base_t.endswith('…') and h1.startswith(base_t[:-1].rstrip()):
            base_t = h1  # title was shortened by an earlier run: take the full text back from <h1>
        og_title = base_t or h1 or SITE
        # long headline: drop the brand suffix first, shorten only if still too long
        page_title = (og_title + SUFFIX if len(og_title) + len(SUFFIX) <= TITLE_MAX
                      else trim(og_title, TITLE_MAX))
        if rel in LISTING_DESC:
            desc = LISTING_DESC[rel]
        elif old_desc and old_desc not in generic_descs:
            desc = old_desc
        else:
            main = body[body.find('<main'):body.find('</main>')] if '<main' in body else ''
            ps = [text(p) for p in re.findall(r'<p[^>]*>(.*?)</p>', main, re.S)]
            ps = [p for p in ps if len(p) >= 60 and 'Читати далі' not in p and not p.startswith('Новини ')]
            desc = ps[0] if ps else f'{og_title}. {CONTACT_TAIL}'
    desc = trim(desc, DESC_MAX)

    url = url_for(rel)
    img = rebase(old_img) if old_img.startswith('http') else (abs_url(old_img, rel) if old_img else '')
    default_img = not img or img == BASE + CFG['default_image']
    if default_img:
        img = BASE + CFG['default_image']
    og_type = 'product' if kind == 'product' else 'article' if kind == 'article' else 'website'

    tags = [
        f'<meta content="{esc(desc)}" name="description"/>',
        f'<link href="{esc(url)}" rel="canonical"/>',
        f'<meta content="{esc(SITE)}" property="og:site_name"/>',
        '<meta content="uk_UA" property="og:locale"/>',
        f'<meta content="{og_type}" property="og:type"/>',
        f'<meta content="{esc(og_title)}" property="og:title"/>',
        f'<meta content="{esc(trim(desc, 200))}" property="og:description"/>',
        f'<meta content="{esc(url)}" property="og:url"/>',
        f'<meta content="{esc(img)}" property="og:image"/>',
    ]
    if default_img:
        w, h = CFG['default_image_size']
        tags += [f'<meta content="{w}" property="og:image:width"/>',
                 f'<meta content="{h}" property="og:image:height"/>']
    tags += [f'<meta content="{esc(og_title)}" property="og:image:alt"/>',
             '<meta content="summary_large_image" name="twitter:card"/>',
             f'<meta content="{esc(og_title)}" name="twitter:title"/>',
             f'<meta content="{esc(trim(desc, 200))}" name="twitter:description"/>',
             f'<meta content="{esc(img)}" name="twitter:image"/>']

    if rel == 'index.html':
        for key, meta in (('google_site_verification', 'google-site-verification'),
                          ('bing_site_verification', 'msvalidate.01')):
            if CFG.get(key):
                tags.append(f'<meta content="{esc(CFG[key])}" name="{meta}"/>')

    lds = []
    if rel in ('index.html', 'kontakty.html') or rel.replace(os.sep, '/') == 'landing/index.html':
        lds.append(business())
    if rel == 'index.html':
        lds.append({'@context': 'https://schema.org', '@type': 'WebSite', '@id': BASE + '#website',
                    'url': BASE, 'name': SITE, 'inLanguage': 'uk', 'publisher': {'@id': ORG_ID}})
    if rel == 'kontakty.html':
        lds.append({'@context': 'https://schema.org', '@type': 'FAQPage',
                    'mainEntity': [{'@type': 'Question', 'name': q,
                                    'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in FAQ]})
    if kind == 'product':
        p = {'@context': 'https://schema.org', '@type': 'Product', 'name': f'{model} {name}'.strip(),
             'model': model, 'description': name or model, 'url': url,
             'brand': {'@type': 'Brand', 'name': 'REFCO'},
             'manufacturer': {'@type': 'Organization', 'name': 'REFCO Manufacturing Ltd.'}}
        if art:
            p['sku'] = art
            p['mpn'] = art
        if not default_img:
            p['image'] = img
        bc = breadcrumbs(body, rel, model)
        if bc and len(bc['itemListElement']) > 3:
            p['category'] = ' > '.join(i['name'] for i in bc['itemListElement'][2:-1])
        lds.append(p)
    bc = breadcrumbs(body, rel, h1)
    if bc:
        lds.append(bc)
    if rel.replace(os.sep, '/').startswith('events/'):
        ev = event_ld(body, url, img, desc)
        if ev:
            lds.append(ev)
    if kind == 'article':
        lds.append({'@context': 'https://schema.org', '@type': 'Article', 'headline': trim(h1 or og_title, 110),
                    'description': trim(desc, 200), 'image': img, 'url': url, 'inLanguage': 'uk',
                    'publisher': {'@id': ORG_ID},
                    'author': ({'@type': 'Organization', 'name': CFG['legal_name'], 'url': BASE}
                               if rel.replace(os.sep, '/').startswith('porady/')
                               else {'@type': 'Organization', 'name': 'REFCO'})})
        pub = meta_val(head, 'property', 'article:published_time')
        if pub:
            lds[-1]['datePublished'] = pub

    block = '<!--seo-->' + ''.join(tags) + ''.join(ld(x) for x in lds) + '<!--/seo-->'

    head = re.sub(r'<!--seo-->.*?<!--/seo-->', '', head, flags=re.S)
    head = re.sub(r'<meta\s+(?:content="[^"]*"\s+)?(?:name|property)="(?:description|og:[a-z:_]+|twitter:[a-z:_]+)"(?:\s+content="[^"]*")?\s*/?>', '', head, flags=re.S)
    head = re.sub(r'<link\s+(?:href="[^"]*"\s+)?rel="canonical"(?:\s+href="[^"]*")?\s*/?>', '', head)
    head = re.sub(r'<title>.*?</title>', lambda _: f'<title>{esc(page_title)}</title>' + block, head, count=1, flags=re.S)

    if rel == 'kontakty.html':
        body = add_faq(body)
    body = fill_alts(body, kind, model, name)
    body = lazy_images(body)
    s = head + body
    if s != orig:
        open(path, 'w', encoding='utf-8').write(s)
    data.append({'rel': rel, 'url': url, 'kind': kind, 'title': og_title, 'desc': desc,
                 'h1': h1, 'depth': len(bc['itemListElement']) if bc else 0, 'hash': content_hash(body)})
    return s != orig


def content_hash(body):
    """Fingerprint of what a visitor reads in <main>: <lastmod> moves only when it changes."""
    m = re.search(r'<main\b.*?</main>', body, re.S)
    return hashlib.sha1(text(m.group(0) if m else body).encode('utf-8')).hexdigest()[:12]


def add_faq(body):
    body = re.sub(r'<!--faq-->.*?<!--/faq-->', '', body, flags=re.S)
    items = ''.join(f'<li><a class="uk-accordion-title" href="#">{esc(q)}</a>'
                    f'<div class="uk-accordion-content"><p>{esc(a)}</p></div></li>' for q, a in FAQ)
    sec = ('<!--faq--><div class="uk-section"><div class="uk-container uk-container-small">'
           '<h2>Поширені запитання</h2><div class="tm-divider uk-margin-medium-bottom"></div>'
           f'<ul data-uk-accordion="multiple: true">{items}</ul></div></div><!--/faq-->')
    return body.replace('</main>', sec + '</main>', 1)


def pages():
    out = []
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(x for x in dirs if x not in EXCLUDE_DIRS)
        for f in sorted(files):
            if f.endswith('.html'):
                rel = os.path.relpath(os.path.join(d, f), ROOT)
                if rel not in SKIP_FILES:
                    out.append(rel)
    return out


def write(rel, content):
    p = os.path.join(ROOT, rel)
    old = open(p, encoding='utf-8').read() if os.path.exists(p) else None
    if old != content:
        open(p, 'w', encoding='utf-8').write(content)


def site_files(data):
    # <lastmod> per page: the date its own content last changed (tools/seo/sitemap-state.json).
    # A new tip or news item must not move the date of all other pages: search engines stop
    # trusting such a sitemap and IndexNow would resubmit the whole site every time.
    st_path = os.path.join(os.path.dirname(__file__), 'sitemap-state.json')
    state = json.load(open(st_path, encoding='utf-8')) if os.path.exists(st_path) else {}
    sm_old = os.path.join(ROOT, 'sitemap.xml')
    prev = {}
    if os.path.exists(sm_old):  # first run without a state file: keep the dates already published
        prev = dict(re.findall(r'<loc>([^<]+)</loc><lastmod>([^<]*)</lastmod>',
                               open(sm_old, encoding='utf-8').read()))
    new_state, lines = {}, []
    for d in sorted(data, key=lambda x: (x['url'] != BASE, x['url'])):
        old = state.get(d['rel'])
        if old and old[0] == d['hash']:
            mod = old[1]
        elif old is None and esc(d['url']) in prev:
            mod = prev[esc(d['url'])]
        else:
            mod = TODAY
        new_state[d['rel']] = [d['hash'], mod]
        lines.append(f'<url><loc>{esc(d["url"])}</loc><lastmod>{mod}</lastmod></url>\n')
    write('sitemap.xml', '<?xml version="1.0" encoding="UTF-8"?>\n'
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + ''.join(lines) + '</urlset>\n')
    write(os.path.relpath(st_path, ROOT), '{\n' + ',\n'.join(
        f'{json.dumps(k, ensure_ascii=False)}: {json.dumps(v)}' for k, v in sorted(new_state.items())) + '\n}\n')

    write('robots.txt', '# Search and AI crawlers are welcome\nUser-agent: *\nAllow: /\n'
          'Disallow: /tools/\nDisallow: /admin/\n\n' + f'Sitemap: {BASE}sitemap.xml\n')

    cats = sorted([d for d in data if d['kind'] == 'category' and d['depth'] == 3], key=lambda d: d['h1'])
    info = [d for d in data if not d['rel'].startswith('products/') and d['kind'] != 'article'
            and not d['rel'].startswith('events/')]
    nprod = sum(1 for d in data if d['kind'] == 'product')
    L = [f'# {SITE}: {CFG["legal_name"]}', '',
         f'> {BIZ_DESC} Офіс у місті {CFG["city"]} ({CFG["street"]}), телефон {CFG["phone_display"]}. '
         f'Каталог українською: {nprod} товарів з артикулами, описами й технічними даними.', '',
         '- Компанія: ' + CFG['legal_name_full'] + ' (CLIMATE ECO DEVICE)',
         '- Статус: авторизований преміум-дистриб\'ютор REFCO в Україні (сертифікат REFCO Manufacturing Ltd. на 2027 рік)',
         f'- Сертифікат: {BASE}certificate/refco-premium-distributor-2027.pdf',
         '- Виробник: REFCO Manufacturing Ltd., Гітцкірх, Швейцарія, з 1972 року, у складі WIKA Group з 1996 року',
         f'- Контакти: {CFG["street"]}, м. {CFG["city"]}, Україна; {CFG["phone_display"]}',
         '- Мова сайту: українська. Ціни на сайті не публікуються: їх уточнюють за телефоном.', '',
         '## Основні сторінки', '']
    order = ['index.html', 'kontakty.html', 'products/index.html', os.path.join('landing', 'index.html'), 'downloads.html']
    for rel in order:
        d = next((x for x in data if x['rel'] == rel), None)
        if d:
            L.append(f'- [{d["title"]}]({d["url"]}): {trim(d["desc"], 160)}')
    L += ['', '## Категорії продукції', '']
    L += [f'- [{d["h1"]}]({d["url"]})' for d in cats]
    L += ['', '## Тематичні сторінки', '']
    L += [f'- [{d["title"]}]({d["url"]})' for d in sorted(info, key=lambda x: x['rel'])
          if d['rel'] not in order and d['rel'] not in ('imprint.html', 'agb.html', 'privacy-policy.html')]
    L += ['', '## Необов\'язково', '',
          f'- [Новини]({BASE}news.html)',
          f'- [Вихідні дані]({BASE}imprint.html)', f'- [Умови продажу]({BASE}agb.html)',
          f'- [Політика конфіденційності]({BASE}privacy-policy.html)',
          f'- [Мапа сайту]({BASE}sitemap.xml)', '']
    write('llms.txt', '\n'.join(L))

    man = {'name': f'{SITE}: {CFG["legal_name"]}', 'short_name': SITE, 'lang': 'uk',
           'start_url': '../', 'icons': [{'src': 'apple-touch-icon.png', 'sizes': '180x180', 'type': 'image/png'}],
           'theme_color': '#ffffff', 'background_color': '#ffffff', 'display': 'standalone'}
    write(os.path.join('favicon', 'site.webmanifest'), json.dumps(man, ensure_ascii=False, indent=4) + '\n')

    make_404()

    if CFG.get('indexnow_key'):  # key file that proves to Bing/Yandex/Seznam that we own the domain
        write(CFG['indexnow_key'] + '.txt', CFG['indexnow_key'] + '\n')


def make_404():
    s = open(os.path.join(ROOT, 'kontakty.html'), encoding='utf-8').read()
    s = re.sub(r'<!--seo-->.*?<!--/seo-->', '', s, flags=re.S)
    s = re.sub(r'<title>.*?</title>', f'<title>Сторінку не знайдено{esc(SUFFIX)}</title>'
               f'<base href="{esc(BASE)}"/><meta content="noindex" name="robots"/>', s, count=1, flags=re.S)
    main = ('<main class="main-content" data-uk-height-viewport="expand: true"><div class="uk-section">'
            '<div class="uk-container uk-text-center"><p class="uk-text-lead uk-text-primary">404</p>'
            '<h1>Сторінку не знайдено</h1><p>Можливо, адреса змінилася. Перейдіть до каталогу або зв\'яжіться з нами.</p>'
            '<p><a class="uk-button uk-button-primary uk-margin-small-right" href="products/index.html">Каталог продукції</a>'
            '<a class="uk-button uk-button-default" href="kontakty.html">Контакти</a></p></div></div></main>')
    s = re.sub(r'<main\b.*?</main>', lambda _: main, s, count=1, flags=re.S)
    s = s.replace('class="uk-active"', 'class=""')
    write('404.html', s)


def main():
    rels = pages()
    # descriptions shared by 3+ pages are template text, not page-specific
    counts = {}
    for rel in rels:
        head = open(os.path.join(ROOT, rel), encoding='utf-8').read().split('</head>')[0]
        d = meta_val(head, 'name', 'description')
        if d:
            counts[d] = counts.get(d, 0) + 1
    generic = {d for d, n in counts.items() if n >= 3 or len(d) < 25}
    h1s = {}
    for rel in rels:
        if classify(rel) == 'category':
            m = re.search(r'<h1[^>]*>(.*?)</h1>', open(os.path.join(ROOT, rel), encoding='utf-8').read(), re.S)
            if m:
                h1s[text(m.group(1))] = h1s.get(text(m.group(1)), 0) + 1
    GENERIC_CATS.update(k for k, n in h1s.items() if n > 1)
    seen = {}
    for rel in rels:
        if classify(rel) == 'product':
            pg = open(os.path.join(ROOT, rel), encoding='utf-8').read()
            hd, _, bd = pg.partition('</head>')
            tm = re.search(r'<title>(.*?)</title>', hd, re.S)
            t = product_meta(bd, strip_brand(tm.group(1)) if tm else '')[3]
            seen[t] = seen.get(t, 0) + 1
    DUP_TITLES.update(t for t, n in seen.items() if n > 1)
    data, changed = [], 0
    for rel in rels:
        r = process(rel, generic, data)
        changed += bool(r)
    site_files(data)
    print(f'pages: {len(data)}, changed: {changed}, base: {BASE}')


if __name__ == '__main__':
    sys.exit(main())
