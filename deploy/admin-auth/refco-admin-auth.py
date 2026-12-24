#!/usr/bin/env python3
"""Вхід в адмінку REFCO Україна за логіном і паролем (Python 3.8+, без сторонніх бібліотек).

Сервіс слухає 127.0.0.1:4181, Nginx перевіряє кожен запит до /admin/ і /admin-api/ через
auth_request на /admin-auth/check (deploy/admin-auth/nginx-admin.conf).

    /admin-auth/login    форма входу (GET), перевірка пароля (POST)
    /admin-auth/logout   вихід
    /admin-auth/check    202 + X-Auth-User, якщо сесія дійсна, інакше 401
    /admin-auth/gql      перевірка запиту адмінки до GraphQL API GitHub (лише через Nginx):
                         читати можна все, а змінювати лише файли контенту й завантаження
                         в гілці main; дозволений запит Nginx сам передає на GitHub

Користувачі: /etc/refco/admin-users.json, паролі як scrypt-хеші. Керування:
    sudo refco-admin-passwd add <логін>     додати або змінити пароль
    sudo refco-admin-passwd del <логін>     прибрати
    sudo refco-admin-passwd list
Сесія: підписаний HMAC-SHA256 cookie на 7 днів; зміна пароля чи видалення користувача
одразу завершує його сесії. Після 5 невдалих спроб з однієї IP-адреси або 30 для одного
логіна вхід блокується на 15 хвилин.
"""
import base64
import getpass
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

ETC = os.environ.get('REFCO_ADMIN_ETC', '/etc/refco')
USERS = os.path.join(ETC, 'admin-users.json')
SECRET = os.path.join(ETC, 'admin-auth.secret')
ADDR = os.environ.get('REFCO_ADMIN_ADDR', '127.0.0.1')
PORT = int(os.environ.get('REFCO_ADMIN_PORT', '4181'))
COOKIE = '__Host-refco_admin'  # браузер приймає лише Secure, Path=/ і без Domain
TTL = 7 * 24 * 3600
MAX_FAILS, LOCK = 5, 15 * 60  # з однієї IP-адреси
MAX_USER_FAILS = 30  # на один логін з усіх адрес: більше, щоб чужі спроби не блокували адміна
SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)

LOGIN_RE = re.compile(r'[a-z0-9._@-]{1,64}')

# Що адмінка може змінювати в репозиторії. Усе інше (скрипти, готові сторінки, налаштування
# сервера) змінюється лише через git, тож викрадений пароль адміна не дає доступу до сервера.
REPO = os.environ.get('REFCO_ADMIN_REPO', 'victorklioba/refco').lower()
BRANCH = os.environ.get('REFCO_ADMIN_BRANCH', 'main')
MAX_BODY = 45 * 1024 * 1024  # Nginx приймає до 40 МБ
MAX_JSON = 1024 * 1024       # один файл контенту
# завантаження: фото, відео, документи, архіви. Без html/js; SVG віддається з забороною скриптів
# (deploy/nginx/refco-uploads.inc)
UPLOAD_EXT = {'jpg', 'jpeg', 'png', 'webp', 'gif', 'avif', 'svg', 'ico', 'pdf', 'mp4', 'webm', 'mp3',
              'zip', '7z', 'rar', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'odt', 'ods', 'odp', 'rtf', 'txt', 'csv'}
UPLOAD_DIRS = ('build/uploads/', 'downloads/files/')
CONTENT_RE = re.compile(r'content/[a-z0-9][a-z0-9_-]*/[^\W_][\w.-]*\.json')
SEGMENT_BAD = re.compile(r'[\x00-\x1f\x7f\\<>:"|?*]')
PROTECTED_DIRS = ('content/settings/', 'content/pages/')  # файли з фіксованими іменами не видаляються

_fails = {}
_lock = threading.Lock()
_big = threading.Lock()  # великі завантаження перевіряються по одному, щоб не вичерпати пам'ять


# ------------------------------------------------------------------ storage

def load_users():
    try:
        with open(USERS, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_users(users):
    os.makedirs(ETC, exist_ok=True)
    tmp = USERS + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(users, f, ensure_ascii=False, indent=2)
    try:  # the service runs as group refco-admin and must be able to read the file
        import grp
        os.chown(tmp, -1, grp.getgrnam('refco-admin').gr_gid)
    except (KeyError, PermissionError, ImportError):
        pass
    os.replace(tmp, USERS)


def secret():
    if not os.path.exists(SECRET):
        os.makedirs(ETC, exist_ok=True)
        fd = os.open(SECRET, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
        with os.fdopen(fd, 'w') as f:
            f.write(secrets.token_hex(32))
    with open(SECRET) as f:
        return f.read().strip().encode()


def hash_password(pw):
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, **SCRYPT)
    return 'scrypt$%s$%s' % (base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def check_password(pw, stored):
    try:
        kind, salt, dk = stored.split('$')
        if kind != 'scrypt':
            return False
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), **SCRYPT)
        return hmac.compare_digest(got, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


_DUMMY = hash_password(secrets.token_hex(8))  # equal timing for unknown logins


# ------------------------------------------------------------------ sessions

def _sig(key, login, exp, pwhash):
    msg = f'{login}|{exp}|{hashlib.sha256(pwhash.encode()).hexdigest()[:16]}'.encode()
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def make_session(login, pwhash):
    exp = int(time.time()) + TTL
    raw = f'{login}|{exp}|{_sig(secret(), login, exp, pwhash)}'
    return base64.urlsafe_b64encode(raw.encode()).decode()


def read_session(value):
    try:
        login, exp, sig = base64.urlsafe_b64decode(value.encode()).decode().rsplit('|', 2)
        if int(exp) < time.time():
            return None
        pwhash = load_users().get(login)
        if pwhash and hmac.compare_digest(sig, _sig(secret(), login, int(exp), pwhash)):
            return login
    except (ValueError, TypeError, UnicodeDecodeError):
        pass
    return None


def blocked(*keys):
    now = time.time()
    with _lock:
        for k in keys:
            n, until = _fails.get(k, (0, 0))
            if until > now:
                return True
    return False


def note_fail(*keys):
    """Counts an attempt. Called before the password check, so parallel guesses cannot slip past."""
    now = time.time()
    with _lock:
        if len(_fails) > 10000:  # forget stale entries
            for k in [k for k, (n, u) in _fails.items() if u and u < now or not u and n < 3]:
                del _fails[k]
        for k in keys:
            n, until = _fails.get(k, (0, 0))
            n = 1 if until and until < now else n + 1
            limit = MAX_USER_FAILS if k.startswith('user:') else MAX_FAILS
            _fails[k] = (0, now + LOCK) if n >= limit else (n, 0)


def clear_fails(*keys):
    with _lock:
        for k in keys:
            _fails.pop(k, None)


# ------------------------------------------------------------------ GitHub GraphQL filter

class Denied(Exception):
    """The request must not reach GitHub; the text is shown to the editor."""


def check_path(path, deleting=False):
    """A repository path the admin may write: content JSON, uploaded media, own download files."""
    if not isinstance(path, str) or not 0 < len(path) <= 300:
        raise Denied('некоректний шлях до файлу')
    parts = path.split('/')
    if any(not p or p.startswith('.') or p.endswith(('.', ' ')) or SEGMENT_BAD.search(p) for p in parts):
        raise Denied(f'недопустимий шлях «{path}»')
    if CONTENT_RE.fullmatch(path):
        if deleting and path.startswith(PROTECTED_DIRS):
            raise Denied(f'файл «{path}» не можна видаляти')
        return 'content'
    if path.startswith(UPLOAD_DIRS):
        ext = parts[-1].rsplit('.', 1)[-1].lower() if '.' in parts[-1] else ''
        if ext not in UPLOAD_EXT:
            raise Denied(f'файли типу «.{ext}» завантажувати не можна')
        return 'upload'
    raise Denied(f'адмінка не може змінювати «{path}»')


def _keys(obj, name, required, optional=()):
    if not isinstance(obj, dict):
        raise Denied(f'некоректне поле {name}')
    extra = set(obj) - set(required) - set(optional)
    missing = set(required) - set(obj)
    if extra or missing:
        raise Denied(f'некоректне поле {name}')
    return obj


def check_commit(inp):
    """Validates CreateCommitOnBranchInput; returns (added paths, deleted paths)."""
    _keys(inp, 'input', ('branch', 'fileChanges', 'message', 'expectedHeadOid'), ('clientMutationId',))
    branch = _keys(inp['branch'], 'branch', ('repositoryNameWithOwner', 'branchName'))
    if not all(isinstance(v, str) for v in branch.values()):
        raise Denied('некоректне поле branch')
    if branch['repositoryNameWithOwner'].lower() != REPO:
        raise Denied('інший репозиторій')
    if branch['branchName'] not in (BRANCH, 'refs/heads/' + BRANCH):
        raise Denied('інша гілка')
    if not isinstance(inp['expectedHeadOid'], str) or not re.fullmatch(r'[0-9a-f]{40}', inp['expectedHeadOid']):
        raise Denied('некоректне поле expectedHeadOid')
    msg = _keys(inp['message'], 'message', ('headline',), ('body',))
    if not all(isinstance(v, str) and len(v) <= 5000 for v in msg.values()):
        raise Denied('некоректне поле message')
    changes = _keys(inp['fileChanges'], 'fileChanges', (), ('additions', 'deletions'))
    # GraphQL turns a single object into a list of one, so anything but a list or null is refused
    additions, deletions = ([] if changes.get(k) is None else changes[k] for k in ('additions', 'deletions'))
    if not isinstance(additions, list) or not isinstance(deletions, list):
        raise Denied('некоректне поле fileChanges')
    added, deleted = [], []
    for item in additions:
        _keys(item, 'additions', ('path', 'contents'))
        if not isinstance(item['contents'], str):
            raise Denied('некоректне поле contents')
        if check_path(item['path']) == 'content':
            try:
                if len(item['contents']) > MAX_JSON * 4 // 3 + 4:
                    raise ValueError
                data = json.loads(base64.b64decode(item['contents'], validate=True).decode('utf-8'))
                if not isinstance(data, dict):
                    raise ValueError
            except (ValueError, RecursionError):
                raise Denied(f'«{item["path"]}» має бути файлом JSON до 1 МБ') from None
        added.append(item['path'])
    for item in deletions:
        _keys(item, 'deletions', ('path',))
        check_path(item['path'], deleting=True)
        deleted.append(item['path'])
    if not added and not deleted:
        raise Denied('порожня зміна')
    return added, deleted


_GQL_TOKEN = re.compile(r'''
    (?P<skip>[\ufeff\t\n\r\x20,]+|\#[^\n\r]*)
  | (?P<name>[_A-Za-z][_0-9A-Za-z]*)
  | (?P<bstr>"""(?:\\"""|\\(?!""")|[^"\\]|"(?!""))*""")
  | (?P<str>"(?:[^"\\\n\r]|\\[^\n\r])*")
  | (?P<num>-?[0-9][0-9A-Za-z.+-]*)
  | (?P<punct>\.\.\.|[!$&()\[\]{}:=@|])
''', re.X)


def gql_tokens(query):
    out, pos = [], 0
    while pos < len(query):
        m = _GQL_TOKEN.match(query, pos)
        if not m:
            raise Denied('некоректний запит GraphQL')
        if m.lastgroup != 'skip':
            out.append((m.lastgroup, m.group()))
        pos = m.end()
    return out


def _block_end(toks, i):
    """toks[i] is '{'; returns the index just after the matching '}'."""
    depth = 0
    for j in range(i, len(toks)):
        if toks[j] == ('punct', '{'):
            depth += 1
        elif toks[j] == ('punct', '}'):
            depth -= 1
            if depth == 0:
                return j + 1
    raise Denied('некоректний запит GraphQL')


def check_graphql(query, variables):
    """Read-only queries pass. The only mutation allowed is createCommitOnBranch whose whole input
    comes from one variable, so the paths it touches can be checked. Returns None for a query,
    (added, deleted) for a commit."""
    if not isinstance(query, str) or len(query) > 1024 * 1024:
        raise Denied('некоректний запит GraphQL')
    toks = gql_tokens(query)
    ops, fragments, i = [], 0, 0
    while i < len(toks):
        kind, text = toks[i]
        if (kind, text) == ('punct', '{'):
            op, j = 'query', i
        elif kind == 'name' and text in ('query', 'mutation', 'subscription', 'fragment'):
            op, j, depth = text, i + 1, 0
            while j < len(toks) and not (depth == 0 and toks[j] == ('punct', '{')):
                depth += {'(': 1, ')': -1}.get(toks[j][1], 0) if toks[j][0] == 'punct' else 0
                j += 1
            if j >= len(toks):
                raise Denied('некоректний запит GraphQL')
        else:
            raise Denied('некоректний запит GraphQL')
        end = _block_end(toks, j)
        if op == 'fragment':
            fragments += 1
        else:
            ops.append((op, i, j, end))
        i = end
    if len(ops) != 1:
        raise Denied('у запиті має бути одна операція')
    op, i, j, end = ops[0]
    if op == 'query':
        return None
    if op != 'mutation' or fragments:
        raise Denied('ця дія в адмінці не дозволена')
    head = toks[i + 1:j]
    if head and head[0][0] == 'name':  # operation name
        head = head[1:]
    if (len(head) != 7 or head[2][0] != 'name' or [t for _, t in head[:2] + head[3:]] !=
            ['(', '$', ':', 'CreateCommitOnBranchInput', '!', ')']):
        raise Denied('ця дія в адмінці не дозволена')
    var = head[2][1]
    k = j + 1
    if toks[k][0] == 'name' and toks[k + 1] == ('punct', ':'):  # alias
        k += 2
    want = [('name', 'createCommitOnBranch'), ('punct', '('), ('name', 'input'), ('punct', ':'),
            ('punct', '$'), ('name', var), ('punct', ')'), ('punct', '{')]
    if toks[k:k + 8] != want or _block_end(toks, k + 7) != end - 1:
        raise Denied('ця дія в адмінці не дозволена')
    if not isinstance(variables, dict) or set(variables) != {var}:
        raise Denied('некоректні змінні запиту')
    return check_commit(variables[var])


def _no_dups(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError('duplicate key')
        out[k] = v
    return out


def _no_const(name):
    raise ValueError(name)


def check_request(text):
    """text: the JSON body of a GraphQL request, exactly as Nginx will send it on to GitHub.
    Parsed strictly (no duplicate keys, no unknown top-level keys), so that GitHub cannot
    read the same bytes differently from this check."""
    try:
        doc = json.loads(text, object_pairs_hook=_no_dups, parse_constant=_no_const)
    except (ValueError, RecursionError):
        raise Denied('некоректний JSON') from None
    _keys(doc, 'запиту', ('query',), ('variables',))
    return check_graphql(doc['query'], doc.get('variables'))


# ------------------------------------------------------------------ page

PAGE = '''<!doctype html><html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>Вхід в адмінку REFCO Україна</title><link rel="icon" href="/favicon/favicon-32x32.png">
<style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#f2f4f3;font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;color:#222}
form{background:#fff;width:100%;max-width:380px;margin:16px;padding:36px 32px;border-radius:8px;box-shadow:0 10px 30px rgba(0,0,0,.08)}
img{display:block;height:56px;margin:0 auto 18px}h1{font-size:20px;text-align:center;margin:0 0 24px;color:#357067}
label{display:block;font-size:14px;margin:14px 0 6px;color:#555}input{width:100%;padding:11px 12px;border:1px solid #cfd6d4;border-radius:6px;font-size:16px}
input:focus{outline:2px solid #357067;border-color:#357067}button{width:100%;margin-top:24px;padding:12px;border:0;border-radius:6px;background:#357067;color:#fff;font-size:16px;cursor:pointer}
button:hover{background:#2a5a52}.err{background:#fdecea;color:#9b1c1c;border-radius:6px;padding:10px 12px;font-size:14px;margin-bottom:8px}.ok{background:#e8f3f1;color:#245047;border-radius:6px;padding:10px 12px;font-size:14px;margin-bottom:8px}
</style></head><body><form method="post" action="/admin-auth/login" autocomplete="on">
<img src="/build/images/logo.798d0593.svg" alt="REFCO"><h1>Адмінка сайту</h1>{{msg}}
<input type="hidden" name="rd" value="{{rd}}">
<label for="u">Логін</label><input id="u" name="login" autocomplete="username" required autofocus value="{{login}}">
<label for="p">Пароль</label><input id="p" name="password" type="password" autocomplete="current-password" required>
<button type="submit">Увійти</button></form></body></html>'''


def safe_rd(rd):
    rd = rd or '/admin/'
    if not re.fullmatch(r'[\x21-\x7e]+', rd):  # CR/LF у Location дали б чужі заголовки
        return '/admin/'
    parts = urlsplit(rd)
    if parts.scheme or parts.netloc or not rd.startswith('/admin/') or '\\' in rd:
        return '/admin/'
    return rd


class Handler(BaseHTTPRequestHandler):
    server_version = 'refco-admin-auth'
    sys_version = ''
    timeout = 15  # повільні з'єднання не займають потоки

    def log_message(self, fmt, *args):
        sys.stderr.write('%s %s\n' % (self.client_ip(), fmt % args))

    def client_ip(self):
        return self.headers.get('X-Real-IP') or self.client_address[0]

    def session(self):
        c = SimpleCookie(self.headers.get('Cookie') or '')
        return read_session(c[COOKIE].value) if COOKIE in c else None

    def send(self, code, body=b'', headers=()):
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'strict-origin-when-cross-origin')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def page(self, code=200, msg='', rd='/admin/', login=''):
        body = (PAGE.replace('{{msg}}', msg).replace('{{rd}}', html.escape(rd))
                .replace('{{login}}', html.escape(login)))
        self.send(code, body.encode(), [('Content-Type', 'text/html; charset=utf-8'),
                                        ('X-Frame-Options', 'DENY'),
                                        ('Content-Security-Policy', "default-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")])

    def do_GET(self):
        url = urlsplit(self.path)
        q = parse_qs(url.query)
        if url.path == '/admin-auth/check':
            user = self.session()
            return self.send(202, headers=[('X-Auth-User', user)]) if user else self.send(401)
        if url.path == '/admin-auth/login':
            rd = safe_rd((q.get('rd') or [''])[0])
            if self.session():
                return self.send(302, headers=[('Location', rd)])
            msg = '<div class="ok">Ви вийшли з адмінки.</div>' if 'out' in q else ''
            return self.page(msg=msg, rd=rd)
        if url.path == '/admin-auth/logout':
            return self.send(302, headers=[('Location', '/admin-auth/login?out=1'),
                                           ('Set-Cookie', f'{COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax')])
        self.send(404)

    do_HEAD = do_GET

    def json(self, code, message):
        body = json.dumps({'message': message}, ensure_ascii=False).encode()
        self.send(code, body, [('Content-Type', 'application/json; charset=utf-8')])

    def gql(self):
        """Nginx sends every GraphQL request of the admin here first. If it is allowed, the answer
        is an internal redirect and Nginx forwards the very same body to GitHub with the bot token."""
        user = self.session()
        if not user:
            return self.json(401, 'Сеанс завершився: оновіть сторінку адмінки й увійдіть знову')
        if (self.headers.get('Content-Type') or '').split(';')[0].strip().lower() != 'application/json':
            return self.json(415, 'Очікується JSON')
        try:
            n = int(self.headers.get('Content-Length') or '')
        except ValueError:
            return self.json(411, 'Потрібен заголовок Content-Length')
        if not 0 < n <= MAX_BODY:
            return self.json(413, 'Завеликий запит: файл має бути до 25 МБ')
        try:
            with _big if n > MAX_JSON else threading.Lock():
                body = self.rfile.read(n)
                if len(body) != n:
                    return self.json(400, 'Неповний запит')
                text = body.decode('utf-8')
                del body
                commit = check_request(text)
                del text
        except UnicodeDecodeError:
            return self.json(400, 'Некоректне кодування запиту')
        except Denied as e:
            self.log_message('denied for %r: %s', user, e)
            return self.json(403, f'Адмінка може змінювати лише контент сайту: {e}.')
        if commit:
            self.log_message('commit by %r: changed %r, deleted %r', user, commit[0], commit[1])
        self.send_response(200)
        self.send_header('X-Accel-Redirect', '@refco_gh_graphql')
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == '/admin-auth/gql':
            return self.gql()
        if path != '/admin-auth/login':
            return self.send(404)
        origin = self.headers.get('Origin')  # форма з чужого сайту
        if origin and urlsplit(origin).netloc != self.headers.get('Host'):
            return self.send(403)
        try:
            n = max(0, min(int(self.headers.get('Content-Length') or 0), 4096))
        except ValueError:
            return self.send(400)
        form = parse_qs(self.rfile.read(n).decode('utf-8', 'replace'))
        login = (form.get('login') or [''])[0].strip().lower()
        pw = (form.get('password') or [''])[0]
        rd = safe_rd((form.get('rd') or [''])[0])
        ip = self.client_ip()
        keys = ('ip:' + ip, 'user:' + login)
        if blocked(*keys):
            return self.page(429, '<div class="err">Забагато невдалих спроб. Спробуйте через 15 хвилин.</div>', rd, login)
        note_fail(*keys)
        stored = load_users().get(login)
        if not check_password(pw, stored or _DUMMY) or not stored:
            self.log_message('login failed for %r', login)
            return self.page(401, '<div class="err">Неправильний логін або пароль.</div>', rd, login)
        clear_fails(*keys)
        self.log_message('login ok for %r', login)
        cookie = f'{COOKIE}={make_session(login, stored)}; Path=/; Max-Age={TTL}; HttpOnly; Secure; SameSite=Lax'
        self.send(303, headers=[('Location', rd), ('Set-Cookie', cookie)])


# ------------------------------------------------------------------ CLI

def cli(argv):
    if not argv or argv[0] not in ('add', 'del', 'list', 'serve'):
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == 'serve':
        secret()
        print(f'refco-admin-auth on {ADDR}:{PORT}', file=sys.stderr)
        ThreadingHTTPServer((ADDR, PORT), Handler).serve_forever()
        return 0
    users = load_users()
    if cmd == 'list':
        print('\n'.join(sorted(users)) or '(немає користувачів)')
        return 0
    if len(argv) < 2:
        print('Вкажіть логін')
        return 2
    login = argv[1].strip().lower()
    if cmd == 'del':
        if users.pop(login, None) is None:
            print(f'Користувача {login} немає')
            return 1
        save_users(users)
        print(f'Користувача {login} прибрано, його сесії завершено')
        return 0
    if not LOGIN_RE.fullmatch(login):
        print('Логін: латинські літери, цифри та . _ @ - (до 64 символів)')
        return 2
    pw = os.environ.get('REFCO_ADMIN_PASSWORD') or getpass.getpass(f'Пароль для {login}: ')
    if 'REFCO_ADMIN_PASSWORD' not in os.environ and pw != getpass.getpass('Ще раз: '):
        print('Паролі не збігаються')
        return 1
    if len(pw) < 10:
        print('Пароль має бути щонайменше 10 символів')
        return 1
    users[login] = hash_password(pw)
    save_users(users)
    print(f'Готово: {login} може входити на /admin/')
    return 0


if __name__ == '__main__':
    sys.exit(cli(sys.argv[1:]))
