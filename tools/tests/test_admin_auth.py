"""Admin login service: what a signed-in editor may send to GitHub, sessions, redirects.

    python3 -m unittest discover -s tools/tests
"""
import base64
import importlib.util
import json
import os
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
os.environ['REFCO_ADMIN_ETC'] = tempfile.mkdtemp()
spec = importlib.util.spec_from_file_location('admin_auth', os.path.join(ROOT, 'deploy', 'admin-auth', 'refco-admin-auth.py'))
auth = importlib.util.module_from_spec(spec)
spec.loader.exec_module(auth)

HEAD = 'a' * 40
MUTATION = '''
    mutation($input: CreateCommitOnBranchInput!) {
      createCommitOnBranch(input: $input) {
        commit {
          oid
          committedDate
          file_0: file(path: "content/news/novyna.json") { oid }
        }
      }
    }
'''
QUERY = '''
    query($owner: String!, $repo: String!, $branch: String!) {
      repository(owner: $owner, name: $repo) {
        ref(qualifiedName: $branch) { target { ... on Commit { oid message } } }
      }
    }
'''


def b64(obj):
    raw = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode()
    return base64.b64encode(raw).decode()


def commit(additions=None, deletions=None, **over):
    inp = {
        'branch': {'repositoryNameWithOwner': 'victorklioba/refco', 'branchName': 'main'},
        'expectedHeadOid': HEAD,
        'fileChanges': {'additions': [{'path': 'content/news/novyna.json', 'contents': b64({'title': 'Новина'})}]
                        if additions is None else additions, 'deletions': deletions or []},
        'message': {'headline': 'Адмінка: змінено новину'},
    }
    inp.update(over)
    return inp


def body(query=MUTATION, variables=None, **extra):
    doc = {'query': query, 'variables': {'input': commit()} if variables is None else variables}
    doc.update(extra)
    return json.dumps(doc)


class Paths(unittest.TestCase):
    def test_allowed(self):
        for p in ('content/news/novyna.json', 'content/settings/company.json', 'content/pages-extra/pro-nas.json',
                  'content/porady/2026-12-29-porada.json'):
            self.assertEqual(auth.check_path(p), 'content', p)
        for p in ('build/uploads/foto.JPG', 'build/uploads/2026/схема монтажу.png', 'build/uploads/logo.svg',
                  'build/uploads/instrukciya.docx', 'downloads/files/katalog.pdf', 'downloads/files/price.xlsx',
                  'downloads/files/schema.svg'):
            self.assertEqual(auth.check_path(p), 'upload', p)

    def test_denied(self):
        for p in ('index.html', 'admin/index.html', 'admin/config.yml', '.github/workflows/cms-build.yml',
                  'tools/seo/indexnow.py', 'deploy/update.sh', 'build/930.deccb59b.js', 'build/js/ua-search.js',
                  'content/news/../../index.html', 'content/../index.html', 'build/uploads/../../index.html',
                  'build/uploads//x.jpg', '/build/uploads/x.jpg', 'build/uploads/x.html', 'build/uploads/x.js',
                  'build/uploads/x.php', 'build/uploads/x', 'build/uploads/.htaccess', 'build/uploads/a\\b.jpg',
                  'build/uploads/a\nb.jpg', 'build/uploads/x.jpg.', 'downloads/files/x.exe', 'downloads/files/x.sh',
                  'downloads/files/x.htm', 'build/uploads/x.svg/y.html', 'build/uploadsx/a.jpg',
                  'content/news/x.json/y', 'content/news/x.yml', 'content/x.json', 'content/news/.x.json',
                  'Content/news/x.json', 'CNAME', 'robots.txt', '', 'a' * 301, None, 5, ['content/news/x.json']):
            with self.assertRaises(auth.Denied, msg=repr(p)):
                auth.check_path(p)

    def test_fixed_files_are_not_deleted(self):
        self.assertEqual(auth.check_path('content/news/x.json', deleting=True), 'content')
        for p in ('content/settings/company.json', 'content/pages/imprint.json'):
            with self.assertRaises(auth.Denied):
                auth.check_path(p, deleting=True)


class Commits(unittest.TestCase):
    def test_save_from_the_admin(self):
        self.assertEqual(auth.check_request(body()), (['content/news/novyna.json'], []))

    def test_upload_and_delete(self):
        v = {'input': commit(additions=[{'path': 'build/uploads/foto.jpg', 'contents': b64(b'\xff\xd8\xff')}],
                             deletions=[{'path': 'content/news/stara.json'}])}
        self.assertEqual(auth.check_request(body(variables=v)), (['build/uploads/foto.jpg'], ['content/news/stara.json']))

    def test_other_files_repos_branches(self):
        bad = [
            commit(additions=[{'path': 'index.html', 'contents': b64(b'<script>')}]),
            commit(additions=[{'path': '.github/workflows/x.yml', 'contents': b64(b'on: push')}]),
            commit(additions=[], deletions=[{'path': 'index.html'}]),
            commit(additions=[], deletions=[]),
            commit(additions={'path': 'index.html', 'contents': b64(b'x')}),  # GraphQL makes a list of it
            commit(additions=[{'path': 'content/news/x.json', 'contents': b64(b'<script>alert(1)</script>')}]),
            commit(additions=[{'path': 'content/news/x.json', 'contents': b64([1, 2])}]),
            commit(additions=[{'path': 'content/news/x.json', 'contents': 'не base64'}]),
            commit(additions=[{'path': 'content/news/x.json', 'contents': b64({'a': 'x' * (1024 * 1024)})}]),
            commit(additions=[{'path': 'content/news/x.json', 'contents': b64({}), 'mode': '100755'}]),
            commit(branch={'repositoryNameWithOwner': 'victorklioba/other', 'branchName': 'main'}),
            commit(branch={'repositoryNameWithOwner': 'victorklioba/refco', 'branchName': 'gh-pages'}),
            commit(branch={'id': 'B_abc'}),
            commit(branch={'repositoryNameWithOwner': 'victorklioba/refco', 'branchName': 'main', 'id': 'B_abc'}),
            commit(expectedHeadOid='main'),
            commit(message={'headline': 'x' * 5001}),
            commit(message='текст'),
            commit(extra=1),
        ]
        for inp in bad:
            with self.assertRaises(auth.Denied, msg=json.dumps(inp)[:200]):
                auth.check_request(body(variables={'input': inp}))

    def test_repo_name_case(self):
        v = {'input': commit(branch={'repositoryNameWithOwner': 'VictorKlioba/Refco', 'branchName': 'refs/heads/main'})}
        self.assertEqual(auth.check_request(body(variables=v))[0], ['content/news/novyna.json'])


class GraphQL(unittest.TestCase):
    def test_queries_pass(self):
        for q in (QUERY, '{ viewer { login } }', 'query Q { rateLimit { remaining } }',
                  'query { a } fragment F on Commit { oid }'):
            self.assertIsNone(auth.check_request(json.dumps({'query': q, 'variables': {'owner': 'x'}})), q)
        self.assertIsNone(auth.check_request(json.dumps({'query': '{ viewer { login } }'})))

    def test_other_mutations(self):
        var = '$input: CreateCommitOnBranchInput!'
        for q in (
            'mutation { deleteRef(input: {refId: "x"}) { clientMutationId } }',
            'mutation($input: DeleteRefInput!) { deleteRef(input: $input) { clientMutationId } }',
            'mutation($input: CreateCommitOnBranchInput!) { updateRef(input: $input) { clientMutationId } }',
            # a second mutation next to the allowed one
            f'mutation({var}) {{ createCommitOnBranch(input: $input) {{ commit {{ oid }} }} '
            'deleteRef(input: {refId: "x"}) { clientMutationId } }',
            f'mutation({var}) {{ a: deleteRef(input: {{refId: "x"}}) {{ clientMutationId }} '
            'createCommitOnBranch(input: $input) { commit { oid } } }',
            # input written in the query itself, where the paths are not checked
            'mutation { createCommitOnBranch(input: {branch: {id: "x"}, fileChanges: {}}) { commit { oid } } }',
            f'mutation({var}, $b: String) {{ createCommitOnBranch(input: $input) {{ commit {{ oid }} }} }}',
            f'mutation({var} = {{}}) {{ createCommitOnBranch(input: $input) {{ commit {{ oid }} }} }}',
            f'mutation({var}) @skip(if: false) {{ createCommitOnBranch(input: $input) {{ commit {{ oid }} }} }}',
            f'mutation({var}) {{ ...F }} fragment F on Mutation {{ deleteRef(input: {{refId: "x"}}) {{ clientMutationId }} }}',
            f'mutation({var}) {{ createCommitOnBranch(input: $input) {{ commit {{ oid }} }} }} '
            'fragment F on Commit { oid }',
            # two operations
            f'query {{ viewer {{ login }} }} mutation({var}) {{ createCommitOnBranch(input: $input) {{ commit {{ oid }} }} }}',
            'subscription { x }', 'mutation', 'mutation {', '{', '', 'query { a } }', 'query { "\n" }',
            # the tail hidden in a comment or a string must stay hidden for GitHub too
            f'mutation({var}) {{ createCommitOnBranch(input: $input) {{ commit {{ oid }} }} # }}\n'
            'deleteRef(input: {refId: "x"}) { clientMutationId } }',
            f'mutation({var}) {{ createCommitOnBranch(input: $input) {{ commit {{ f: file(path: """a\\"""") {{ oid }} }} }} '
            'deleteRef(input: {refId: "x"}) { clientMutationId } }',
        ):
            with self.assertRaises(auth.Denied, msg=q):
                auth.check_request(body(query=q))

    def test_names_aliases_comments(self):
        q = ('mutation Save($v: CreateCommitOnBranchInput!) { # коментар }\n'
             ' save: createCommitOnBranch(input: $v) { commit { oid f: file(path: "a}b{") { oid } } } }')
        self.assertEqual(auth.check_request(json.dumps({'query': q, 'variables': {'v': commit()}}))[0],
                         ['content/news/novyna.json'])

    def test_variables_must_match(self):
        for v in ({}, {'input': commit(), 'other': 1}, {'other': commit()}, None, [commit()]):
            with self.assertRaises(auth.Denied):
                auth.check_request(json.dumps({'query': MUTATION, 'variables': v}))

    def test_strict_json(self):
        ok = body()
        for text in (
            ok[:-1] + ', "query": "{ viewer { login } }"}',          # duplicate key: which one wins?
            '{"query": "{ a }", "query": ' + json.dumps(MUTATION) + '}',
            ok[:-1] + ', "operationName": "X"}', ok[:-1] + ', "extensions": {}}',
            '[' + ok + ']', '"text"', '', '{', '{"variables": {}}', '{"query": 5}', '{"query": NaN}',
            json.dumps({'query': MUTATION, 'variables': {'input': commit()}}).replace(
                '"deletions": []', '"deletions": [], "additions": []'),  # duplicate inside
        ):
            with self.assertRaises(auth.Denied, msg=text[:120]):
                auth.check_request(text)


class Sessions(unittest.TestCase):
    def test_roundtrip_and_tamper(self):
        users = {'andy': auth.hash_password('дуже-довгий-пароль')}
        auth.save_users(users)
        cookie = auth.make_session('andy', users['andy'])
        self.assertEqual(auth.read_session(cookie), 'andy')
        self.assertIsNone(auth.read_session(cookie[:-1] + ('0' if cookie[-1] != '0' else '1')))
        users['root'] = auth.hash_password('пароль-іншого-адміна')
        auth.save_users(users)
        forged = base64.urlsafe_b64encode(base64.urlsafe_b64decode(cookie).replace(b'andy|', b'root|', 1)).decode()
        self.assertIsNone(auth.read_session(forged))  # a session of one admin does not open another
        expired = base64.urlsafe_b64encode(b'andy|1|' + b'0' * 64).decode()
        self.assertIsNone(auth.read_session(expired))
        self.assertIsNone(auth.read_session(''))
        users['andy'] = auth.hash_password('новий-пароль')  # password change signs everyone out
        auth.save_users(users)
        self.assertIsNone(auth.read_session(cookie))

    def test_password(self):
        h = auth.hash_password('правильний пароль')
        self.assertTrue(auth.check_password('правильний пароль', h))
        self.assertFalse(auth.check_password('інший', h))
        self.assertFalse(auth.check_password('x', 'not-a-hash'))

    def test_redirect_stays_on_admin(self):
        self.assertEqual(auth.safe_rd('/admin/#/collections/news'), '/admin/#/collections/news')
        for rd in ('https://evil.example/', '//evil.example/', '/admin/\r\nSet-Cookie: a=b', '/\\evil.example',
                   '/kontakty.html', '', None):
            self.assertEqual(auth.safe_rd(rd), '/admin/', repr(rd))


if __name__ == '__main__':
    unittest.main()
