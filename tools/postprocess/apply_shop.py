#!/usr/bin/env python3
"""Sales layer of the product pages and the site-wide search (UX audit, 2026-12-24).

Called from apply_fixes.py, idempotent: every inserted block sits between <!--shop:name--> markers
and is rebuilt on each run. Texts live in shop_texts.json, the phone in content/settings/company.json.

Every page:      search button (desktop header + the mobile magnifier), ua-shop.css, ua-search.js.
Product pages:   cta      visible order button with the phone and article number, above the app badges
                 bar      the same button fixed to the bottom of the screen on phones
                 why      who the tool is for and what it solves (main tools, "main" in shop_texts.json)
                 info     what a small part is for, which products it fits, key specs (short descriptions)
                 docs     Ukrainian leaflet and catalogue; language labels for the original REFCO PDFs
                 related  compatible products (REFCO's own accessory lists) or similar ones,
                          instead of the random "Інші продукти"
                 order    order block instead of the factory news
Discontinued products (no order button in the source) get no order blocks and are never recommended.
Also writes build/js/ua-search-index.json.
"""
import hashlib
import html
import json
import os
import re
from difflib import SequenceMatcher

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
HERE = os.path.dirname(os.path.abspath(__file__))
CATALOGUE = 'downloads/ua/REFCO-Katalog-2027-2028_UA-EN.pdf'
SPARE = 'Запасні частини'
SKIP_RELATED = re.compile(r'^(RF-GLOVES|TOOL-SET)')
MINOR = re.compile(r'(COVER|CASE|POUCH|BAG)(-|$)')
SHORT_WORDS = 10
SPEC_SKIP = {'Упаковка', 'Відповідність RoHS', 'Технічний огляд', 'Кількість штук', 'Комплект постачання', 'Стандарти'}
LANGS = {'en', 'de', 'fr', 'it', 'es'}


def esc(s):
    return html.escape(str(s or ''), quote=False).replace('"', '&quot;')


def clean(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s or ''))).strip()


def read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        return f.read()


def block(name, inner):
    return f'<!--shop:{name}-->{inner}<!--/shop:{name}-->'


def strip_block(s, name):
    return re.sub(r'<!--shop:%s-->.*?<!--/shop:%s-->' % (name, name), '', s, flags=re.S)


def close_div(s, start):
    """Index just after the </div> that closes the <div at `start`."""
    depth = 0
    for m in re.finditer(r'<div\b|</div>', s[start:]):
        depth += 1 if m.group(0) != '</div>' else -1
        if depth == 0:
            return start + m.end()
    raise ValueError('unbalanced <div>')


def replace_section(s, name, opening, inner):
    """Replace the marked block, or on the first run the whole <div> that starts with `opening`."""
    pat = re.compile(r'<!--shop:%s-->.*?<!--/shop:%s-->' % (name, name), re.S)
    if pat.search(s):
        return pat.sub(lambda _: block(name, inner), s, count=1)
    i = s.find(opening)
    if i < 0:
        return s
    return s[:i] + block(name, inner) + s[close_div(s, i):]


# ---------------------------------------------------------------- product data

OLD_CTA = re.compile(r'<div class="uk-margin-large-top"><a class="uk-button uk-button-secondary" href="\.\./kontakty\.html">'
                     r"Зв'язатися щодо замовлення</a></div>")
HEAD_BOX = '<div class="uk-width-2-3@s uk-margin-large-top"><h1'
INFO_SECTION = ('<div class="uk-section uk-section-xlarge uk-padding-remove-top uk-padding-remove-bottom"><div class="uk-container">'
                '<h2 class="uk-h4 uk-margin-medium-bottom">Корисна інформація</h2>')
DESC_BOX = '<div class="uk-container uk-container-xsmall">'
OTHERS = '<div class="uk-section uk-section-xlarge"><div class="uk-container"><div><div class="uk-visible-toggle"><h2 class="uk-h5">Інші продукти</h2>'
NEWS = '<div class="uk-section uk-section-muted"><div class="uk-container"><h2>Новини</h2>'


def parse(rel, s):
    main = s[s.find('<main'):s.find('</main>')]
    head = main[main.find('<h1'):]
    bc = main[main.find('uk-breadcrumb'):]
    crumbs = [clean(x) for x in re.findall(r'<li[^>]*>(.*?)</li>', bc[:bc.find('</ul>')], re.S)]
    i, j = main.find(DESC_BOX), main.find('Корисна інформація')
    desc = clean(strip_block(strip_block(main[i:j], 'info'), 'why')) if 0 <= i < j else ''
    tabs = main[main.find('faq-switcher-tabs'):]
    tabs = tabs[:min(x for x in (tabs.find('<!--shop:related-->'), tabs.find('Інші продукти</h2>'), len(tabs)) if x >= 0)]
    fits = []
    for href in re.findall(r'<li class="uk-position-relative"><div class="uk-grid" data-uk-grid="">.*?<a class="uk-cover"[^>]*?href="([^"]*)"', tabs, re.S) \
            + re.findall(r'<article\b.*?<a class="uk-cover"[^>]*?href="([^"]*)"', tabs, re.S):
        m = re.search(r'~p(\d+)\.html', href)
        if m and m.group(1) not in fits:
            fits.append(m.group(1))
    specs = []
    for li in re.findall(r'<li data-groupkey="\d+" data-id="\d+">(.*?)</li>', tabs, re.S):
        p = li.split('<div class="uk-width-2-3@s">')
        if len(p) == 2 and clean(p[1]):
            specs.append((clean(p[0]), clean(p[1])))
    sub = re.search(r'</h1><div>.*?</div><div></div><div>(.*?)</div>', head, re.S)
    sku = re.search(r'</h1><div><span class="uk-text-semibold">(.*?)</span>', head, re.S)
    return {
        'id': re.search(r'~p(\d+)\.html$', rel).group(1), 'rel': rel, 'file': rel.split('/', 1)[1],
        'name': clean(re.search(r'<h1[^>]*>(.*?)</h1>', head, re.S).group(1)),
        'sku': clean(sku.group(1)) if sku else '', 'sub': clean(sub.group(1)) if sub else '',
        'crumbs': crumbs[1:-1], 'desc': desc, 'fits': fits, 'specs': specs,
        'sell': bool(OLD_CTA.search(s) or '<!--shop:cta-->' in s),
    }


def collect_cards(rels):
    """Product id -> card markup (as on the category pages, all of them live in products/)."""
    cards = {}
    for rel in rels:
        for m in re.finditer(r'<article\b[^>]*>(.*?)</article>', read(rel), re.S):
            p = re.search(r'<a class="uk-cover"[^>]*href="[^"]*~p(\d+)\.html"', m.group(1))
            if p and 'uk-card-media-top' in m.group(1) and p.group(1) not in cards:
                cards[p.group(1)] = ('<article class="uk-card uk-card-default uk-card-hover uk-height-1-1 uk-position-relative '
                                     f'uk-cover-container">{m.group(1)}</article>')
    return cards


# ---------------------------------------------------------------- blocks

class Shop:
    def __init__(self, rels):
        self.rels = rels
        self.texts = json.loads(read('tools/postprocess/shop_texts.json'))
        company = json.loads(read('content/settings/company.json'))
        self.phone = company['phone_display']
        self.tel = 'tel:' + re.sub(r'[^\d+]', '', self.phone)
        prods = [r for r in rels if re.match(r'products/.*~p\d+\.html$', r)]
        self.products = {}
        for r in prods:
            d = parse(r, read(r))
            self.products[d['id']] = d
        self.cards = collect_cards([r for r in rels if r.startswith('products/')])
        self.parents = {}
        for d in self.products.values():
            for x in d['fits']:
                self.parents.setdefault(x, []).append(d['id'])
        self.by_cat = {}
        for d in self.products.values():
            if d['sell']:
                self.by_cat.setdefault(tuple(d['crumbs']), []).append(d['id'])
        self.versions = {}

    def version(self, rel):
        if rel not in self.versions:
            with open(os.path.join(ROOT, rel), 'rb') as f:
                self.versions[rel] = f'{rel}?v={hashlib.sha1(f.read()).hexdigest()[:8]}'
        return self.versions[rel]

    def is_spare(self, pid):
        return SPARE in self.products[pid]['crumbs']

    def fits_to(self, d):
        """Sellable tools this part belongs to, according to REFCO's accessory and spare part lists."""
        return [p for p in self.parents.get(d['id'], [])
                if self.products[p]['sell'] and not self.is_spare(p) and not SKIP_RELATED.match(self.products[p]['name'])]

    def cta(self, d):
        return (f'<div class="ua-buy"><a class="ua-buy__btn" href="{self.tel}"><span>Дізнатися ціну</span> <b>{esc(self.phone)}</b></a>'
                f'<p class="ua-buy__note">Зателефонуйте й назвіть артикул <b>{esc(d["sku"])}</b>: підкажемо ціну, наявність та умови.</p></div>')

    def bar(self, d):
        return (f'<div class="ua-bar"><div class="ua-bar__text"><b>{esc(d["name"])}</b><span>Арт. {esc(d["sku"])}</span></div>'
                f'<a class="ua-buy__btn" href="{self.tel}">Дізнатися ціну</a></div>')

    def order(self, d):
        return ('<div class="uk-section uk-section-muted"><div class="uk-container"><div class="ua-order"><div>'
                f'<h2 class="uk-h3">Замовити {esc(d["name"])}</h2>'
                f'<p>Ціну й наявність уточнюйте за телефоном. Назвіть артикул <b>{esc(d["sku"])}</b>, і ми зорієнтуємо щодо умов. '
                'Продаємо як <a href="../kontakty.html">офіційний дистриб\'ютор REFCO в Україні</a>, '
                'купити можна й у <a href="../partnery.html">партнерів</a>.</p></div>'
                f'<a class="ua-buy__btn" href="{self.tel}"><span>Зателефонувати</span> <b>{esc(self.phone)}</b></a>'
                '</div></div></div>')

    def why(self, d):
        for pat, who, what in self.texts['main']:
            if re.search(pat, d['name']):
                kit = next((v for k, v in d['specs'] if k == 'Комплект постачання'), '')
                rows = [('Для кого', who), ('Що вирішує', what)]
                if kit and len(kit) < 220 and '|' in kit:
                    rows.append(('У комплекті', kit.replace(' | ', ', ')))
                return '<dl class="ua-why">' + ''.join(f'<div><dt>{a}</dt><dd>{esc(b)}</dd></div>' for a, b in rows) + '</dl>'
        return ''

    def info(self, d):
        if len(d['desc'].split()) >= SHORT_WORDS or not d['sell']:
            return ''
        text = self.texts['parts'].get(' > '.join(d['crumbs']), '')
        out = f'<p>{esc(text)}</p>' if text else ''
        fits = self.fits_to(d)
        if fits:
            links = ', '.join(f'<a href="{esc(self.products[p]["file"])}">{esc(self.products[p]["name"])}</a>' for p in fits[:10])
            more = f' та ще {len(fits) - 10}' if len(fits) > 10 else ''
            out += f'<p><b>Підходить до:</b> {links}{more}.</p>'
        specs = [(k, v) for k, v in d['specs'] if k not in SPEC_SKIP and len(v) < 60][:4]
        if specs:
            out += '<ul>' + ''.join(f'<li>{esc(k)}: {esc(v)}</li>' for k, v in specs) + '</ul>'
        return f'<div class="ua-info">{out}</div>' if out else ''

    def related(self, d):
        ok = lambda p: (p in self.products and p in self.cards and p != d['id'] and self.products[p]['sell']
                        and not SKIP_RELATED.match(self.products[p]['name']))
        minor = lambda p: self.is_spare(p) or bool(MINOR.search(self.products[p]['name']))
        own = [p for p in d['fits'] if ok(p)]
        parents = [p for p in self.fits_to(d) if ok(p) and p not in own]
        ids = ([p for p in own if not minor(p)] + parents[:8] + [p for p in own if minor(p)])[:12]
        html_ = self.slider('Сумісні товари', ids) if ids else ''
        if len(ids) < 4:
            def score(p):
                o = self.products[p]
                return (SequenceMatcher(None, d['name'], o['name']).ratio() + SequenceMatcher(None, d['sub'], o['sub']).ratio(), o['name'])
            near = sorted((p for p in self.by_cat.get(tuple(d['crumbs']), []) if ok(p) and p not in ids), key=score, reverse=True)[:8]
            if near:
                html_ += self.slider('Схожі товари', near)
        return html_

    def slider(self, title, ids):
        items = ''.join(f'<li class="tm-height-match">{self.cards[p]}</li>' for p in ids)
        return ('<div class="uk-section uk-section-small"><div class="uk-container"><div class="uk-visible-toggle">'
                f'<h2 class="uk-h4">{title}</h2><div data-uk-slider="finite: true"><div class="uk-position-relative"><div class="uk-slider-container">'
                '<ul class="uk-slider-items uk-grid uk-child-width-1-4@m uk-child-width-1-2@s uk-grid-match" data-uk-grid="">'
                f'{items}</ul></div>'
                '<a class="ua-slide ua-slide--prev" aria-label="Попередні товари" data-uk-slidenav-previous="" data-uk-slider-item="previous" href="#"></a>'
                '<a class="ua-slide ua-slide--next" aria-label="Наступні товари" data-uk-slidenav-next="" data-uk-slider-item="next" href="#"></a>'
                '</div></div></div></div></div>')

    def docs(self, d):
        rows = []
        for pat, slug in self.texts['leaflets']:
            if re.search(pat, d['name']):
                rows.append((f'Листівка {d["name"]}', f'downloads/ua/{slug}_lystivka_UA.pdf'))
        rows.append(('Каталог REFCO 2027-2028', CATALOGUE))
        out = ''
        for title, path in rows:
            size = os.path.getsize(os.path.join(ROOT, path)) / 1e6
            out += ('<li class="uk-cover-container"><div class="uk-grid" data-uk-grid="">'
                    f'<div class="uk-width-expand">{esc(title)}</div><div class="uk-width-auto"><span class="ua-lang ua-lang--ua">українською</span></div>'
                    f'<div class="uk-width-1-5">PDF, {f"{size:.1f}".replace(".", ",")} МБ</div>'
                    '<div class="uk-width-auto"><span class="uk-icon uk-text-primary" data-uk-icon="download"></span></div></div>'
                    f'<a class="uk-cover" data-uk-cover="" href="../{path}" target="_blank"></a></li>')
        return out

    # ------------------------------------------------------------ pages

    def product_page(self, s, d):
        s = strip_block(OLD_CTA.sub('', s), 'cta')
        for name in ('bar', 'why', 'info', 'docs'):
            s = strip_block(s, name)
        if d['sell']:
            i = s.find(HEAD_BOX)
            j = close_div(s, i)
            s = s[:j] + block('cta', self.cta(d)) + s[j:]
            s = s.replace('</body>', block('bar', self.bar(d)) + '</body>', 1)
            why, info = self.why(d), self.info(d)
            a, b = s.find(DESC_BOX), s.find(INFO_SECTION)
            if why and 0 <= a < b:
                a += len(DESC_BOX)
                s = s[:a] + block('why', why) + s[a:]
            if info and 0 <= a < b:
                k = close_div(s, s.find(DESC_BOX)) - len('</div>')
                s = s[:k] + block('info', info) + s[k:]
            elif info and b >= 0:
                s = s[:b] + block('info', f'<div class="uk-section"><div class="uk-container uk-container-xsmall">{info}</div></div>') + s[b:]
        s = replace_section(s, 'order', NEWS, self.order(d) if d['sell'] else '')
        s = replace_section(s, 'related', OTHERS, self.related(d))
        return self.documents(s, d)

    def documents(self, s, d):
        i = s.find('<div class="tm-documents')
        if i < 0:
            return s
        j = close_div(s, i)
        box = s[i:j]

        def lang(m):
            codes = re.search(r'_([a-z]{2}(?:-[a-z]{2})*)\.pdf$', m.group(3))
            codes = codes.group(1).split('-') if codes else []
            label = ', '.join(c.upper() for c in codes) if codes and set(codes) <= LANGS else ''
            return f'{m.group(1)}<span class="uk-text-lighter">{label}</span>{m.group(2)}{m.group(3)}"'
        box = re.sub(r'((?:(?!</li>).)*?)<span class="uk-text-lighter">[^<]*</span>((?:(?!</li>).)*?href=")([^"]*)"', lang, box, flags=re.S)
        ul = re.search(r'<ul class="uk-list uk-list-divider uk-list-large">', box)
        rows = block('docs', self.docs(d))
        if ul:
            box = box[:ul.end()] + rows + box[ul.end():]
        else:
            k = box.find('>') + 1
            box = box[:k] + block('docs', f'<ul class="uk-list uk-list-divider uk-list-large">{self.docs(d)}</ul>') + box[k:]
        return s[:i] + box + s[j:]

    def common(self, s, rel):
        """Search button and assets, on every page with the site header."""
        pre = '../' * rel.count('/')
        for name in ('head', 'search', 'js'):
            s = strip_block(s, name)
        i = s.find('<div class="uk-navbar-right"><div><ul class="uk-navbar-nav">')
        if i < 0:
            return s
        catalogue = pre + 'products/index.html'
        k = close_div(s, i) - len('</div>')
        s = s[:k] + block('search', f'<a class="ua-search-open" data-ua-search="" href="{catalogue}" title="Пошук за артикулом або назвою">'
                          '<span aria-hidden="true" data-uk-icon="ref-search"></span><span class="ua-search-open__label">Пошук</span></a>') + s[k:]
        s = re.sub(r'(<a class="uk-navbar-item uk-navbar-toggle[^"]*")(?: data-ua-search="" aria-label="Пошук")?( data-uk-icon="ref-search")',
                   r'\1 data-ua-search="" aria-label="Пошук"\2', s)
        s = s.replace('</head>', block('head', f'<link href="{pre}{self.version("build/js/ua-shop.css")}" rel="stylesheet"/>') + '</head>', 1)
        js = (f'<script defer="" data-index="{pre}{self.version("build/js/ua-search-index.json")}" data-base="{pre}products/" '
              f'data-phone="{esc(self.phone)}" src="{pre}{self.version("build/js/ua-search.js")}"></script>')
        s = s.replace('</body>', block('js', js) + '</body>', 1)
        if rel == 'products/index.html':
            s = strip_block(s, 'field')
            field = ('<button class="ua-search-field" data-ua-search="" type="button"><span aria-hidden="true" data-uk-icon="ref-search"></span>'
                     'Артикул, модель або назва, наприклад 4688733</button>')
            k = close_div(s, s.find('<div class="uk-flex uk-flex-between uk-margin-large-bottom', s.find('<main')))
            s = s[:k] + block('field', field) + s[k:]
        return s

    def write_index(self):
        """[article, name, description, file, in sale] per product, sorted so that repeated builds are identical."""
        rows = [[d['sku'], d['name'], d['sub'], d['file'], int(d['sell'])]
                for d in sorted(self.products.values(), key=lambda d: int(d['id']))]
        data = json.dumps(rows, ensure_ascii=False, separators=(',', ':')) + '\n'
        path = os.path.join(ROOT, 'build/js/ua-search-index.json')
        if not os.path.exists(path) or open(path, encoding='utf-8').read() != data:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(data)

    def run(self):
        self.write_index()
        changed = 0
        for rel in self.rels:
            o = s = read(rel)
            m = re.match(r'products/.*~p(\d+)\.html$', rel)
            if m:
                s = self.product_page(s, self.products[m.group(1)])
            s = self.common(s, rel)
            if s != o:
                with open(os.path.join(ROOT, rel), 'w', encoding='utf-8') as f:
                    f.write(s)
                changed += 1
        return changed


def apply(rels):
    n = Shop(rels).run()
    print(f'shop: products and search applied, changed: {n}')
