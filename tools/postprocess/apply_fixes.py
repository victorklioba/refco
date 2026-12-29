#!/usr/bin/env python3
"""Post-processing fixes from the code/security review (2026-12-16).

Idempotent: safe to run again after any rebuild of the pages, BEFORE tools/seo/apply_seo.py.

    python3 tools/postprocess/apply_fixes.py

What it does for every *.html page:
  1. Removes Pimcore targeting (bundles/pimcorecore/js/targeting.js + inline _ptg config):
     it set 365-day visitor-ID cookies (_pc_vis, _pc_ses) without consent, which contradicts
     the privacy policy, and it has no server to talk to on a static site.
  2. Makes root-absolute data-default-src="/..." relative (broken under /refco/ on GitHub Pages).
  3. Adds rel="noopener noreferrer" to external target="_blank" links.
  4. Drops origin=https://refco.ch from YouTube embed URLs.
  5. Replaces the REFCO Switzerland sales e-mail (safety data sheet requests) with our contacts page.
  6. Product filters on category pages: the checkboxes did form.submit() to a server that does
     not exist on GitHub Pages, so filtering did nothing. Now every checkbox and product card gets
     data-flt keys (from filters.json, built from the original refco.ch filter results) and
     build/js/ua-filters.js filters the cards in the browser. refco.ch's own filter for
     ValveHandleConnector1 returns nothing, so its ids were taken from our product spec tables.
  7. Translates the leftover English spec value "No" (379 pages) to "Ні".
  8. Headings: one visible <h1> on news.html and on the three promo pages (they had none),
     and no empty <h1></h1> on the VAMP page. Looks stay the same (class ua-h1-plain in ua-shop.css).
  9. Runs apply_shop.py: order buttons, search, product descriptions, documents, related products.
 10. Runs apply_categories.py: buyer guides on category pages.
"""
import json
import os
import re
import subprocess

import apply_categories
import apply_shop

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
FILTERS = json.load(open(os.path.join(os.path.dirname(__file__), 'filters.json'), encoding='utf-8'))

PTG_TAG = re.compile(r'<script async="" src="(?:\.\./)*bundles/pimcorecore/js/targeting\.js"></script>\s*')
PTG_INLINE = re.compile(r'<script>\s*var _ptg = _ptg \|\| \{\};\s*_ptg\.options = _ptg\.options \|\| \{\};\s*</script>\s*')
BLANK = re.compile(r'<a\b([^>]*?)\btarget="_blank"([^>]*)>')
SDS_MAIL = re.compile(r'<a href="mailto:sales@refco\.ch[^"]*">sales@refco\.ch</a>')
CARD = re.compile(r'<article\b(?![^>]*data-flt)([^>]*)>(.*?)</article>', re.S)
INPUT = re.compile(r'<input\b[^>]*\bname="([A-Za-z0-9]+)\[\]"[^>]*>')


def depth_prefix(rel):
    return '../' * rel.count('/')


def fix_blank(m):
    tag = m.group(0)
    if 'rel=' in tag or not re.search(r'href="(?:https?:)?//', tag):
        return tag
    return tag[:-1] + ' rel="noopener noreferrer">'


def apply_filters(rel, s):
    keys = FILTERS.get(rel)
    if not keys:
        return s
    pre = depth_prefix(rel)
    # 1) checkboxes: index i in document order == keys[i]
    n = [0]

    def inp(m):
        tag = m.group(0)
        i = n[0]
        n[0] += 1
        assert keys[i]['field'] == m.group(1), (rel, i, m.group(1))
        tag = tag.replace(' onchange="this.form.submit()"', '')
        tag = re.sub(r' data-flt="[^"]*"', '', tag)
        return tag.replace('<input ', f'<input data-flt="{i}" ', 1)
    s = INPUT.sub(inp, s)
    assert n[0] == len(keys), (rel, n[0], len(keys))
    s = s.replace('data-uk-grid="" method="get">', 'data-ua-filter="" data-uk-grid="" method="get">', 1) \
        if 'data-ua-filter' not in s else s
    # 2) product cards inside the #products grid
    by_id = {}
    for i, k in enumerate(keys):
        for pid in k['ids']:
            by_id.setdefault(pid, []).append(str(i))
    start = s.find('id="products"')
    end = s.find('</main>', start)
    if start < 0:
        return s
    seg = s[start:end]
    seg = re.sub(r'(<article\b[^>]*?) data-flt="[^"]*"', r'\1', seg)

    def card(m):
        pid = re.search(r'~p(\d+)\.html', m.group(2))
        flt = ' '.join(by_id.get(pid.group(1), [])) if pid else ''
        return f'<article data-flt="{flt}"{m.group(1)}>{m.group(2)}</article>'
    seg = CARD.sub(card, seg)
    s = s[:start] + seg + s[end:]
    if 'ua-filters.js' not in s:
        s = s.replace('</body>', f'<script defer="" src="{pre}build/js/ua-filters.js"></script></body>', 1)
    return s


PROMO_H1 = {'pages/full-assortment.html', 'pages/maximum-availability.html', 'pages/premium-swiss-quality.html'}
NEWS_SPACER = ('<div class="uk-container uk-container-large uk-margin-xlarge-bottom tm-news"><div></div></div>'
               '<div class="uk-container">')
NEWS_H1 = '<div class="uk-container uk-margin-large-top"><h1 class="uk-margin-medium-bottom">Новини</h1>'


def fix_headings(rel, s):
    if '<h1' in s and '<h1></h1>' not in s:
        return s
    s = s.replace('<h1></h1>', '')
    if rel in PROMO_H1:
        s = re.sub(r'(<main\b[^>]*><div class="uk-section"><div class="uk-container">)<h2>(.*?)</h2>',
                   r'\1<h1 class="ua-h1-plain">\2</h1>', s, count=1, flags=re.S)
    elif rel == 'news.html':
        s = s.replace(NEWS_SPACER, NEWS_H1, 1)
    return s


def process(rel):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding='utf-8').read()
    o = s
    s = PTG_TAG.sub('', s)
    s = PTG_INLINE.sub('', s)
    pre = depth_prefix(rel)
    s = re.sub(r'data-default-src="/(?!/)', f'data-default-src="{pre}', s)
    s = BLANK.sub(fix_blank, s)
    s = re.sub(r'([?&])origin=https%3A%2F%2Frefco\.ch&amp;', r'\1', s)
    s = re.sub(r'&amp;origin=https%3A%2F%2Frefco\.ch', '', s)
    s = SDS_MAIL.sub(f'<a href="{pre}kontakty.html">до нас</a>', s)
    s = re.sub(r'>(\s*)No(\s*)<', r'>\1Ні\2<', s)
    s = apply_filters(rel, s)
    s = fix_headings(rel, s)
    if s != o:
        open(path, 'w', encoding='utf-8').write(s)
        return True
    return False


def main():
    files = subprocess.run(['git', '-c', 'core.quotepath=off', 'ls-files', '*.html'], cwd=ROOT,
                           capture_output=True, text=True).stdout.split('\n')
    files = [f for f in files if f and not f.startswith(('tools/', 'admin/', 'content/'))]
    changed = sum(process(f) for f in files)
    print(f'pages: {len(files)}, changed: {changed}')
    apply_shop.apply(files)
    apply_categories.apply(files)


if __name__ == '__main__':
    main()
