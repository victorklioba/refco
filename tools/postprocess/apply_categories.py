"""Buyer guides on the category pages (SEO, 2026-12-29).

Called from apply_fixes.py, idempotent: the block sits between <!--shop:guide--> markers, before the news.
Texts: tools/seo/category_texts.json, keyed by category id ("c3625"). Fields: title (page <title>, used by
apply_seo.py), h2, p (paragraphs), li (list), faq ([question, answer]).
Links: [text](c3625) goes to that category, [text](../path.html) is used as is.
"""
import json
import os
import re

from apply_shop import ROOT, block, esc, strip_block

TEXTS = os.path.join(ROOT, 'tools', 'seo', 'category_texts.json')
NEWS = '<div class="uk-section uk-section-muted"><div class="uk-container"><h2>Новини</h2>'


def apply(rels):
    texts = json.load(open(TEXTS, encoding='utf-8'))
    cats = {}
    for r in rels:
        m = re.search(r'^products/(.+~(c\d+)\.html)$', r)
        if m:
            cats[m.group(2)] = m.group(1)

    def rich(t):
        def link(m):
            href = m.group(2)
            if re.fullmatch(r'c\d+', href):
                href = cats[href]  # KeyError here = wrong id in category_texts.json
            return f'<a href="{href}">{m.group(1)}</a>'
        return re.sub(r'\[([^\]]+)\]\(([^)]+)\)', link, esc(t))

    changed = 0
    for cid in texts:
        if cid not in cats:
            raise SystemExit(f'category_texts.json: no category {cid}')
    for cid, name in cats.items():
        path = os.path.join(ROOT, 'products', name)
        with open(path, encoding='utf-8') as f:
            orig = f.read()
        s = strip_block(orig, 'guide')
        t = texts.get(cid)
        if t:
            out = f'<h2>{esc(t["h2"])}</h2>' + ''.join(f'<p>{rich(p)}</p>' for p in t.get('p', []))
            if t.get('li'):
                out += '<ul class="uk-list uk-list-disc">' + ''.join(f'<li>{rich(x)}</li>' for x in t['li']) + '</ul>'
            for q, a in t.get('faq', []):
                out += f'<h3 class="uk-h4">{esc(q)}</h3><p>{rich(a)}</p>'
            out += ('<p>Потрібна допомога з вибором, ціна чи наявність? Ми офіційний дистриб\'ютор REFCO в Україні: '
                    '<a href="../kontakty.html">зв\'яжіться з нами</a>.</p>')
            html = f'<div class="uk-section ua-guide"><div class="uk-container uk-container-small">{out}</div></div>'
            at = s.rfind(NEWS)
            if at < 0:
                at = s.index('</main>')
            s = s[:at] + block('guide', html) + s[at:]
        if s != orig:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(s)
            changed += 1
    print(f'categories: guides {len(texts)}, changed: {changed}')
