"""«Проекты»: the GitHub App (judge.utils.hosting.github) and its views (judge.views.hosting.github).

GitHub itself is never called: FakeGithub answers the HTTP requests (also used by test_hosting_service and
test_hosting_sync).
"""
import base64
import hashlib
import hmac
import json
import os
import shutil
import tempfile
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils.translation import gettext as _

from judge.models import GithubAccount, HostedProject
from judge.test_hosting_rules import make_profile
from judge.utils.hosting import config, github
from judge.utils.hosting.github import GithubError

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = PRIVATE_KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
WEBHOOK_SECRET = 'whsec-test'
USER_ID = 5001


class Resp:
    def __init__(self, status=200, data=None, content=None, headers=None):
        self.status_code = status
        self.headers = headers or {}
        self.content = content if content is not None else json.dumps(data if data is not None else {}).encode()
        self.text = self.content.decode(errors='replace')

    def json(self):
        return json.loads(self.content.decode())


def repo_item(rid, name, owner=USER_ID, fork=False, pushed='2026-12-01T00:00:00Z', branch='main', private=False):
    return {'id': rid, 'name': name, 'full_name': 'stud/%s' % name, 'private': private, 'default_branch': branch,
            'pushed_at': pushed, 'fork': fork, 'owner': {'id': owner, 'login': 'stud'}}


class FakeGithub:
    """Routes "METHOD /path" to answers; an answer may be a callable(params, kwargs). Unknown paths give 404."""

    def __init__(self):
        self.routes = {}
        self.calls = []
        self.files = {}           # contents API: "owner/name" -> {"path": text or None for a folder}
        self.down = False

    def add(self, method, path, answer):
        self.routes['%s %s' % (method, path)] = answer

    def repo(self, item):
        self.add('GET', '/repos/%s' % item['full_name'], Resp(data=item))
        self.add('GET', '/repositories/%d' % item['id'], Resp(data=item))

    def count(self, method, path):
        return sum(1 for c in self.calls if c[0] == method and c[1] == path)

    def _contents(self, path, raw):
        parts = path.split('/')
        full, inner = '%s/%s' % (parts[2], parts[3]), '/'.join(parts[5:])
        tree = self.files.get(full)
        if tree is None:
            return Resp(404)
        if inner in tree:
            return Resp(200, content=tree[inner].encode()) if raw else Resp(data={'type': 'file', 'name': inner})
        if raw:
            return Resp(404)
        prefix = inner + '/' if inner else ''
        names = {}
        for name in tree:
            if name.startswith(prefix):
                rest = name[len(prefix):]
                names[rest.split('/')[0]] = 'dir' if '/' in rest else 'file'
        if not names:
            return Resp(404)
        return Resp(data=[{'name': n, 'type': t} for n, t in sorted(names.items())])

    def __call__(self, method, url, headers=None, params=None, data=None, json=None, timeout=None, **kwargs):
        parts = urlsplit(url)
        path = parts.path
        self.calls.append((method, path, dict(params or {}), dict(headers or {}), data, json))
        if self.down:
            raise requests.ConnectionError('down')
        raw = 'raw' in (headers or {}).get('Accept', '')
        if '/contents' in path and method == 'GET' and path.split('/')[4:5] == ['contents']:
            return self._contents(path, raw)
        answer = self.routes.get('%s %s' % (method, path))
        if answer is None:
            return Resp(404, {'message': 'Not Found'})
        if callable(answer):
            return answer(params or {}, {'headers': headers, 'data': data, 'json': json})
        return answer


class GithubCase(TestCase):
    """A temporary secrets file with a configured App, an empty cache and FakeGithub instead of the network."""

    def setUp(self):
        super().setUp()
        cache.clear()
        config.forget()
        self.directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directory, True)
        override = override_settings(OLYMP_SECRETS_FILE=os.path.join(self.directory, 'site_secrets.json'),
                                     OLYMP_DEVELOPERS=('boss',))
        override.enable()
        self.addCleanup(override.disable)
        config.set_secrets({config.GITHUB_APP_ID: '123', config.GITHUB_APP_SLUG: 'olymp-projects',
                            config.GITHUB_CLIENT_ID: 'Iv1.client', config.GITHUB_CLIENT_SECRET: 'client-secret',
                            config.GITHUB_WEBHOOK_SECRET: WEBHOOK_SECRET, config.GITHUB_PRIVATE_KEY: PEM})
        self.gh = FakeGithub()
        self.gh.add('POST', '/app/installations/77/access_tokens', Resp(201, {'token': 'ghs_install'}))
        patcher = mock.patch('judge.utils.hosting.github.requests.request', side_effect=self.gh)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.deleted = []
        patcher = mock.patch('judge.utils.hosting.github.requests.delete',
                             side_effect=lambda *a, **k: self.deleted.append((a, k)) or Resp(204))
        patcher.start()
        self.addCleanup(patcher.stop)

    def connected(self, profile, github_id=USER_ID, installation=77):
        return GithubAccount.objects.create(profile=profile, github_id=github_id, login='stud',
                                            installation_id=installation)


class AppTest(GithubCase):
    def test_configured(self):
        self.assertTrue(github.configured())
        config.set_secrets({config.GITHUB_WEBHOOK_SECRET: ''})
        self.assertFalse(github.configured())
        with self.assertRaises(GithubError):
            github.connect_url(mock.Mock(user=mock.Mock(id=1)))

    def test_jwt_is_rs256_signed_by_the_app_key(self):
        token = github.app_jwt(now=1767000000)
        header, payload, signature = token.split('.')

        def unpad(part):
            return base64.urlsafe_b64decode(part + '=' * (-len(part) % 4))
        self.assertEqual(json.loads(unpad(header)), {'alg': 'RS256', 'typ': 'JWT'})
        self.assertEqual(json.loads(unpad(payload)), {'iat': 1767000000 - 60, 'exp': 1767000000 + 540, 'iss': '123'})
        PRIVATE_KEY.public_key().verify(unpad(signature), ('%s.%s' % (header, payload)).encode(),
                                        padding.PKCS1v15(), hashes.SHA256())

    def test_check_app(self):
        app = {'slug': 'olymp-projects', 'name': 'OshSU Projects', 'client_id': 'Iv1.client', 'installations_count': 3,
               'permissions': {'contents': 'read', 'metadata': 'read'}, 'events': ['push']}
        self.gh.add('GET', '/app', Resp(data=app))
        ok, text = github.check_app()
        self.assertTrue(ok, text)
        self.assertIn('OshSU Projects', text)
        self.assertIn('3', text)
        self.gh.add('GET', '/app', Resp(data=dict(app, slug='other', permissions={}, events=[])))
        ok, text = github.check_app()
        self.assertFalse(ok)
        self.assertIn('other', text)
        self.assertIn('Push', text)
        self.gh.add('GET', '/app', Resp(401, data={'message': 'bad credentials'}))
        self.assertFalse(github.check_app()[0])
        config.set_secrets({config.GITHUB_WEBHOOK_SECRET: ''})
        self.assertFalse(github.check_app()[0])

    def test_bad_private_key(self):
        config.set_secrets({config.GITHUB_PRIVATE_KEY: 'not a key'})
        with self.assertRaises(GithubError):
            github.app_jwt()

    def test_installation_token_is_cached(self):
        self.assertEqual(github.installation_token(77), 'ghs_install')
        self.assertEqual(github.installation_token(77), 'ghs_install')
        self.assertEqual(self.gh.count('POST', '/app/installations/77/access_tokens'), 1)
        auth = self.gh.calls[0][3]['Authorization']
        self.assertTrue(auth.startswith('Bearer ') and auth.count('.') == 2)
        github.forget_token(77)
        github.installation_token(77)
        self.assertEqual(self.gh.count('POST', '/app/installations/77/access_tokens'), 2)

    def test_installation_gone(self):
        with self.assertRaises(GithubError) as e:
            github.installation_token(78)
        self.assertFalse(e.exception.temporary)
        with self.assertRaises(GithubError):
            github.installation_token(None)

    def test_network_errors_are_temporary(self):
        self.gh.down = True
        with self.assertRaises(GithubError) as e:
            github.installation_token(77)
        self.assertTrue(e.exception.temporary)
        self.gh.down = False
        self.gh.add('POST', '/app/installations/79/access_tokens', Resp(502))
        with self.assertRaises(GithubError) as e:
            github.installation_token(79)
        self.assertTrue(e.exception.temporary)
        self.gh.add('POST', '/app/installations/80/access_tokens',
                    Resp(403, {}, headers={'X-RateLimit-Remaining': '0'}))
        with self.assertRaises(GithubError) as e:
            github.installation_token(80)
        self.assertTrue(e.exception.temporary)
        self.gh.add('POST', '/app/installations/81/access_tokens', Resp(401))
        with self.assertRaises(GithubError) as e:
            github.installation_token(81)
        self.assertFalse(e.exception.temporary)

    def test_verify_webhook(self):
        body = b'{"zen": "x"}'
        good = 'sha256=' + hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
        self.assertTrue(github.verify_webhook(body, good))
        self.assertFalse(github.verify_webhook(body + b' ', good))
        self.assertFalse(github.verify_webhook(body, good.replace('sha256=', 'sha1=')))
        self.assertFalse(github.verify_webhook(body, ''))
        config.set_secrets({config.GITHUB_WEBHOOK_SECRET: ''})
        self.assertFalse(github.verify_webhook(body, good))


class ConnectTest(GithubCase):
    def setUp(self):
        super().setUp()
        self.student = make_profile('student')
        self.client.force_login(self.student.user)
        self.gh.add('POST', '/login/oauth/access_token', Resp(data={'access_token': 'gho_user'}))
        self.gh.add('GET', '/user', Resp(data={'id': USER_ID, 'login': 'stud'}))
        self.installations = [{'id': 77, 'account': {'id': USER_ID, 'type': 'User', 'login': 'stud'}}]
        self.gh.add('GET', '/user/installations', lambda p, k: Resp(data={'installations': self.installations}))

    def state(self, user_id=None):
        return github.make_state(user_id or self.student.user.id)

    def test_connect_signs_in_first(self):
        response = self.client.get('/projects/github/connect')
        self.assertEqual(response.status_code, 302)
        url = urlsplit(response['Location'])
        self.assertEqual((url.netloc, url.path), ('github.com', '/login/oauth/authorize'))
        self.assertEqual(parse_qs(url.query)['client_id'], ['Iv1.client'])
        state = parse_qs(url.query)['state'][0]
        request = mock.Mock(GET={'state': state}, user=self.student.user)
        github.check_state(request)

    def test_connect_without_configuration(self):
        config.set_secrets({config.GITHUB_PRIVATE_KEY: ''})
        response = self.client.get('/projects/github/connect')
        self.assertEqual(response['Location'], '/projects/?github=off')

    def test_callback_connects_the_own_installation(self):
        response = self.client.get('/projects/github/callback', {'code': 'c0de', 'state': self.state(),
                                                                 'installation_id': '77', 'setup_action': 'install'})
        self.assertEqual(response['Location'], '/projects/?github=connected')
        account = GithubAccount.objects.get(profile=self.student)
        self.assertEqual((account.github_id, account.login, account.installation_id), (USER_ID, 'stud', 77))
        exchange = [c for c in self.gh.calls if c[1] == '/login/oauth/access_token'][0]
        self.assertEqual(exchange[4], {'client_id': 'Iv1.client', 'client_secret': 'client-secret', 'code': 'c0de'})
        self.assertEqual(len(self.deleted), 1)          # the user's token is revoked at once
        self.assertEqual(self.deleted[0][1]['json'], {'access_token': 'gho_user'})
        messages = [str(m) for m in response.wsgi_request._messages]
        self.assertEqual(len(messages), 1)
        self.assertIn('stud', messages[0])

    def test_callback_updates_an_existing_account(self):
        self.connected(self.student, installation=5)
        self.client.get('/projects/github/callback', {'code': 'c0de', 'state': self.state()})
        self.assertEqual(GithubAccount.objects.get(profile=self.student).installation_id, 77)

    def test_organization_installs_are_refused(self):
        self.installations = [{'id': 90, 'account': {'id': 999, 'type': 'Organization', 'login': 'club'}}]
        response = self.client.get('/projects/github/callback', {'code': 'c0de', 'state': self.state()})
        self.assertEqual(response['Location'], '/projects/?github=error')
        self.assertFalse(GithubAccount.objects.exists())
        self.assertEqual(len(list(response.wsgi_request._messages)), 1)

    def test_not_installed_goes_on_to_the_installation_page(self):
        self.installations = []
        state = self.state()
        response = self.client.get('/projects/github/callback', {'code': 'c0de', 'state': state})
        url = urlsplit(response['Location'])
        self.assertEqual((url.netloc, url.path), ('github.com', '/apps/olymp-projects/installations/new'))
        self.assertEqual(parse_qs(url.query), {'state': [state]})
        self.assertFalse(GithubAccount.objects.exists())
        # Back from an installation that is still not the user's own: an error, not a loop.
        response = self.client.get('/projects/github/callback', {'code': 'c0de', 'state': state,
                                                                 'installation_id': '5'})
        self.assertEqual(response['Location'], '/projects/?github=error')

    def test_state_of_another_user_or_forged(self):
        for state in (self.state(user_id=self.student.user.id + 1), 'forged', ''):
            response = self.client.get('/projects/github/callback', {'code': 'c0de', 'state': state})
            self.assertEqual(response['Location'], '/projects/?github=error')
        self.assertEqual(self.gh.count('POST', '/login/oauth/access_token'), 0)

    def test_expired_state(self):
        old = github.make_state(self.student.user.id, now=0)
        with mock.patch('django.core.signing.time.time', return_value=10 ** 10):
            response = self.client.get('/projects/github/callback', {'code': 'c0de', 'state': old})
        self.assertEqual(response['Location'], '/projects/?github=error')

    def test_code_refused(self):
        self.gh.add('POST', '/login/oauth/access_token', Resp(data={'error': 'bad_verification_code'}))
        response = self.client.get('/projects/github/callback', {'code': 'c0de', 'state': self.state()})
        self.assertEqual(response['Location'], '/projects/?github=error')

    def test_account_of_somebody_else(self):
        other = make_profile('other')
        self.connected(other)
        response = self.client.get('/projects/github/callback', {'code': 'c0de', 'state': self.state()})
        self.assertEqual(response['Location'], '/projects/?github=error')
        self.assertFalse(GithubAccount.objects.filter(profile=self.student).exists())

    def test_installed_before_asks_for_sign_in(self):
        state = self.state()
        response = self.client.get('/projects/github/callback', {'installation_id': '77', 'setup_action': 'update',
                                                                 'state': state})
        url = urlsplit(response['Location'])
        self.assertEqual((url.netloc, url.path), ('github.com', '/login/oauth/authorize'))
        self.assertEqual(parse_qs(url.query), {'client_id': ['Iv1.client'], 'state': [state]})

    def test_callback_needs_sign_in(self):
        self.client.logout()
        response = self.client.get('/projects/github/callback', {'code': 'c0de', 'state': self.state()})
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('github=', response['Location'])

    def test_disconnect(self):
        self.connected(self.student)
        self.assertEqual(self.client.get('/projects/github/disconnect').status_code, 405)
        response = self.client.post('/projects/github/disconnect', HTTP_ACCEPT='application/json')
        self.assertEqual(response.json(), {'ok': True})
        self.assertFalse(GithubAccount.objects.exists())
        self.connected(self.student)
        response = self.client.post('/projects/github/disconnect')
        self.assertEqual(response['Location'], '/projects/')
        self.assertFalse(GithubAccount.objects.exists())


class ReposTest(GithubCase):
    def setUp(self):
        super().setUp()
        self.student = make_profile('student')
        self.account = self.connected(self.student)

    def test_only_own_repositories_newest_first(self):
        items = [repo_item(1, 'old', pushed='2026-01-01T00:00:00Z'),
                 repo_item(2, 'fresh', pushed='2026-12-20T00:00:00Z'),
                 repo_item(3, 'forked', fork=True), repo_item(4, 'theirs', owner=42)]
        self.gh.add('GET', '/installation/repositories', Resp(data={'repositories': items}))
        found = github.repos(self.account)
        self.assertEqual([r['name'] for r in found], ['fresh', 'old'])
        self.assertEqual(set(found[0]), {'id', 'full_name', 'name', 'private', 'default_branch', 'pushed_at'})
        self.assertEqual([r['name'] for r in github.repos(self.account, 'OL')], ['old'])
        self.assertEqual(self.gh.count('GET', '/installation/repositories'), 1)       # cached
        auth = [c for c in self.gh.calls if c[1] == '/installation/repositories'][0][3]['Authorization']
        self.assertEqual(auth, 'Bearer ghs_install')

    def test_pages(self):
        first = [repo_item(n, 'r%d' % n) for n in range(100)]
        second = [repo_item(500, 'last')]
        self.gh.add('GET', '/installation/repositories',
                    lambda p, k: Resp(data={'repositories': first if p['page'] == 1 else second}))
        self.assertEqual(len(github.repos(self.account)), 101)
        self.assertEqual(self.gh.count('GET', '/installation/repositories'), 2)

    def test_not_connected(self):
        self.account.installation_id = None
        with self.assertRaises(GithubError):
            github.repos(self.account)

    def test_check_repo(self):
        self.gh.repo(repo_item(1, 'site', branch='dev'))
        self.gh.repo(repo_item(2, 'fork', fork=True))
        self.gh.repo(repo_item(3, 'theirs', owner=42))
        self.assertEqual(github.check_repo(self.account, 'stud/site')['default_branch'], 'dev')
        self.assertEqual(github.check_repo(self.account, 'ignored/x', repo_id=1)['full_name'], 'stud/site')
        gone = _('Репозиторий не найден или приложению не дан доступ к нему')
        for name, text in (('stud/fork', _('Форки не принимаются')), ('stud/none', gone), ('bad name', gone),
                           ('stud/theirs', _('Можно только свои репозитории'))):
            with self.assertRaises(GithubError) as e:
                github.check_repo(self.account, name)
            self.assertIn(text, str(e.exception))
        github.check_repo(self.account, 'stud/site')
        self.assertEqual(self.gh.count('GET', '/repos/stud/site'), 2)                # never cached

    def test_branches_default_first(self):
        self.gh.repo(repo_item(1, 'site', branch='main'))
        self.gh.add('GET', '/repos/stud/site/branches', Resp(data=[{'name': 'zeta'}, {'name': 'main'},
                                                                   {'name': 'alpha'}]))
        self.assertEqual(github.branches(self.account, 'stud/site'), ['main', 'alpha', 'zeta'])

    def test_head(self):
        self.gh.add('GET', '/repos/stud/site/commits/feature%2Fx', Resp(data={
            'sha': 'a' * 40, 'commit': {'message': 'Add page\n\nlong text'}}))
        self.assertEqual(github.head(self.account, 'stud/site', 'feature/x'), ('a' * 40, 'Add page'))
        with self.assertRaises(GithubError):
            github.head(self.account, 'stud/site', 'nope')
        with self.assertRaises(GithubError):
            github.head(self.account, 'stud/site', 'a..b')


class DetectTest(GithubCase):
    def setUp(self):
        super().setUp()
        self.account = self.connected(make_profile('student'))

    def guess(self, files, root=''):
        cache.clear()
        self.gh.files['stud/site'] = files
        return github.detect(self.account, 'stud/site', 'main', root)

    def test_same_rules_as_the_agent(self):
        react = json.dumps({'scripts': {'build': 'vite build'}, 'dependencies': {'react': '18'}})
        cases = [
            ({'Dockerfile': 'FROM python', 'manage.py': ''}, 'docker'),
            ({'manage.py': '', 'requirements.txt': 'flask'}, 'django'),
            ({'package.json': react, 'requirements.txt': 'django'}, 'react'),
            ({'requirements.txt': 'fastapi==0.1\nuvicorn'}, 'fastapi'),
            ({'pyproject.toml': 'dependencies = ["Flask>=3"]'}, 'flask'),
            ({'Pipfile': 'django = "*"'}, 'django'),
            ({'requirements.txt': 'flask-cors-like-nothing'}, 'auto'),
            ({'composer.json': '{}'}, 'php'),
            ({'index.php': '<?php'}, 'php'),
            ({'public/index.php': '<?php', 'README.md': ''}, 'php'),
            ({'docs/index.html': '<html>', 'README.md': ''}, 'static'),
            ({'index.html': '<html>'}, 'static'),
            ({'package.json': json.dumps({'scripts': {'build': 'tsc'}})}, 'react'),
            ({'README.md': 'hello'}, 'auto'),
            ({'package.json': 'not json', 'README.md': ''}, 'auto'),
            ({'package.json': json.dumps({'dependencies': {'express': '4'}})}, 'node'),
            ({'package.json': json.dumps({'scripts': {'start': 'node index.js'}})}, 'node'),
        ]
        for files, expected in cases:
            self.assertEqual(self.guess(files), expected, files)

    def test_root_dir(self):
        self.assertEqual(self.guess({'backend/manage.py': '', 'frontend/index.html': ''}, 'backend'), 'django')
        self.assertEqual(self.guess({'backend/manage.py': '', 'frontend/index.html': ''}, '/frontend/'), 'static')
        with self.assertRaises(GithubError):
            github.detect(self.account, 'stud/site', 'main', '../etc')
        self.assertEqual(github.clean_dir(' /a//b/ '), 'a/b')

    def test_cached_and_refs(self):
        self.guess({'manage.py': ''})
        listing = [c for c in self.gh.calls if c[1] == '/repos/stud/site/contents/'][0]
        self.assertEqual(listing[2], {'ref': 'main'})
        calls = len(self.gh.calls)
        github.detect(self.account, 'stud/site', 'main', '')
        self.assertEqual(len(self.gh.calls), calls)

    def test_github_down(self):
        self.gh.down = True
        with self.assertRaises(GithubError) as e:
            self.guess({'manage.py': ''})
        self.assertTrue(e.exception.temporary)


class WebhookTest(GithubCase):
    def post(self, event, data, secret=WEBHOOK_SECRET):
        body = json.dumps(data).encode()
        signature = 'sha256=' + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return self.client.post('/projects/github/webhook', body, content_type='application/json',
                                HTTP_X_GITHUB_EVENT=event, HTTP_X_HUB_SIGNATURE_256=signature)

    def test_signature_and_ping(self):
        self.assertEqual(self.post('ping', {'zen': 'x'}, secret='wrong').status_code, 403)
        self.assertEqual(self.client.get('/projects/github/webhook').status_code, 405)
        response = self.post('ping', {'zen': 'x'})
        self.assertEqual((response.status_code, response.json()), (200, {'ok': True}))

    @mock.patch('judge.views.hosting.github.service.on_push', return_value=2)
    def test_push(self, on_push):
        data = {'ref': 'refs/heads/main', 'after': 'b' * 40, 'repository': {'id': 9},
                'head_commit': {'message': 'Fix\nmore'}}
        response = self.post('push', data)
        self.assertEqual((response.status_code, response.json()), (202, {'builds': 2}))
        on_push.assert_called_once_with(9, 'main', 'b' * 40, 'Fix')
        on_push.reset_mock()
        self.post('push', dict(data, ref='refs/tags/v1'))
        self.post('push', dict(data, deleted=True, after='0' * 40))
        on_push.assert_not_called()

    def test_installation_events(self):
        student = make_profile('student')
        account = self.connected(student)
        self.post('installation', {'action': 'deleted', 'installation': {'id': 77, 'account': {'id': USER_ID}}})
        account.refresh_from_db()
        self.assertIsNone(account.installation_id)
        self.post('installation', {'action': 'created', 'installation': {
            'id': 88, 'account': {'id': USER_ID, 'type': 'User'}}})
        account.refresh_from_db()
        self.assertEqual(account.installation_id, 88)
        self.post('installation', {'action': 'created', 'installation': {
            'id': 99, 'account': {'id': USER_ID, 'type': 'Organization'}}})
        account.refresh_from_db()
        self.assertEqual(account.installation_id, 88)
        response = self.post('installation_repositories', {'action': 'removed', 'installation': {'id': 88}})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(self.post('star', {}).status_code, 202)
        self.assertFalse(HostedProject.objects.exists())
