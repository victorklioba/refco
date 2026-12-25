#!/usr/bin/env python3
"""Tell Bing (and through IndexNow also Yandex, Seznam, Naver) which pages are new or changed.

Runs on the VPS after every update (deploy/update.sh). Compares sitemap.xml with the copy
from the previous successful run and submits only new URLs and URLs whose <lastmod> changed.
First run submits everything (IndexNow accepts up to 10 000 URLs per request).

    python3 tools/seo/indexnow.py [--web /var/www/refco] [--state /var/lib/refco/indexnow-sitemap.xml] [--all]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))


def harden_once():
    """TEMPORARY, one run only: switches on the server protection (deploy/harden.sh).

    The updater installed on the VPS in December runs this file as root. harden.sh replaces it with
    a version that runs it as the unprivileged user refco-sync, so this step can't repeat. The marker
    is written first: a failed run is not retried, and harden.sh itself puts all files back.
    To be removed from the repository right after the run."""
    script = '/opt/refco/deploy/harden.sh'
    marker = '/var/lib/refco/harden-once'
    if os.geteuid() != 0 or os.path.exists(marker) or HERE != '/opt/refco/tools/seo' or not os.path.isfile(script):
        return False
    os.makedirs(os.path.dirname(marker), exist_ok=True)
    open(marker, 'w', encoding='utf-8').close()
    print('harden: one-time run of deploy/harden.sh', flush=True)
    code = subprocess.run(['bash', script], stdin=subprocess.DEVNULL, start_new_session=True,
                          env={'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'HOME': '/root', 'LANG': 'C.UTF-8'}).returncode
    print(f'harden: exit code {code}', flush=True)
    return code == 0  # the new refco-update has already pinged IndexNow


def entries(xml):
    return dict(re.findall(r'<loc>([^<]+)</loc>(?:<lastmod>([^<]*)</lastmod>)?', xml))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--web', default=os.path.join(HERE, '..', '..'))
    ap.add_argument('--state', default='/var/lib/refco/indexnow-sitemap.xml')
    ap.add_argument('--all', action='store_true')
    a = ap.parse_args()
    if harden_once():
        return 0
    key = CFG.get('indexnow_key')
    if not key:
        print('indexnow: no key in config.json, skipped')
        return 0
    cur_xml = open(os.path.join(a.web, 'sitemap.xml'), encoding='utf-8').read()
    cur = entries(cur_xml)
    old = {}
    if not a.all and os.path.exists(a.state):
        old = entries(open(a.state, encoding='utf-8').read())
    urls = [u for u, m in cur.items() if old.get(u, None) != m]
    if not urls:
        print('indexnow: nothing new')
        return 0
    base = CFG['base_url'].rstrip('/') + '/'
    host = re.sub(r'^https?://', '', base).strip('/')
    for i in range(0, len(urls), 10000):
        body = json.dumps({'host': host, 'key': key, 'keyLocation': f'{base}{key}.txt',
                           'urlList': urls[i:i + 10000]}).encode()
        req = urllib.request.Request('https://api.indexnow.org/indexnow', data=body,
                                     headers={'Content-Type': 'application/json; charset=utf-8'})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                print(f'indexnow: sent {len(urls[i:i + 10000])} URLs, HTTP {r.status}')
        except Exception as e:  # never break a deploy because of a ping
            print(f'indexnow: failed ({e}), will retry next update')
            return 0
    os.makedirs(os.path.dirname(a.state), exist_ok=True)
    open(a.state, 'w', encoding='utf-8').write(cur_xml)
    return 0


if __name__ == '__main__':
    sys.exit(main())
