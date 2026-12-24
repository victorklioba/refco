"""Repository hygiene: no secrets or symlinks in the public repository, workflows pinned,
uploads without scripts, admin folders match what the login service lets the admin save."""
import importlib.util
import os
import re
import subprocess
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
TEXT = ('.html', '.js', '.json', '.yml', '.yaml', '.py', '.sh', '.md', '.txt', '.conf', '.inc', '.css', '.xml', '.svg')
SECRETS = re.compile(
    r'github_pat_[A-Za-z0-9_]{30,}|gh[pousr]_[A-Za-z0-9]{36,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{20,}'
    r'|-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----|sk-ant-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{35}')


def git(*args):
    return subprocess.run(['git', '-C', ROOT, *args], capture_output=True, text=True, check=True).stdout


def auth_module():
    spec = importlib.util.spec_from_file_location('admin_auth_repo', os.path.join(ROOT, 'deploy', 'admin-auth', 'refco-admin-auth.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Repository(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = [line.split(None, 3) for line in git('ls-files', '-s', '-z').split('\0') if line]
        cls.files = [entry[3] for entry in cls.index]

    def test_no_symlinks(self):
        # the server copies the repository into the web folder: a link could expose server files
        self.assertEqual([path for mode, _, _, path in self.index if mode == '120000'], [])

    def test_no_secrets(self):
        found = []
        for path in self.files:
            full = os.path.join(ROOT, path)
            if not path.endswith(TEXT) or not os.path.isfile(full) or os.path.getsize(full) > 3_000_000:
                continue
            with open(full, encoding='utf-8', errors='ignore') as f:
                if SECRETS.search(f.read()):
                    found.append(path)
        self.assertEqual(found, [])

    def test_no_server_files_in_repo(self):
        bad = [p for p in self.files if re.search(r'(^|/)(\.env(\..*)?|id_rsa|id_ed25519|.*\.pem|.*\.key|admin-users\.json)$', p)]
        self.assertEqual(bad, [])

    def test_uploads_have_no_scripts(self):
        allowed = auth_module().UPLOAD_EXT
        bad = [p for p in self.files if p.startswith(('build/uploads/', 'downloads/files/'))
               and not p.endswith('.gitkeep') and p.rsplit('.', 1)[-1].lower() not in allowed]
        self.assertEqual(bad, [])

    def test_admin_saves_only_where_allowed(self):
        """Folders in admin/config.yml must be the ones the login service accepts, or saving breaks."""
        auth = auth_module()
        with open(os.path.join(ROOT, 'admin', 'config.yml'), encoding='utf-8') as f:
            config = f.read()
        media = re.findall(r'^\s*media_folder:\s*["\']?/?([^"\'\s#]+)', config, re.M)
        self.assertTrue(media)
        for folder in media:
            self.assertEqual(auth.check_path(folder.strip('/') + '/x.jpg'), 'upload', folder)
        folders = re.findall(r'^\s*(?:folder|file):\s*["\']?([^"\'\s#]+)', config, re.M)
        self.assertTrue(folders)
        for item in folders:
            path = item if item.endswith('.json') else item.rstrip('/') + '/x.json'
            self.assertEqual(auth.check_path(path), 'content', item)
        self.assertIn(f'repo: {auth.REPO}', config)
        self.assertIn(f'branch: {auth.BRANCH}', config)


class Workflows(unittest.TestCase):
    def setUp(self):
        folder = os.path.join(ROOT, '.github', 'workflows')
        self.workflows = {}
        for name in sorted(os.listdir(folder)):
            with open(os.path.join(folder, name), encoding='utf-8') as f:
                self.workflows[name] = f.read()

    def test_actions_pinned_by_commit(self):
        for name, text in self.workflows.items():
            for uses in re.findall(r'^\s*-?\s*uses:\s*(\S+)', text, re.M):
                if not uses.startswith('./'):
                    self.assertRegex(uses, r'@[0-9a-f]{40}$', f'{name}: {uses}')

    def test_permissions_declared(self):
        for name, text in self.workflows.items():
            self.assertRegex(text, r'(?m)^permissions:', name)
            self.assertNotIn('pull_request_target', text, name)
            self.assertNotRegex(text, r'permissions:\s*write-all', name)

    def test_no_untrusted_text_in_shell(self):
        # texts written by other people must reach a script through env, never through ${{ }} in run:
        risky = re.compile(r'\$\{\{\s*github\.(event\.(issue|pull_request|comment|review|head_commit|commits)|head_ref)')
        for name, text in self.workflows.items():
            self.assertIsNone(risky.search(text), name)


if __name__ == '__main__':
    unittest.main()
