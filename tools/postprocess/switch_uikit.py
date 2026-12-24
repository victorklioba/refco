#!/usr/bin/env python3
"""Замінює на всіх сторінках старий бандл refco.ch (runtime + 930 + app: Vue 2, Algolia, Uppy, UIkit 3.15)
на UIkit з build/vendor/uikit і build/js/ua-app.js. Ідемпотентний: повторний запуск нічого не змінює.
Запуск з кореня репозиторію: python3 tools/postprocess/switch_uikit.py"""
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CSS = 'build/js/ua-app.css'
NEW = ['build/vendor/uikit/uikit.min.js', 'build/vendor/uikit/uikit-icons.min.js', 'build/js/ua-app.js']
OLD = re.compile(
    r'<script\b[^>]*\bsrc="((?:\.\./)*)build/(?:runtime\.[0-9a-f]+\.js|\d+\.[0-9a-f]+\.js|js/app\.[0-9a-f]+\.js)"[^>]*>\s*</script>\s*')
CUR = re.compile(
    r'<link rel="stylesheet" href="((?:\.\./)*)build/js/ua-app\.css\?v=[0-9a-f]+"/>'
    r'|<script defer="" src="((?:\.\./)*)(?:build/vendor/uikit/uikit(?:-icons)?\.min\.js|build/js/ua-app\.js)\?v=[0-9a-f]+"></script>')
SKIP = {'.git', 'admin', 'tools', 'deploy', 'docs', 'node_modules'}


def version(rel):
    with open(os.path.join(ROOT, rel), 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()[:8]


def tags(prefix, vers):
    css = '<link rel="stylesheet" href="%s%s?v=%s"/>' % (prefix, CSS, vers[CSS])
    return css + ''.join('<script defer="" src="%s%s?v=%s"></script>' % (prefix, rel, vers[rel]) for rel in NEW)


def main():
    vers = {rel: version(rel) for rel in NEW + [CSS]}
    changed = 0
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in files:
            if not name.endswith('.html'):
                continue
            path = os.path.join(base, name)
            with open(path, encoding='utf-8') as f:
                src = f.read()
            out = src
            m = OLD.search(out)
            if m:
                prefix = m.group(1)
                out = OLD.sub('', out[:m.start()]) + tags(prefix, vers) + OLD.sub('', out[m.start():])
            else:
                first = CUR.search(out)
                if first:
                    # оновити ?v= після зміни файлів
                    prefix = first.group(1) if first.group(1) is not None else first.group(2)
                    rest = CUR.sub('', out[first.start():])
                    out = out[:first.start()] + tags(prefix, vers) + rest
            if out != src:
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(out)
                changed += 1
    print('switch_uikit: оновлено сторінок: %d' % changed)
    return 0


if __name__ == '__main__':
    sys.exit(main())
