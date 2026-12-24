#!/usr/bin/env python3
"""Watches the live site: is it up, is the server copy fresh, did the due tips come out.

    python3 tools/qa/monitor.py            # exit code 1 and a list of problems when something is wrong

Runs every 30 minutes in GitHub Actions (.github/workflows/monitor.yml). On a problem the workflow
opens an issue "Моніторинг: ..." in the repository (GitHub e-mails the owner) and closes it by
itself when everything works again. Checks:
  1. Key pages answer 200 and contain their own text.
  2. Freshness: files on the server equal the files in main (when the last commit is older than
     GRACE_MIN minutes). Catches a stopped auto-update on the VPS (cron refco-update).
  3. Tips: every tip whose date and 15:00 Kyiv time have passed has its page in main.
     Catches a skipped GitHub Actions schedule (workflow "CMS build").
"""
import datetime
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'cms'))
BASE = json.load(open(os.path.join(ROOT, 'tools', 'seo', 'config.json'), encoding='utf-8'))['base_url'].rstrip('/') + '/'
UA = 'refco-monitor/1.0 (+github-actions)'
GRACE_MIN = 25       # VPS cron pulls every 5 minutes
TIP_GRACE_MIN = 120  # GitHub schedules start late, sometimes by an hour

PAGES = [  # (path, text that must be on the page)
    ('', 'REFCO'),
    ('products/index.html', 'Каталог'),
    ('porady.html', 'Поради майстру'),
    ('kontakty.html', 'Контакти'),
    ('partnery.html', 'партнери'),
]
SENTINELS = ['sitemap.xml', 'robots.txt', 'llms.txt', 'build/js/ua-search-index.json']


def fetch(path, bust=False):
    url = BASE + path + (f'?m={int(time.time())}' if bust else '')
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Cache-Control': 'no-cache'})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            last = (e.code, b'')
        except Exception as e:  # DNS, TLS, timeout
            last = (0, str(e).encode())
        time.sleep(5 * (attempt + 1))
    return last


def head_age_min():
    out = subprocess.run(['git', 'log', '-1', '--format=%ct'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    return (time.time() - int(out)) / 60 if out else 1e9


def main():
    problems = []
    for path, needle in PAGES:
        status, body = fetch(path)
        if status != 200:
            problems.append(f'{BASE}{path} відповідає {status or "помилкою з’єднання"} замість 200')
        elif needle.encode('utf-8') not in body:
            problems.append(f'{BASE}{path} відкривається, але без очікуваного тексту «{needle}»')

    if not problems and head_age_min() > GRACE_MIN:
        stale = []
        for rel in SENTINELS:
            local = open(os.path.join(ROOT, rel), 'rb').read()
            status, body = fetch(rel, bust=True)
            if status != 200 or body.strip() != local.strip():
                stale.append(rel)
        if stale:
            problems.append('Сервер віддає стару версію сайту (автооновлення зупинилось?): відрізняються '
                            + ', '.join(stale) + '. На сервері: sudo refco-update, журнал /var/log/refco-update.log')

    try:
        import build  # tools/cms/build.py: the same rules that publish tips
        now = build.kyiv_now()
        pdir = os.path.join(ROOT, 'content', 'porady')
        for f in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else []:
            if not f.endswith('.json'):
                continue
            d = json.load(open(os.path.join(pdir, f), encoding='utf-8'))
            due = build.tip_due(d)
            if build.published(d) and due and now - due > datetime.timedelta(minutes=TIP_GRACE_MIN) \
                    and not os.path.exists(os.path.join(ROOT, 'porady', f[:-5] + '.html')):
                problems.append(f'Порада «{d.get("title", f)}» з датою {str(d.get("date"))[:10]} не опублікована: '
                                'розклад GitHub Actions «CMS build» не спрацював. Запустіть його вручну (Run workflow)')
    except Exception as e:
        problems.append(f'Не вдалося перевірити чергу порад: {e}')

    if problems:
        print('\n'.join('- ' + p for p in problems))
        return 1
    print(f'OK: {len(PAGES)} сторінок, свіжість і черга порад у нормі')
    return 0


if __name__ == '__main__':
    sys.exit(main())
