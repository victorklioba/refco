#!/usr/bin/env python3
"""Checks every local link of the static site: pages, images, styles, scripts, documents.

    python3 tools/qa/check_links.py            # exit code 1 when something is broken
    python3 tools/qa/check_links.py --external # also list links to other sites (not fetched)

Looks at href, src, srcset, poster and data-default-src in all published *.html files and
verifies that the target file exists in the repository (case-sensitive, like on the server).
Runs in GitHub Actions (.github/workflows/site-check.yml) on every change of the site.
"""
import os
import re
import sys
from urllib.parse import unquote, urlsplit

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
EXCLUDE_DIRS = {'.git', 'tools', 'node_modules', 'admin', 'content', 'deploy', 'docs', '.github'}
BASE_HOSTS = {'refco.com.ua', 'www.refco.com.ua'}
ATTR = re.compile(r'\b(href|src|poster|data-default-src|data-src)="([^"]*)"')
SRCSET = re.compile(r'\b(?:srcset|data-srcset)="([^"]*)"')
BASE_TAG = re.compile(r'<base\b[^>]*\bhref="([^"]*)"')
SKIP = ('#', 'mailto:', 'tel:', 'javascript:', 'data:', 'viber:', 'tg:', 'sms:', 'blob:')


def html_unescape(s):
    return (s.replace('&amp;', '&').replace('&#x27;', "'").replace('&#39;', "'")
            .replace('&quot;', '"').replace('&lt;', '<').replace('&gt;', '>'))


def pages():
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(x for x in dirs if x not in EXCLUDE_DIRS)
        for f in sorted(files):
            if f.endswith('.html'):
                yield os.path.relpath(os.path.join(d, f), ROOT).replace(os.sep, '/')


def exists(path, cache={}):
    """Case-sensitive existence check (the VPS file system is case-sensitive)."""
    if path not in cache:
        cache[path] = os.path.exists(os.path.join(ROOT, path))
    return cache[path]


def targets(page, s):
    for _, v in ATTR.findall(s):
        yield v
    for v in SRCSET.findall(s):
        for part in v.split(', '):
            part = part.strip()
            if part:
                yield re.sub(r'\s+\d+(\.\d+)?[xw]$', '', part)


def main():
    show_ext = '--external' in sys.argv
    broken, external, checked = {}, {}, 0
    for page in pages():
        s = open(os.path.join(ROOT, page), encoding='utf-8').read()
        s = re.sub(r'<script\b[^>]*>.*?</script>', lambda m: m.group(0).split('>', 1)[0] + '></script>', s, flags=re.S)
        bm = BASE_TAG.search(s)
        base_dir = os.path.dirname(page)
        if bm:  # 404.html uses <base href="https://refco.com.ua/">
            bu = urlsplit(html_unescape(bm.group(1)))
            if bu.netloc in BASE_HOSTS or not bu.netloc:
                base_dir = unquote(bu.path).strip('/')
        for raw in set(targets(page, s)):
            v = html_unescape(raw).strip()
            if not v or v.startswith(SKIP):
                continue
            u = urlsplit(v)
            if u.scheme in ('http', 'https') or v.startswith('//'):
                if u.netloc not in BASE_HOSTS:
                    external.setdefault(u.netloc, set()).add(page)
                    continue
                path = unquote(u.path).lstrip('/')
            elif u.scheme:
                continue
            elif v.startswith('/'):
                path = unquote(u.path).lstrip('/')
            else:
                path = os.path.normpath(os.path.join(base_dir, unquote(u.path))).replace(os.sep, '/')
                if not u.path:
                    continue
            if path in ('', '.'):
                path = 'index.html'
            if path.startswith('..'):
                broken.setdefault(raw, set()).add(page)
                continue
            if path.startswith(('admin', 'admin-auth')):
                continue
            checked += 1
            full = path
            if os.path.isdir(os.path.join(ROOT, path)):
                full = path.rstrip('/') + '/index.html'
            if not exists(full):
                broken.setdefault(raw, set()).add(page)
    if show_ext:
        for host, pg in sorted(external.items(), key=lambda x: -len(x[1])):
            print(f'external {host}: {len(pg)} pages')
    for raw, pg in sorted(broken.items(), key=lambda x: (-len(x[1]), x[0])):
        ex = sorted(pg)
        print(f'BROKEN {raw}\n   on {len(ex)} page(s), e.g. {ex[0]}')
    print(f'links checked: {checked}, broken targets: {len(broken)}')
    return 1 if broken else 0


if __name__ == '__main__':
    sys.exit(main())
