"""Editable blocks of existing pages, used by tools/cms/build.py.

  content/settings/home.json          -> home page slider and "Наші переваги" (index.html)
  content/settings/highlight.json     -> block «Головне» near the bottom of ~1 800 pages
  content/settings/announcement.json  -> optional announcement bar at the top of every page
  content/downloads/*.json            -> own files on top of downloads.html

Every block sits between <!--cms:name--> markers; on the first run the original HTML is wrapped.
"""
import html
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))


def esc(s):
    return html.escape(str(s or ''), quote=False).replace('"', '&quot;')


SCHEMES = ('http', 'https', 'mailto', 'tel')


def link(url, prefix):
    """Address typed in the admin: a link to another site, a phone, an e-mail or a path on this site.
    Anything else with a scheme (javascript:, data: ...) is dropped."""
    url = (url or '').strip()
    if not url:
        return ''
    scheme = re.match(r'^([a-z][a-z0-9+.-]*):', re.sub(r'[\x00-\x20\x7f]+', '', url), re.I)
    if scheme:
        return url if scheme.group(1).lower() in SCHEMES else ''
    if re.match(r'^(//|#)', url):
        return url
    if url.startswith('/'):
        url = url[1:]
    return prefix + url.replace(' ', '%20')


def is_external(url):
    return bool(re.match(r'^https?://', url or '')) and 'refco.com.ua' not in url


def _a_attrs(url):
    return ' target="_blank" rel="noopener noreferrer"' if is_external(url) else ''


def wrap_or_replace(s, name, inner, pattern, group=0):
    """Replace marked block, or wrap the first match of pattern (its group) on the first run."""
    pat = re.compile(r'<!--cms:%s-->.*?<!--/cms:%s-->' % (name, name), re.S)
    if pat.search(s):
        return pat.sub(lambda _: f'<!--cms:{name}-->{inner}<!--/cms:{name}-->', s, count=1)
    m = pattern.search(s)
    if not m:
        return s
    a, b = m.span(group)
    return s[:a] + f'<!--cms:{name}-->{inner}<!--/cms:{name}-->' + s[b:]


# ------------------------------------------------------------------ «Головне» (site-wide)

HL_RE = re.compile(r'<div class="uk-grid uk-grid-collapse tm-highlight" data-uk-grid="">'
                   r'(<div class="uk-width-1-1 uk-cover-container"><div class="uk-grid uk-grid-collapse uk-height-1-1" data-uk-grid="">'
                   r'<div class="uk-width-2-5@m"><div class="uk-card uk-card-default uk-card-large uk-card-body uk-height-1-1 '
                   r'tm-highlight__content tm-header-slider__content"><div><h2 class="uk-text-primary">(?:Головне|Новинка: REFSCALE-S)</h2>'
                   r'.*?</div></div></div></div></div>)(?=</div></div></div></div>)', re.S)


def highlight_html(h, prefix):
    img = link(h.get('image'), prefix)
    btn = ''
    if h.get('link') and h.get('button'):
        u = link(h['link'], prefix)
        btn = f'<div class="uk-margin-medium"><a class="uk-button uk-button-primary" href="{esc(u)}"{_a_attrs(u)}> {esc(h["button"])} </a></div>'
    return ('<div class="uk-width-1-1 uk-cover-container"><div class="uk-grid uk-grid-collapse uk-height-1-1" data-uk-grid="">'
            '<div class="uk-width-2-5@m"><div class="uk-card uk-card-default uk-card-large uk-card-body uk-height-1-1 '
            'tm-highlight__content tm-header-slider__content"><div>'
            f'<h2 class="uk-text-primary">{esc(h.get("title") or "Головне")}</h2><div class="tm-border"></div>'
            f'<div class="uk-margin-large-top">{esc(h.get("text"))}</div>{btn}</div></div></div>'
            '<div class="uk-width-expand@m uk-flex-first uk-flex-last@m"><div class="uk-height-1-1 tm-highlight__image">'
            '<div class="uk-cover-container uk-height-1-1"><canvas class="uk-hidden@m" height="250" width="400"></canvas>'
            f'<img alt="{esc((h.get("text") or h.get("title") or "")[:120])}" class="uk-cover" data-uk-cover="" loading="lazy" src="{esc(img)}"/>'
            '</div></div></div></div></div>')


# ------------------------------------------------------------------ announcement bar (site-wide)

ANN_COLORS = {'green': ('#357067', '#fff'), 'yellow': ('#ffd200', '#1d2b28'), 'red': ('#b3261e', '#fff')}


def announce_html(a, prefix):
    if not a or not a.get('enabled') or not a.get('text'):
        return ''
    bg, fg = ANN_COLORS.get(a.get('color'), ANN_COLORS['green'])
    more = ''
    if a.get('link'):
        u = link(a['link'], prefix)
        more = (f' <a href="{esc(u)}"{_a_attrs(u)} style="color:{fg};text-decoration:underline;font-weight:600;white-space:nowrap">'
                f'{esc(a.get("link_label") or "Детальніше")}</a>')
    return (f'<div class="cms-announce" role="note" style="background:{bg};color:{fg};text-align:center;padding:9px 16px;'
            f'font-size:15px;line-height:1.4;position:relative;z-index:1000">{esc(a["text"])}{more}</div>')


BODY_RE = re.compile(r'(?<=<body>)()')


def apply_blocks(s, rel, prefix, highlight, announcement):
    if highlight:
        s = wrap_or_replace(s, 'highlight', highlight_html(highlight, prefix), HL_RE, 1)
    if '<!--cms:announce-->' in s or (announcement and announcement.get('enabled')):
        s = wrap_or_replace(s, 'announce', announce_html(announcement, prefix), BODY_RE, 1)
    return s


# ------------------------------------------------------------------ home page

SLIDES_RE = re.compile(r'(<ul class="uk-slider-items uk-grid uk-child-width-1-1 tm-header-slider"[^>]*>)(.*?)(</ul>)', re.S)
ADV_RE = re.compile(r'<div class="uk-section"><div class="uk-container"><h2>\s*Наші переваги\s*</h2></div></div>'
                    r'<div class="uk-section uk-section-muted"><div class="uk-container">'
                    r'<div class="uk-grid uk-child-width-1-3@m uk-child-width-1-2@s uk-grid-large uk-grid-match" data-uk-grid="">'
                    r'.*?</div></div></div>(?=<section)', re.S)


def slide_html(sl):
    u = link(sl.get('link'), '')
    btn = (f'<div class="uk-margin-medium"><a class="uk-button uk-button-primary" href="{esc(u)}"{_a_attrs(u)}> '
           f'{esc(sl.get("button") or "Детальніше")} </a></div>') if u else ''
    sub = f'<h2 class="uk-h5 uk-flex-first uk-text-medium uk-margin-remove">{esc(sl["subtitle"])}</h2>' if sl.get('subtitle') else ''
    return ('<li class="uk-width-1-1 uk-cover-container"><div class="uk-grid uk-grid-collapse uk-height-1-1" data-uk-grid="">'
            '<div class="uk-width-2-5@m"><div class="uk-card uk-card-primary uk-card-large uk-card-body uk-height-1-1 tm-header-slider__content">'
            f'<div><div class="uk-flex uk-flex-column"><h1>{esc(sl.get("title"))}</h1>{sub}</div><div>{esc(sl.get("text"))}</div>{btn}</div></div></div>'
            '<div class="uk-width-expand@m uk-flex-first uk-flex-last@m"><div class="uk-height-1-1 tm-header-slider__image">'
            '<div class="uk-cover-container uk-height-1-1"><canvas class="uk-hidden@m" height="400"></canvas>'
            f'<img alt="{esc(" - ".join(x for x in [sl.get("title"), sl.get("subtitle")] if x))}" class="uk-cover" data-uk-cover="" '
            f'src="{esc(link(sl.get("image"), ""))}"/></div></div></div></div></li>')


def advantages_html(home):
    items = ''.join(
        f'<div class="uk-inline"><h2 class="uk-h4 uk-text-medium uk-text-primary">{esc(a.get("title"))}</h2><p>{esc(a.get("text"))}</p>'
        + (f'<div class="uk-margin-medium-top"><a class="uk-button uk-button-primary" href="{esc(link(a["link"], ""))}"{_a_attrs(a["link"])}> '
           f'{esc(a.get("button") or "Дізнатися більше")} </a></div>' if a.get('link') else '') + '</div>'
        for a in home.get('advantages') or [])
    return (f'<div class="uk-section"><div class="uk-container"><h2> {esc(home.get("advantages_title") or "Наші переваги")} </h2></div></div>'
            '<div class="uk-section uk-section-muted"><div class="uk-container">'
            f'<div class="uk-grid uk-child-width-1-3@m uk-child-width-1-2@s uk-grid-large uk-grid-match" data-uk-grid="">{items}</div></div></div>')


def build_home(home, read, write):
    if not home:
        return
    s = read('index.html')
    o = s
    slides = [x for x in home.get('slides') or [] if x.get('title') and x.get('image') and x.get('published', True) is not False]
    if slides:
        inner = ''.join(slide_html(x) for x in slides)
        pat = re.compile(r'<!--cms:slides-->.*?<!--/cms:slides-->', re.S)
        if pat.search(s):
            s = pat.sub(lambda _: f'<!--cms:slides-->{inner}<!--/cms:slides-->', s, count=1)
        else:
            s = SLIDES_RE.sub(lambda m: m.group(1) + f'<!--cms:slides-->{inner}<!--/cms:slides-->' + m.group(3), s, count=1)
    if home.get('advantages'):
        s = wrap_or_replace(s, 'advantages', advantages_html(home), ADV_RE)
    if s != o:
        write('index.html', s)


# ------------------------------------------------------------------ downloads

DL_RE = re.compile(r'(?<=<div class="tm-downloads">)()')


def _size(url):
    p = os.path.join(ROOT, re.sub(r'%20', ' ', (url or '').lstrip('/')))
    if not os.path.isfile(p):
        return ''
    n = os.path.getsize(p)
    ext = os.path.splitext(p)[1].lstrip('.').upper() or 'Файл'
    return f'{ext}, {n / 1048576:.1f} MB' if n >= 1048576 else f'{ext}, {max(1, round(n / 1024))} KB'


def dl_card(d):
    u = link(d.get('file'), '')
    thumb = link(d.get('thumb'), '') or 'favicon/apple-touch-icon.png'
    size = _size(d.get('file'))
    return ('<div class=""><div class="uk-cover-container"><div class="uk-card uk-card-default uk-card-hover uk-grid-collapse uk-margin" data-uk-grid="">'
            f'<div class="uk-card-media-left uk-width-1-4@m uk-flex uk-flex-middle"><img decoding="async" loading="lazy" class="uk-padding-small" alt="" src="{esc(thumb)}"/></div>'
            f'<div class="uk-width-3-4@m"><div class="uk-card-body"><h3 class="uk-h5 uk-text-uppercase uk-text-primary uk-text-break">{esc(d.get("title"))}</h3>'
            + (f'<p class="uk-text-small uk-margin-small-top">{esc(d["description"])}</p>' if d.get('description') else '')
            + f'</div></div></div><a data-uk-cover="" href="{esc(u)}" target="_blank" rel="noopener" aria-label="{esc(d.get("title"))}"></a></div>'
            f'<div class="uk-flex uk-flex-middle"><a class="uk-icon uk-icon-button uk-margin-small-right" data-uk-icon="ref-download" href="{esc(u)}" target="_blank" rel="noopener"></a>'
            f'<span class="uk-text-small">{esc(size)}</span></div></div>')


def build_downloads(items, read, write):
    items = sorted([d for d in items if d.get('file') and d.get('published', True) is not False],
                   key=lambda d: (int(d.get('order') or 100), d.get('title', '')))
    groups = {}
    for d in items:
        groups.setdefault(d.get('section') or 'Нові документи', []).append(d)
    inner = ''.join(
        f'<div class="uk-margin-xlarge"><h2 class="uk-h5">{esc(name)}</h2><div class="uk-grid uk-grid-match uk-child-width-1-2@s" data-uk-grid="" '
        f'data-uk-height-match="target: &gt; div .uk-card-body">{"".join(dl_card(d) for d in ds)}</div></div>'
        for name, ds in groups.items())
    s = read('downloads.html')
    s2 = wrap_or_replace(s, 'downloads', inner, DL_RE, 1)
    if s2 != s:
        write('downloads.html', s2)
