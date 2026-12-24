#!/usr/bin/env python3
"""Builds the editable parts of the REFCO UA site from content/ (what the admin at /admin edits).

Idempotent, Python 3.8+, no third-party libraries. Run it BEFORE the other two scripts:

    python3 tools/cms/build.py
    python3 tools/postprocess/apply_fixes.py
    python3 tools/seo/apply_seo.py

The GitHub Action .github/workflows/cms-build.yml runs all three after every change in content/.

What comes from where:
  content/settings/company.json  -> contacts block on kontakty.html, footer contacts and social
                                    links on every page; a changed phone/street/company name is
                                    also replaced in the text of every page; apply_seo.py reads it.
  content/settings/faq.json      -> FAQ on kontakty.html (apply_seo.py renders it with JSON-LD).
  content/settings/partners.json -> title, intro and call-to-action of partnery.html.
  content/partners/*.json        -> partnery.html: map (Leaflet + OpenStreetMap), filters, cards;
                                    "Партнери" item in the main menu of every page.
  content/news/*.json            -> news/<slug>.html + cards on news.html and the home page.
  content/porady/*.json          -> porady/<slug>.html + porady.html (tips for technicians) and the
                                    "Поради" menu item. A tip goes live at 15:00 Kyiv time on its
                                    date: the scheduled CMS build (cms-build.yml) publishes it, so a
                                    queue of future-dated tips becomes a weekly auto-posting plan.
  content/pages/*.json           -> imprint.html, agb.html, privacy-policy.html (fixed) and any
                                    extra page <slug>.html; extra pages can get a footer button.
Files this script created earlier and whose content entry was deleted are removed
(list in tools/cms/state.json).
"""
import datetime
import glob
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blocks  # noqa: E402  (tools/cms/blocks.py)
from sanitize import DATA_IMAGE, sanitize, url_scheme  # noqa: E402  (tools/cms/sanitize.py)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
CONTENT = os.path.join(ROOT, 'content')
STATE_PATH = os.path.join(os.path.dirname(__file__), 'state.json')
SEO_CFG_PATH = os.path.join(ROOT, 'tools', 'seo', 'config.json')
SHELL_SRC = 'kontakty.html'
EXCLUDE_DIRS = {'.git', 'tools', 'node_modules', 'admin', 'content', 'deploy', 'docs', '.github'}
NAV_SKIP = ('landing/',)  # the landing page has its own one-page menu

MONTHS = ['січня', 'лютого', 'березня', 'квітня', 'травня', 'червня', 'липня', 'серпня',
          'вересня', 'жовтня', 'листопада', 'грудня']
KINDS = {
    'distributor': "Дистриб'ютор",
    'dealer': 'Дилер',
    'service': 'Сервісний центр',
    'partner': 'Партнер',
}
KINDS_PLURAL = {'distributor': "Дистриб'ютори", 'dealer': 'Дилери', 'service': 'Сервісні центри', 'partner': 'Партнери'}

# ---------------------------------------------------------------- helpers


def esc(s):
    return html.escape(str(s or ''), quote=False).replace('"', '&quot;')


def read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        return f.read()


OWNED = set()  # pages this script created earlier (tools/cms/state.json)


def may_create(rel):
    """An entry from the admin never replaces a page the generator did not create itself
    (a page named "downloads" must not overwrite downloads.html and later delete it)."""
    if rel in OWNED or not os.path.exists(os.path.join(ROOT, rel)):
        return True
    print(f'cms: {rel} already exists and is not managed by the admin, entry skipped', file=sys.stderr)
    return False


def write(rel, content):
    p = os.path.join(ROOT, rel)
    old = None
    if os.path.exists(p):
        with open(p, encoding='utf-8') as f:
            old = f.read()
    if old != content:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(content)
        return True
    return False


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def load_dir(sub):
    items = []
    for p in sorted(glob.glob(os.path.join(CONTENT, sub, '*.json'))):
        d = load_json(p, {}) or {}
        d['_slug'] = os.path.splitext(os.path.basename(p))[0]
        items.append(d)
    return items


def published(d):
    return d.get('published', True) is not False


def prefix_for(rel):
    return '../' * rel.replace(os.sep, '/').count('/')


def ua_date(value):
    try:
        d = datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        return str(value or '')
    return f'{d.day} {MONTHS[d.month - 1]} {d.year}'


def tel(phone):
    digits = re.sub(r'\D', '', phone or '')
    if digits.startswith('0') and len(digits) == 10:
        digits = '38' + digits
    return '+' + digits if digits else ''


def media(url, prefix):
    """Uploaded files are saved as /build/uploads/...; the site uses relative paths."""
    url = (url or '').strip()
    if not url:
        return ''
    scheme = url_scheme(url)
    if scheme:  # javascript:, data:text/html and other schemes never reach a page
        return url if scheme in ('http', 'https', 'mailto', 'tel') or DATA_IMAGE.fullmatch(url) else ''
    if url.startswith(('//', '#')):
        return url
    return prefix + url.lstrip('/')


def site_pages():
    out = []
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(x for x in dirs if x not in EXCLUDE_DIRS)
        for f in sorted(files):
            if f.endswith('.html'):
                out.append(os.path.relpath(os.path.join(d, f), ROOT).replace(os.sep, '/'))
    return out


def replace_block(s, name, inner):
    """Replace <!--cms:name-->...<!--/cms:name--> content; returns (new, found)."""
    pat = re.compile(r'<!--cms:%s-->.*?<!--/cms:%s-->' % (name, name), re.S)
    if not pat.search(s):
        return s, False
    return pat.sub(lambda _: f'<!--cms:{name}-->{inner}<!--/cms:{name}-->', s), True


# ---------------------------------------------------------------- markdown (small subset)

INLINE_CODE = re.compile(r'`([^`]+)`')


def md_inline(t, prefix):
    codes = []

    def keep_code(m):
        codes.append(m.group(1))
        return f'\x00{len(codes) - 1}\x00'

    t = INLINE_CODE.sub(keep_code, t)
    t = html.escape(t, quote=False)

    def img(m):
        return f'<img alt="{m.group(1).replace(chr(34), "&quot;")}" src="{esc(media(html.unescape(m.group(2)), prefix))}" loading="lazy"/>'

    def link(m):
        href = html.unescape(m.group(2)).strip()
        ext = re.match(r'^https?://', href) and 'refco.com.ua' not in href
        attrs = ' target="_blank" rel="noopener noreferrer"' if ext else ''
        if not re.match(r'^(https?:|mailto:|tel:|#)', href):
            href = media(href, prefix)
        return f'<a href="{esc(href)}"{attrs}>{m.group(1)}</a>'

    t = re.sub(r'!\[([^\]]*)\]\(([^)\s]+)(?:\s+&quot;[^)]*&quot;)?\)', img, t)
    t = re.sub(r'\[([^\]]+)\]\(([^)\s]+)(?:\s+&quot;[^)]*&quot;)?\)', link, t)
    t = re.sub(r'\*\*(.+?)\*\*|__(.+?)__', lambda m: f'<strong>{m.group(1) or m.group(2)}</strong>', t)
    t = re.sub(r'(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)|(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w])',
               lambda m: f'<em>{m.group(1) or m.group(2)}</em>', t)
    t = re.sub(r'~~(.+?)~~', r'<del>\1</del>', t)
    t = re.sub(r'(?: {2,}|\\)\n', '<br/>', t)
    t = t.replace('\n', ' ')
    return re.sub(r'\x00(\d+)\x00', lambda m: f'<code>{html.escape(codes[int(m.group(1))])}</code>', t)


def markdown(src, prefix=''):
    """Text from the admin -> HTML. Raw HTML in the text is allowed, but only harmless tags and
    attributes survive (tools/cms/sanitize.py): no scripts, event handlers or javascript: links."""
    removed = []
    out = sanitize(_markdown(src, prefix), removed)
    if removed:
        print(f'cms: removed unsafe HTML from a text: {", ".join(sorted(set(removed)))[:300]}', file=sys.stderr)
    return out


def _markdown(src, prefix=''):
    lines = (src or '').replace('\r\n', '\n').split('\n')
    out, para, i = [], [], 0

    def flush():
        if para:
            out.append(f'<p>{md_inline(chr(10).join(para), prefix)}</p>')
            para.clear()

    while i < len(lines):
        line = lines[i]
        st = line.strip()
        if not st:
            flush()
            i += 1
            continue
        m = re.match(r'^(#{1,6})\s+(.*?)\s*#*$', st)
        if m:
            flush()
            n = len(m.group(1))
            out.append(f'<h{n}>{md_inline(m.group(2), prefix)}</h{n}>')
            i += 1
            continue
        if re.match(r'^(-{3,}|\*{3,}|_{3,})$', st):
            flush()
            out.append('<hr/>')
            i += 1
            continue
        if st.startswith('<') and not para:
            block = []
            while i < len(lines) and lines[i].strip():
                block.append(lines[i])
                i += 1
            out.append('\n'.join(block))
            continue
        if st.startswith('>'):
            flush()
            block = []
            while i < len(lines) and lines[i].strip().startswith('>'):
                block.append(re.sub(r'^\s*>\s?', '', lines[i]))
                i += 1
            out.append(f'<blockquote>{_markdown(chr(10).join(block), prefix)}</blockquote>')
            continue
        lm = re.match(r'^([-*+]|\d+[.)])\s+', st)
        if lm:
            flush()
            ordered = lm.group(1)[0].isdigit()
            items = []
            while i < len(lines):
                s2 = lines[i].strip()
                m2 = re.match(r'^([-*+]|\d+[.)])\s+(.*)$', s2)
                if m2:
                    items.append([m2.group(2)])
                elif s2 and items and lines[i].startswith((' ', '\t')):
                    items[-1].append(s2)
                else:
                    break
                i += 1
            tag = 'ol' if ordered else 'ul'
            lis = ''.join(f'<li>{md_inline(chr(10).join(x), prefix)}</li>' for x in items)
            out.append(f'<{tag} class="uk-list uk-list-{"decimal" if ordered else "bullet"}">{lis}</{tag}>')
            continue
        para.append(line.rstrip('\n'))
        i += 1
    flush()
    return '\n'.join(out)


# ---------------------------------------------------------------- page shell

URL_ATTR = re.compile(r'\b(href|src|data-default-src|action)="([^"]*)"')
SRCSET_ATTR = re.compile(r'\bsrcset="([^"]*)"')


def is_relative(u):
    return bool(u) and not re.match(r'^([a-z][a-z0-9+.-]*:|//|/|#)', u, re.I)


def relocate(s, prefix):
    if not prefix:
        return s
    s = URL_ATTR.sub(lambda m: f'{m.group(1)}="{prefix + m.group(2) if is_relative(m.group(2)) else m.group(2)}"', s)

    def fix_set(m):
        parts = []
        for part in m.group(1).split(','):
            bits = part.strip().split(' ', 1)
            if bits and is_relative(bits[0]):
                bits[0] = prefix + bits[0]
            parts.append(' '.join(bits))
        return 'srcset="' + ', '.join(parts) + '"'

    return SRCSET_ATTR.sub(fix_set, s)


def shell():
    s = read(SHELL_SRC)
    s = re.sub(r'<!--seo-->.*?<!--/seo-->', '', s, flags=re.S)
    s = re.sub(r'<meta content="[^"]*" name="description"/>', '', s)
    s = re.sub(r'<link href="[^"]*" rel="canonical"/>', '', s)
    s = s.replace('<li class="uk-active">', '<li class="">')
    start = s.index('<main')
    start = s.index('>', start) + 1
    end = s.index('</main>')
    return s[:start], s[end:]


def make_page(rel, title, desc, main_html, active=None, extra_head=''):
    head, foot = shell()
    prefix = prefix_for(rel)
    head = re.sub(r'<title>.*?</title>', lambda _: f'<title>{esc(title)}</title>'
                  + (f'<meta content="{esc(desc)}" name="description"/>' if desc else ''), head, count=1, flags=re.S)
    if extra_head:
        head = head.replace('</head>', extra_head + '</head>', 1)
    page = relocate(head, prefix) + main_html + relocate(foot, prefix)
    if active:
        page = page.replace(f'<li class=""><a href="{prefix}{active}">', f'<li class="uk-active"><a href="{prefix}{active}">')
        page = page.replace(f'<li class=""><a class="uk-navbar-item-small" href="{prefix}{active}">',
                            f'<li class="uk-active"><a class="uk-navbar-item-small" href="{prefix}{active}">')
    return page


# ---------------------------------------------------------------- company / contacts

def company_blocks(c, prefix):
    name = esc(c.get('legal_name'))
    tagline = esc(c.get('tagline'))
    street, city = esc(c.get('street')), esc(c.get('city'))
    phones = [p for p in [c.get('phone_display')] + list(c.get('extra_phones') or []) if p]
    email, hours = c.get('email'), c.get('hours')

    foot = (f'<address><span class="uk-text-semibold">{name}</span><br/>{tagline}<br/>{street}<br/>'
            f'м. {city}, Україна</address><p class="uk-margin-remove-bottom">')
    foot += '<br/>'.join(f'<a class="uk-link-reset" href="tel:{tel(p)}">{esc(p)}</a>' for p in phones)
    if email:
        foot += f'<br/><a class="uk-link-reset" href="mailto:{esc(email)}">{esc(email)}</a>'
    if hours:
        foot += f'<br/>{esc(hours)}'
    foot += (f'<br/><a href="{prefix}certificate/refco-premium-distributor-2027.pdf" target="_blank" '
             f'rel="noopener noreferrer">Сертифікат дистриб\'ютора (PDF)</a></p>')

    cont = (f'<p class="uk-text-lead uk-text-semibold">{esc(c.get("legal_name_full"))}</p>\n'
            f'<p>{tagline}</p>\n'
            f'<p class="uk-margin-medium-top"><span class="uk-text-semibold">Адреса</span><br/>{street}<br/>'
            f'м. {city}, Україна</p>\n<p><span class="uk-text-semibold">Телефон</span><br/>'
            + '<br/>'.join(f'<a class="uk-link-reset" href="tel:{tel(p)}">{esc(p)}</a>' for p in phones) + '</p>\n')
    if email:
        cont += (f'<p><span class="uk-text-semibold">E-mail</span><br/>'
                 f'<a class="uk-link-reset" href="mailto:{esc(email)}">{esc(email)}</a></p>\n')
    if hours:
        cont += f'<p><span class="uk-text-semibold">Графік роботи</span><br/>{esc(hours)}</p>\n'
    if c.get('edrpou'):
        cont += f'<p><span class="uk-text-semibold">Код ЄДРПОУ</span><br/>{esc(c["edrpou"])}</p>\n'
    if phones:
        cont += f'<a class="uk-button uk-button-primary uk-margin-top" href="tel:{tel(phones[0])}">Зателефонувати</a>\n'

    icons = [('facebook', 'Facebook'), ('linkedin', 'Linkedin'), ('instagram', 'Instagram'), ('youtube', 'Youtube')]
    soc = c.get('socials') or {}
    used = [(k, t) for k, t in icons if url_scheme(str(soc.get(k) or '')) in ('http', 'https')]
    links = [f'<a class="uk-icon{" uk-margin-small-right" if i < len(used) - 1 else ""}" data-uk-icon="icon: ref-{k};" '
             f'href="{esc(soc[k])}" rel="noreferrer noopener" target="_blank" title="{t}"></a>' for i, (k, t) in enumerate(used)]
    # the heading is part of the block, so an empty socials list hides the whole line
    socials = (SOC_HEAD + '<div>' + ''.join(links) + '</div>') if links else ''
    return foot, cont, socials


FOOT_RE = re.compile(r'<address>.*?</address><p class="uk-margin-remove-bottom">.*?</p>', re.S)
SOC_HEAD = '<p class="uk-margin-medium-top">Стежте за нами в соцмережах</p>'
SOC_HEAD_RE = re.compile(r'<p class="uk-margin-medium-top">\s*Стежте за нами в соцмережах\s*</p>(<!--cms:socials-->)')
SOC_RE = re.compile(r'<div><a class="uk-icon[^"]*" data-uk-icon="icon: ref-facebook;".*?</a></div>', re.S)
CONT_RE = re.compile(r'(<div class="uk-width-1-2@m">\n)(<p class="uk-text-lead uk-text-semibold">.*?Зателефонувати</a>\n)(</div>)', re.S)


def footer_pages_html(pages, prefix):
    return ''.join(f'<div class="uk-margin-top"><a class="uk-button uk-button-primary" href="{prefix}{esc(p["_file"])}">'
                   f'{esc(p.get("footer_label") or p.get("title"))}</a></div>' for p in pages)


AGB_BTN_RE = re.compile(r'(<div class="uk-margin-top"><a class="uk-button uk-button-primary" href="(?:\.\./)*agb\.html">\s*Умови продажу\s*</a></div>)')


def company_replacements(c, prev):
    reps = []
    if prev:
        for key in ('phone_display', 'street', 'legal_name_full', 'legal_name'):
            if prev.get(key) and c.get(key) and prev[key] != c[key]:
                reps.append((prev[key], c[key]))
        if prev.get('phone_display') and c.get('phone_display') and tel(prev['phone_display']) != tel(c['phone_display']):
            reps.append((f'tel:{tel(prev["phone_display"])}', f'tel:{tel(c["phone_display"])}'))
    return reps


def replace_in_content(reps):
    """Old phone/street/name in FAQ, page texts etc. is replaced in content/ too (the Action commits it)."""
    if not reps:
        return
    for p in glob.glob(os.path.join(CONTENT, '**', '*.json'), recursive=True):
        if os.path.basename(p) == 'company.json':
            continue
        with open(p, encoding='utf-8') as f:
            raw = f.read()
        new = raw
        for a, b in reps:
            new = new.replace(json.dumps(a, ensure_ascii=False)[1:-1], json.dumps(b, ensure_ascii=False)[1:-1])
        if new != raw:
            with open(p, 'w', encoding='utf-8') as f:
                f.write(new)


def apply_site_wide(c, prev, footer_pages, partners_nav, highlight=None, announcement=None):
    """Footer contacts, socials, footer page buttons, menu item, text replacements on every page."""
    reps = company_replacements(c, prev)
    changed = 0
    for rel in site_pages():
        s = read(rel)
        o = s
        prefix = prefix_for(rel)
        foot, _, socials = company_blocks(c, prefix)
        for a, b in reps:
            s = s.replace(a, b)
        s, ok = replace_block(s, 'footer-contacts', foot)
        if not ok:
            s = FOOT_RE.sub(lambda _: f'<!--cms:footer-contacts-->{foot}<!--/cms:footer-contacts-->', s, count=1)
        s = SOC_HEAD_RE.sub(r'\1', s)  # older pages: heading sat outside the block
        s, ok = replace_block(s, 'socials', socials)
        if not ok:
            s = SOC_RE.sub(lambda _: f'<!--cms:socials-->{socials}<!--/cms:socials-->', s, count=1)
        fp = footer_pages_html(footer_pages, prefix)
        s, ok = replace_block(s, 'footer-pages', fp)
        if not ok:
            s = AGB_BTN_RE.sub(lambda m: m.group(1) + f'<!--cms:footer-pages-->{fp}<!--/cms:footer-pages-->', s, count=1)
        if not rel.startswith(NAV_SKIP):
            s = nav_item(s, prefix, partners_nav)
        s = blocks.apply_blocks(s, rel, prefix, highlight, announcement)
        if s != o:
            write(rel, s)
            changed += 1
    return changed


NAV_D = '<li class="{cls}"><a href="{p}partnery.html">Партнери</a></li>'
NAV_M = ('<li class="{cls}"><a class="uk-navbar-item-small" href="{p}partnery.html"><div class="tm-vertical-nav-padding '
         'uk-flex uk-flex-between uk-width-1-1"><span class="">Партнери</span></div></a></li>')


def _nav_remove(s, href, label):
    s = re.sub(r'<li class="[^"]*"><a href="(?:\.\./)*%s">%s</a></li>' % (re.escape(href), label), '', s)
    return re.sub(r'<li class="[^"]*"><a class="uk-navbar-item-small" href="(?:\.\./)*%s"><div class="tm-vertical-nav-padding '
                  r'uk-flex uk-flex-between uk-width-1-1"><span class="">%s</span></div></a></li>' % (re.escape(href), label), '', s)


def _nav_insert(s, p, href, label, cls, after_href, after_label):
    d = f'<li class="{cls}"><a href="{p}{href}">{label}</a></li>'
    m_ = (f'<li class="{cls}"><a class="uk-navbar-item-small" href="{p}{href}"><div class="tm-vertical-nav-padding '
          f'uk-flex uk-flex-between uk-width-1-1"><span class="">{label}</span></div></a></li>')
    a = re.escape(after_href)
    s = re.sub(r'(<li class="[^"]*"><a href="(?:\.\./)*%s">%s</a></li>)' % (a, after_label), lambda m: m.group(1) + d, s, count=1)
    s = re.sub(r'(<li class="[^"]*"><a class="uk-navbar-item-small" href="(?:\.\./)*%s"><div class="tm-vertical-nav-padding '
               r'uk-flex uk-flex-between uk-width-1-1"><span class="">%s</span></div></a></li>)' % (a, after_label),
               lambda m: m.group(1) + m_, s, count=1)
    return s


def nav_item(s, p, show):
    """Menu: "Поради" takes the place of the old "Блог" item (blog removed 2026-12-16), "Партнери" follows it.
    "Події" (REFCO trade fairs) removed 2026-12-20: events.html redirects to news.html."""
    s = _nav_remove(s, 'events.html', 'Події')
    s = _nav_remove(s, 'partnery.html', 'Партнери')
    # the first build after the blog removal turns the old Блог item into a Поради anchor
    s = re.sub(r'(<li class=")[^"]*("><a href="(?:\.\./)*)blog\.html">Блог</a></li>', r'\1\2porady.html">Поради</a></li>', s)
    s = re.sub(r'(<li class=")[^"]*("><a class="uk-navbar-item-small" href="(?:\.\./)*)blog\.html("><div class="tm-vertical-nav-padding '
               r'uk-flex uk-flex-between uk-width-1-1"><span class="">)Блог(</span></div></a></li>)', r'\1\2porady.html\3Поради\4', s)
    tips_active = '<!--cms:tips-page-->' in s
    s = re.sub(r'<li class="[^"]*">(<a href="(?:\.\./)*porady\.html">Поради</a></li>)',
               lambda m: f'<li class="{"uk-active" if tips_active else ""}">' + m.group(1), s)
    s = re.sub(r'<li class="[^"]*">(<a class="uk-navbar-item-small" href="(?:\.\./)*porady\.html">)',
               lambda m: f'<li class="{"uk-active" if tips_active else ""}">' + m.group(1), s)
    if show:
        cls = 'uk-active' if p == '' and '<!--cms:partners-page-->' in s else ''
        s = _nav_insert(s, p, 'partnery.html', 'Партнери', cls, 'porady.html', 'Поради')
    return s


def update_kontakty(c):
    s = read('kontakty.html')
    _, cont, _ = company_blocks(c, '')
    s2, ok = replace_block(s, 'contacts', cont)
    if not ok:
        s2 = CONT_RE.sub(lambda m: m.group(1) + f'<!--cms:contacts-->{cont}<!--/cms:contacts-->' + m.group(3), s, count=1)
    q = f'{c.get("city")}, {c.get("street")}'
    from urllib.parse import quote
    s2 = re.sub(r'(<iframe height="360" loading="lazy" src="https://maps\.google\.com/maps\?q=)[^"&]*(&amp;output=embed" style="border:0" title=")[^"]*(")',
                lambda m: m.group(1) + quote(q) + m.group(2) + esc('Карта: ' + q) + m.group(3), s2)
    return write('kontakty.html', s2)


# ---------------------------------------------------------------- partners

def geo(p):
    loc = p.get('location')
    try:
        if isinstance(loc, str) and loc.strip():
            loc = json.loads(loc)
        if isinstance(loc, dict) and loc.get('type') == 'Point':
            lng, lat = loc['coordinates'][:2]
            return float(lat), float(lng)
    except (ValueError, KeyError, TypeError):
        pass
    return None


def partner_card(p):
    kind = KINDS.get(p.get('kind'), KINDS['partner'])
    logo = media(p.get('logo'), '')
    initials = ''.join(w[0] for w in re.sub(r'[«»"\'.,]|ТОВ|ФОП|ПП', ' ', p.get('title', '')).split()[:2]).upper() or 'R'
    place = ', '.join(x for x in [p.get('city'), p.get('region')] if x)
    phones = [x for x in (p.get('phones') or []) if x]
    lines = []
    if p.get('address'):
        lines.append(f'<span class="uk-text-semibold">Адреса</span><br/>{esc(p["address"])}')
    if phones:
        lines.append('<span class="uk-text-semibold">Телефон</span><br/>' + '<br/>'.join(
            f'<a class="uk-link-reset" href="tel:{tel(x)}">{esc(x)}</a>' for x in phones))
    if p.get('email'):
        lines.append(f'<span class="uk-text-semibold">E-mail</span><br/><a class="uk-link-reset" href="mailto:{esc(p["email"])}">{esc(p["email"])}</a>')
    if p.get('website'):
        w = p['website'] if re.match(r'^https?://', p['website']) else 'https://' + p['website']
        label = re.sub(r'^https?://(www\.)?', '', w).rstrip('/')
        lines.append(f'<span class="uk-text-semibold">Сайт</span><br/><a href="{esc(w)}" target="_blank" rel="noopener noreferrer">{esc(label)}</a>')
    if p.get('hours'):
        lines.append(f'<span class="uk-text-semibold">Графік роботи</span><br/>{esc(p["hours"])}')
    g = geo(p)
    pos = f' data-lat="{g[0]:.6f}" data-lng="{g[1]:.6f}"' if g else ''
    maps_q = ', '.join(x for x in [p.get('region'), p.get('city'), p.get('address')] if x) or p.get('title', '')
    from urllib.parse import quote
    media_html = (f'<img src="{esc(logo)}" alt="{esc(p.get("title"))}" loading="lazy"/>' if logo
                  else f'<span class="cms-partner__initials">{esc(initials[:2])}</span>')
    body = ''.join(f'<p class="uk-margin-small">{x}</p>' for x in lines)
    if p.get('description'):
        body += f'<p class="uk-text-small uk-margin-small">{esc(p["description"])}</p>'
    return (f'<div class="cms-partner-item" data-kind="{esc(p.get("kind") or "partner")}" data-region="{esc(p.get("region") or "")}"'
            f' data-id="{esc(p["_slug"])}"{pos}><article class="uk-card uk-card-default uk-card-body cms-partner" id="p-{esc(p["_slug"])}">'
            f'<div class="cms-partner__logo">{media_html}</div>'
            f'<div class="uk-text-small uk-text-primary uk-text-semibold">{esc(kind)}</div>'
            f'<h3 class="uk-h4 uk-margin-small-top uk-margin-remove-bottom">{esc(p.get("title"))}</h3>'
            f'<div class="uk-text-muted uk-text-small uk-margin-small-bottom">{esc(place)}</div>{body}'
            f'<div class="uk-margin-small-top">'
            + (f'<button class="uk-button uk-button-text cms-show-on-map" type="button">Показати на карті</button> &nbsp; ' if g else '')
            + f'<a class="uk-button uk-button-text" href="https://www.google.com/maps/search/?api=1&amp;query={quote(maps_q)}" '
              f'target="_blank" rel="noopener noreferrer">Маршрут</a></div></article></div>')


def build_partners(partners, settings):
    items = sorted([p for p in partners if published(p)],
                   key=lambda p: (not p.get('featured'), int(p.get('order') or 100), p.get('title', '')))
    s = settings or {}
    title = s.get('title') or "Дистриб'ютори та партнери"
    intro = s.get('intro') or ''
    kinds_used = [k for k in KINDS if any((p.get('kind') or 'partner') == k for p in items)]
    regions = sorted({p.get('region') for p in items if p.get('region')})
    filt = ''
    if len(items) > 1:
        btns = '<button class="uk-button uk-button-primary uk-button-small cms-kind" data-kind="" type="button">Усі</button>' + ''.join(
            f'<button class="uk-button uk-button-default uk-button-small cms-kind" data-kind="{k}" type="button">{esc(KINDS_PLURAL[k])}</button>'
            for k in kinds_used) if len(kinds_used) > 1 else ''
        sel = ''
        if len(regions) > 1:
            sel = ('<select class="uk-select uk-form-width-medium uk-form-small cms-region" aria-label="Область">'
                   '<option value="">Усі області</option>' + ''.join(f'<option>{esc(r)}</option>' for r in regions) + '</select>')
        if btns or sel:
            filt = f'<div class="uk-flex uk-flex-wrap uk-flex-middle cms-partner-filters">{btns}{sel}</div>'
    cards = ''.join(partner_card(p) for p in items)
    if not items:
        cards = '<p class="uk-text-muted">Перелік партнерів незабаром з\'явиться на цій сторінці.</p>'
    has_map = any(geo(p) for p in items)
    map_html = '<div id="cms-partner-map" class="cms-partner-map uk-margin-medium-bottom" aria-label="Карта партнерів"></div>' if has_map else ''
    cta = ''
    if s.get('cta_title') or s.get('cta_text'):
        cta = ('<div class="uk-section uk-section-muted"><div class="uk-container uk-container-small uk-text-center">'
               f'<h2>{esc(s.get("cta_title"))}</h2><div class="tm-divider uk-margin-medium-bottom uk-margin-auto"></div>'
               f'<div class="uk-text-lead">{markdown(s.get("cta_text"), "")}</div>'
               '<a class="uk-button uk-button-primary uk-margin-top" href="kontakty.html">Зв\'язатися з нами</a></div></div>')
    main = ('<!--cms:partners-page--><div class="uk-section tm-section-large-bottom"><div class="uk-container">'
            f'<h1 class="uk-margin-medium-bottom">{esc(title)}</h1>'
            + (f'<div class="uk-text-lead uk-margin-medium-bottom">{markdown(intro, "")}</div>' if intro else '')
            + map_html + filt
            + f'<div class="uk-grid uk-grid-medium uk-child-width-1-2@s uk-child-width-1-3@m uk-grid-match cms-partner-grid" data-uk-grid="">{cards}</div>'
            '<p class="uk-text-muted uk-margin-medium-top cms-partner-empty" hidden>За вибраними умовами партнерів немає.</p>'
            '</div></div>' + cta)
    head_extra = ''
    if has_map:
        head_extra = ('<link href="build/vendor/leaflet/leaflet.css" rel="stylesheet"/>'
                      '<script defer src="build/vendor/leaflet/leaflet.js"></script>')
    head_extra += '<link href="build/js/ua-cms.css" rel="stylesheet"/><script defer src="build/js/ua-partners.js"></script>'
    desc = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', markdown(intro))).strip() or title
    page = make_page('partnery.html', title, desc[:300], main, active='partnery.html', extra_head=head_extra)
    return write('partnery.html', page), bool(items)


# ---------------------------------------------------------------- news

def news_card(n, prefix, home=False, section='news'):
    img = media(n.get('image'), prefix) or prefix + 'build/images/og-refco-ua.jpg'
    date = ua_date(n.get('date'))
    return (f'<div><article class="uk-card uk-card-default uk-card-hover uk-position-relative">'
            f'<div class="uk-card-media-top uk-cover-container uk-margin-small-bottom"><canvas height="300" width="580"></canvas>'
            f'<img alt="{esc(n.get("title"))}" class="uk-cover" data-uk-cover="" src="{esc(img)}" loading="lazy"/></div>'
            f'<div class="uk-card-body uk-flex uk-flex-column uk-flex-between"><div><div> {date} </div>'
            f'<h2 class="uk-h5 uk-text-primary uk-margin-medium-bottom uk-margin-top">{esc(n.get("title"))}</h2></div>'
            f'<div><div class="uk-button uk-button-primary">Читати далі</div></div></div>'
            f'<a class="uk-position-cover" href="{prefix}{section}/{esc(n["_slug"])}.html" aria-label="{esc(n.get("title"))}"></a></article></div>')


def news_page(n):
    rel = f'news/{n["_slug"]}.html'
    p = '../'
    date = ua_date(n.get('date'))
    back = (f'<a class="uk-link-reset uk-text-small" href="../news.html"><span class="uk-icon uk-margin-small-right" '
            f'data-uk-icon="icon: ref-back; ratio: 1;"></span> Назад до огляду </a>')
    main = ('<div class="uk-section tm-section-large-bottom uk-section-muted">'
            f'<div class="uk-container uk-margin-bottom uk-hidden@s"><div class="uk-flex uk-flex-between"><div>{back}</div><div> {date} </div></div></div>'
            '<div class="uk-container"><div class="uk-grid" data-uk-grid="">'
            f'<div class="uk-width-1-5@m uk-visible@s">{back}</div>'
            '<div class="uk-width-3-5@m uk-flex uk-flex-center"><div class="uk-width-4-5">'
            f'<h1 class="uk-text-center uk-text-break uk-margin-remove uk-text-primary">{esc(n.get("title"))}</h1></div></div>'
            f'<div class="uk-width-1-5@m uk-text-small uk-text-right@m uk-visible@s"> {date} </div></div></div>')
    if n.get('summary'):
        main += f'<div class="uk-container uk-container-xsmall uk-margin-large-top uk-margin-mlarge-bottom"><div class="uk-text-bold"> {esc(n["summary"])} </div></div>'
    if n.get('image'):
        main += (f'<div class="uk-container uk-margin-mlarge"><img alt="{esc(n.get("title"))}" class="uk-width-1-1" '
                 f'src="{esc(media(n["image"], p))}"/></div>')
    main += f'<div class="uk-container uk-container-xsmall uk-margin-mlarge cms-body">{markdown(n.get("body"), p)}</div>'
    gallery = [g for g in (n.get('gallery') or []) if g]
    if gallery:
        main += '<div class="uk-container uk-margin-xlarge-top"><div class="uk-grid uk-child-width-1-3@m uk-child-width-1-2@s" data-uk-grid="" data-uk-lightbox="">'
        for g in gallery:
            u = esc(media(g if isinstance(g, str) else g.get('image'), p))
            main += (f'<div><a class="uk-inline uk-cover-container uk-display-block" href="{u}"><canvas height="320" width="560"></canvas>'
                     f'<img alt="" class="uk-cover" data-uk-cover="" src="{u}" loading="lazy"/></a></div>')
        main += '</div></div>'
    main += (f'<div class="uk-text-center uk-margin-large"><a class="uk-link" href="../news.html"><span class="uk-icon uk-margin-small-right" '
             f'data-uk-icon="icon: ref-back; ratio: 1;"></span> Назад до огляду </a></div></div>')
    # apply_seo.py turns a page-relative og:image into an absolute URL
    og = f'<meta content="{esc(media(n["image"], p))}" property="og:image"/>' if n.get('image') else ''
    page = make_page(rel, n.get('title', ''), n.get('summary', ''), main,
                     extra_head='<link href="build/js/ua-cms.css" rel="stylesheet"/>' + og)
    return rel, page


NEWS_GRID_RE = re.compile(r'(<div class="uk-grid uk-child-width-1-3@l uk-child-width-1-2@s uk-child-width-1-1 uk-grid-match tm-news"[^>]*>)')
HOME_GRID_RE = re.compile(r'(<h2>Новини</h2><div class="uk-grid uk-child-width-1-2@s uk-child-width-1-3@m uk-grid-match[^"]*"[^>]*>)')
HOME_LIMIT = 3


def build_news(news):
    items = sorted([n for n in news if published(n) and may_create(f'news/{n["_slug"]}.html')],
                   key=lambda n: str(n.get('date', '')), reverse=True)
    files = []
    for n in items:
        rel, page = news_page(n)
        write(rel, page)
        files.append(rel)
    cards = ''.join(news_card(n, '') for n in items)
    s = read('news.html')
    s2, ok = replace_block(s, 'news', cards)
    if not ok:
        s2 = NEWS_GRID_RE.sub(lambda m: m.group(1) + f'<!--cms:news-->{cards}<!--/cms:news-->', s, count=1)
    write('news.html', s2)
    home = read('index.html')
    hc = ''.join(news_card(n, '') for n in items[:HOME_LIMIT])
    hc += f'<style>.cms-home-news>div:nth-of-type(n+{HOME_LIMIT + 1}){{display:none}}</style>' if items else ''
    h2, ok = replace_block(home, 'home-news', hc)
    if not ok:
        h2 = HOME_GRID_RE.sub(lambda m: m.group(1) + f'<!--cms:home-news-->{hc}<!--/cms:home-news-->', home, count=1)
        h2 = h2.replace('<h2>Новини</h2><div class="uk-grid uk-child-width-1-2@s uk-child-width-1-3@m uk-grid-match"',
                        '<h2>Новини</h2><div class="uk-grid uk-child-width-1-2@s uk-child-width-1-3@m uk-grid-match cms-home-news"', 1)
    write('index.html', h2)
    return files


# ---------------------------------------------------------------- tips (porady)

TIP_HOUR = 15  # a tip goes live at 15:00 Kyiv time on its date


def kyiv_now():
    """Current Kyiv wall-clock time (EET/EEST) as a naive datetime."""
    utc = datetime.datetime.now(datetime.timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return utc.astimezone(ZoneInfo('Europe/Kyiv')).replace(tzinfo=None)
    except Exception:  # no tz database: EU DST rule (last Sunday of March/October, 01:00 UTC)
        def last_sunday(month):
            d = datetime.datetime(utc.year, month + 1, 1) - datetime.timedelta(days=1)
            return d - datetime.timedelta(days=(d.weekday() + 1) % 7)
        naive = utc.replace(tzinfo=None)
        summer = last_sunday(3).replace(hour=1) <= naive < last_sunday(10).replace(hour=1)
        return naive + datetime.timedelta(hours=3 if summer else 2)


def tip_due(d):
    try:
        day = datetime.date.fromisoformat(str(d.get('date'))[:10])
    except ValueError:
        return None
    return datetime.datetime(day.year, day.month, day.day, TIP_HOUR)


def tip_live(d, now):
    due = tip_due(d)
    return published(d) and due is not None and due <= now


def tip_page(n, others, phone):
    rel = f'porady/{n["_slug"]}.html'
    p = '../'
    date = ua_date(n.get('date'))
    topic = f'<span class="uk-label cms-tip-topic">{esc(n["topic"])}</span>' if n.get('topic') else ''
    back = (f'<a class="uk-link-reset uk-text-small" href="../porady.html"><span class="uk-icon uk-margin-small-right" '
            f'data-uk-icon="icon: ref-back; ratio: 1;"></span> Усі поради </a>')
    main = ('<!--cms:tips-page--><div class="uk-section tm-section-large-bottom uk-section-muted">'
            f'<div class="uk-container uk-margin-bottom uk-hidden@s"><div class="uk-flex uk-flex-between"><div>{back}</div><div> {date} </div></div></div>'
            '<div class="uk-container"><div class="uk-grid" data-uk-grid="">'
            f'<div class="uk-width-1-5@m uk-visible@s">{back}</div>'
            '<div class="uk-width-3-5@m uk-flex uk-flex-center"><div class="uk-width-4-5 uk-text-center">'
            f'{topic}<h1 class="uk-text-break uk-margin-small-top uk-margin-remove-bottom uk-text-primary">{esc(n.get("title"))}</h1></div></div>'
            f'<div class="uk-width-1-5@m uk-text-small uk-text-right@m uk-visible@s"> {date} </div></div></div>')
    if n.get('summary'):
        main += f'<div class="uk-container uk-container-xsmall uk-margin-large-top uk-margin-mlarge-bottom"><div class="uk-text-bold"> {esc(n["summary"])} </div></div>'
    if n.get('image'):
        main += (f'<div class="uk-container uk-container-small uk-margin-mlarge"><img alt="{esc(n.get("title"))}" class="uk-width-1-1 cms-tip-image" '
                 f'src="{esc(media(n["image"], p))}"/></div>')
    main += f'<div class="uk-container uk-container-xsmall uk-margin-mlarge cms-body cms-tip-body">{markdown(n.get("body"), p)}</div>'
    main += ('<div class="uk-container uk-container-xsmall uk-margin-large"><div class="uk-card uk-card-primary uk-card-body cms-tip-cta">'
             '<h2 class="uk-h4 uk-margin-small-bottom">Потрібна консультація щодо інструменту?</h2>'
             '<p class="uk-margin-remove-top">Підкажемо модель REFCO під ваші задачі, наявність і умови постачання.</p>'
             + (f'<a class="uk-button uk-button-default uk-margin-small-right" href="tel:{tel(phone)}">{esc(phone)}</a>' if phone else '')
             + '<a class="uk-button uk-button-default" href="../kontakty.html">Контакти</a></div></div>')
    if others:
        main += ('<div class="uk-container uk-margin-large-top"><h2 class="uk-h3">Інші поради</h2>'
                 '<div class="uk-grid uk-child-width-1-3@m uk-child-width-1-2@s uk-grid-match" data-uk-grid="">'
                 + ''.join(news_card(o, p, section='porady') for o in others) + '</div></div>')
    main += (f'<div class="uk-text-center uk-margin-large"><a class="uk-link" href="../porady.html"><span class="uk-icon uk-margin-small-right" '
             f'data-uk-icon="icon: ref-back; ratio: 1;"></span> Усі поради </a></div></div>')
    head = '<link href="build/js/ua-cms.css" rel="stylesheet"/>'
    if n.get('image'):
        head += f'<meta content="{esc(media(n["image"], p))}" property="og:image"/>'
    head += f'<meta content="{esc(str(n.get("date"))[:10])}" property="article:published_time"/>'
    page = make_page(rel, n.get('title', ''), n.get('summary', ''), main, active='porady.html', extra_head=head)
    return rel, page


def build_tips(tips, phone):
    now = kyiv_now()
    items = sorted([n for n in tips if tip_live(n, now) and may_create(f'porady/{n["_slug"]}.html')],
                   key=lambda n: str(n.get('date', '')), reverse=True)
    files = []
    for i, n in enumerate(items):
        others = (items[:i] + items[i + 1:])[:3]
        rel, page = tip_page(n, others, phone)
        write(rel, page)
        files.append(rel)
    cards = ''.join(news_card(n, '', section='porady') for n in items) or '<p class="uk-text-muted">Перші поради незабаром з\'являться тут.</p>'
    main = ('<!--cms:tips-page--><div class="uk-section uk-section-muted"><div class="uk-container">'
            '<h1 class="uk-margin-small-bottom">Поради майстру</h1>'
            '<div class="uk-text-lead uk-margin-medium-bottom">Практичні поради для монтажників кондиціонерів, теплових насосів '
            'і холодильного обладнання: вакуумування, пошук витоків, заправка, монтаж і діагностика. Нова порада щовівторка.</div>'
            '</div></div><div class="uk-section"><div class="uk-container">'
            '<div class="uk-grid uk-child-width-1-3@l uk-child-width-1-2@s uk-child-width-1-1 uk-grid-match" data-uk-grid="">'
            f'{cards}</div></div></div>')
    desc = ('Поради майстру від REFCO Україна: вакуумування, пошук витоків, заправка холодоагенту, монтаж і діагностика '
            'кондиціонерів та теплових насосів. Нова порада щовівторка.')
    write('porady.html', make_page('porady.html', 'Поради майстру', desc, main, active='porady.html',
                                   extra_head='<link href="build/js/ua-cms.css" rel="stylesheet"/>'))
    files.append('porady.html')
    return files


# ---------------------------------------------------------------- text pages

PAGE_RE = re.compile(r'(<main class="main-content" data-uk-height-viewport="expand: true">)(<div class="uk-section uk-section-default">.*?)(<div class="uk-section uk-section-xlarge uk-section-primary)', re.S)


def page_section(p, prefix):
    body = markdown(p.get('body'), prefix)
    parts = re.split(r'(?=<h2>)', body)
    panels = []
    for i, part in enumerate(x for x in parts if x.strip()):
        part = part.replace('<h2>', '<h2 class="uk-h4">', 1)
        hr = '<hr class="uk-margin-large"/>' if i else ''
        panels.append(f'<div class="uk-panel uk-margin-large-bottom">{hr}{part}</div>')
    return ('<div class="uk-section uk-section-default"><div class="uk-container">'
            f'<h1 class="uk-margin-large-bottom">{esc(p.get("title"))}</h1><div class="uk-grid uk-grid-match" data-uk-grid="">'
            f'<div class="uk-width-expand cms-body">{"".join(panels)}</div></div></div></div>')


def build_pages(fixed, extra):
    files = []
    for p in fixed + extra:
        rel = p['_file']
        sec = page_section(p, '')
        if os.path.exists(os.path.join(ROOT, rel)) and p in fixed:
            s = read(rel)
            s2, ok = replace_block(s, 'page', sec)
            if not ok:
                s2 = PAGE_RE.sub(lambda m: m.group(1) + f'<!--cms:page-->{sec}<!--/cms:page-->' + m.group(3), s, count=1)
            s2 = re.sub(r'<title>.*?</title>', lambda _: f'<title>{esc(p.get("title"))} | REFCO Україна</title>', s2, count=1, flags=re.S)
            write(rel, s2)
        else:
            write(rel, make_page(rel, p.get('title', ''), p.get('description', ''), f'<!--cms:page-->{sec}<!--/cms:page-->',
                                 extra_head='<link href="build/js/ua-cms.css" rel="stylesheet"/>'))
            files.append(rel)
    return files


# ---------------------------------------------------------------- main

def main():
    state = load_json(STATE_PATH, {}) or {}
    OWNED.update(state.get('generated') or [])
    company = load_json(os.path.join(CONTENT, 'settings', 'company.json'), {}) or {}
    if not company:
        print('content/settings/company.json missing', file=sys.stderr)
        return 1
    prev = state.get('company') or load_json(SEO_CFG_PATH, {})
    replace_in_content(company_replacements(company, prev))

    fixed = []
    for slug in ('imprint', 'agb', 'privacy-policy'):
        d = load_json(os.path.join(CONTENT, 'pages', slug + '.json'))
        if d:
            d['_slug'], d['_file'] = slug, slug + '.html'
            fixed.append(d)
    extra = []
    for d in load_dir('pages-extra'):
        if published(d):
            stem = re.sub(r'[^a-z0-9-]', '', d['_slug'].lower())
            d['_file'] = stem + '.html'
            if not stem or not may_create(d['_file']):
                continue
            if d['_file'] in {'index.html', 'kontakty.html', 'news.html', 'partnery.html', 'porady.html', '404.html'} | {f['_file'] for f in fixed}:
                continue
            extra.append(d)

    generated = []
    generated += build_pages(fixed, extra)
    _, has_partners = build_partners(load_dir('partners'), load_json(os.path.join(CONTENT, 'settings', 'partners.json'), {}))
    generated.append('partnery.html')
    generated += build_news(load_dir('news'))
    tip_files = build_tips(load_dir('porady'), company.get('phone_display', ''))
    generated += tip_files
    update_kontakty(company)
    footer_pages = [p for p in extra if p.get('show_in_footer')]
    settings = lambda name: load_json(os.path.join(CONTENT, 'settings', name + '.json'), {}) or {}
    blocks.build_home(settings('home'), read, write)
    blocks.build_downloads(load_dir('downloads'), read, write)
    n = apply_site_wide(company, prev, footer_pages, True, settings('highlight'), settings('announcement'))

    # remove pages generated earlier whose content entry is gone
    removed = []
    for rel in state.get('generated', []):
        if rel not in generated and os.path.exists(os.path.join(ROOT, rel)):
            os.remove(os.path.join(ROOT, rel))
            removed.append(rel)

    keep = {k: company.get(k) for k in ('phone_display', 'street', 'city', 'legal_name', 'legal_name_full')}
    new_state = {'company': keep, 'generated': sorted(set(generated))}
    if new_state != state:
        with open(STATE_PATH, 'w', encoding='utf-8') as f:
            json.dump(new_state, f, ensure_ascii=False, indent=2)
            f.write('\n')
    print(f'cms: {len(generated)} generated pages, {n} pages updated site-wide, removed: {removed or "-"}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
