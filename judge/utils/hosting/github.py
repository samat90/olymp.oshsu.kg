"""The site's GitHub App: connecting a user's account, their repositories, installation tokens, webhooks.

The App needs Contents and Metadata (read) and the Push event; its Setup URL is /projects/github/callback with
"Request user authorization (OAuth) during installation" on, and the webhook URL /projects/github/webhook. Only
repositories owned by the connected account itself and not forks are offered and built. No user token is kept:
the one-time OAuth code only proves whose installation it is, and the token it gives is revoked at once.
"""
import base64
import hashlib
import hmac
import json
import logging
import re
import time
from urllib.parse import quote, urlencode

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from django.core import signing
from django.core.cache import cache
from django.utils.translation import gettext as _

from judge.utils.hosting import config

logger = logging.getLogger('judge.hosting.github')

API = 'https://api.github.com'
WEB = 'https://github.com'
TIMEOUT = (5, 15)
STATE_SALT = 'hosting-github-connect'
STATE_MAX_AGE = 3600
TOKEN_SECONDS = 50 * 60
REPOS_SECONDS = 60
DETECT_SECONDS = 60
MAX_PAGES = 10
FULL_NAME = re.compile(r'^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$')
BRANCH = re.compile(r'^[^\s~^:?*\[\\]{1,200}$')

# The same rules as the agent's own detection (hosting/agent/olymphost/detect.py).
FRONTEND = ('react', 'react-dom', 'vite', 'next', 'vue', 'svelte', '@sveltejs/kit', '@angular/core', 'preact',
            'solid-js', 'astro', 'parcel', 'react-scripts')
PY_FILES = ('requirements.txt', 'pyproject.toml', 'Pipfile', 'setup.py')
STATIC_DIRS = ('', 'public', 'dist', 'docs', 'site', 'build', 'www', 'html', 'src')


class GithubError(Exception):
    """GitHub refused or did not answer; the text can be shown to the user.

    `temporary` is True when trying again later may help (no answer, rate limits, errors of GitHub itself)."""

    def __init__(self, message, temporary=False):
        super().__init__(message)
        self.temporary = temporary


class NotInstalled(GithubError):
    """The user signed in, but the App is not installed on their own account yet."""


def _unavailable():
    return GithubError(_('GitHub не отвечает, попробуйте позже'), temporary=True)


def configured():
    """All the App's secrets are filled in."""
    return all(config.secret(name) for name in (
        config.GITHUB_APP_ID, config.GITHUB_APP_SLUG, config.GITHUB_CLIENT_ID, config.GITHUB_CLIENT_SECRET,
        config.GITHUB_WEBHOOK_SECRET, config.GITHUB_PRIVATE_KEY))


def _require_configured():
    if not configured():
        raise GithubError(_('Подключение GitHub ещё не настроено'))


# ---------------------------------------------------------------- HTTP

def _headers(token=None, scheme='Bearer', raw=False):
    headers = {
        'Accept': 'application/vnd.github.raw+json' if raw else 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'olymp.oshsu.kg',
    }
    if token:
        headers['Authorization'] = '%s %s' % (scheme, token)
    return headers


def _call(method, url, *, token=None, scheme='Bearer', raw=False, params=None, data=None, json_body=None,
          headers=None, not_found=None, ok=(200,)):
    """The answer of GitHub; GithubError for anything but the expected codes (`not_found` text for 404)."""
    try:
        response = requests.request(method, url, headers=headers or _headers(token, scheme, raw), params=params,
                                    data=data, json=json_body, timeout=TIMEOUT)
    except requests.RequestException as e:
        logger.warning('GitHub %s %s: %s', method, url, e)
        raise _unavailable()
    if response.status_code in ok:
        return response
    if response.status_code == 404 and not_found:
        raise GithubError(not_found)
    limited = response.status_code == 429 or (response.status_code == 403 and
                                              response.headers.get('X-RateLimit-Remaining') == '0')
    if limited:
        raise GithubError(_('GitHub временно ограничил запросы, попробуйте позже'), temporary=True)
    if response.status_code >= 500:
        raise _unavailable()
    logger.warning('GitHub %s %s: HTTP %d %s', method, url, response.status_code, response.text[:300])
    raise GithubError(_('GitHub отказал: %d') % response.status_code)


def _json(response):
    try:
        return response.json()
    except ValueError:
        raise _unavailable()


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def app_jwt(now=None):
    """The App's own token (RS256, valid for nine minutes) for /app/... calls."""
    _require_configured()
    now = int(time.time() if now is None else now)
    header = _b64(json.dumps({'alg': 'RS256', 'typ': 'JWT'}, separators=(',', ':')).encode())
    payload = _b64(json.dumps({'iat': now - 60, 'exp': now + 540, 'iss': config.secret(config.GITHUB_APP_ID)},
                              separators=(',', ':')).encode())
    try:
        key = serialization.load_pem_private_key(config.secret(config.GITHUB_PRIVATE_KEY).encode(), password=None)
        signature = key.sign(('%s.%s' % (header, payload)).encode(), padding.PKCS1v15(), hashes.SHA256())
    except (ValueError, TypeError, AttributeError):
        raise GithubError(_('Неверный закрытый ключ приложения GitHub'))
    return '%s.%s.%s' % (header, payload, _b64(signature))


def check_app():
    """(ok, text) about the App's keys: GitHub answers for the App id with this private key, its slug, rights and
    events are the ones the platform needs."""
    if not configured():
        return False, _('Заданы не все ключи приложения GitHub')
    try:
        app = _json(_call('GET', API + '/app', token=app_jwt()))
    except GithubError as e:
        return False, str(e)
    problems = []
    slug = config.secret(config.GITHUB_APP_SLUG)
    if app.get('slug') and app.get('slug') != slug:
        problems.append(_('адрес приложения %s, а в настройках %s') % (app.get('slug'), slug))
    if app.get('client_id') and app.get('client_id') != config.secret(config.GITHUB_CLIENT_ID):
        problems.append(_('Client ID не совпадает'))
    rights = app.get('permissions') or {}
    if rights.get('contents') not in ('read', 'write'):
        problems.append(_('нет права Contents: Read'))
    if 'push' not in (app.get('events') or []):
        problems.append(_('нет события Push'))
    text = _('Приложение «%(name)s»: ключ подходит, установок %(count)s') % {
        'name': app.get('name') or slug, 'count': app.get('installations_count', 0)}
    if problems:
        return False, '%s; %s' % (text, '; '.join(str(p) for p in problems))
    return True, text


def installation_token(installation_id):
    """A token for cloning and reading (valid for an hour), from the App's private key; cached for 50 minutes."""
    if not installation_id:
        raise GithubError(_('GitHub не подключён'))
    key = 'hosting:gh:token:%d' % int(installation_id)
    token = cache.get(key)
    if token:
        return token
    response = _call('POST', '%s/app/installations/%d/access_tokens' % (API, int(installation_id)),
                     token=app_jwt(), ok=(201,),
                     not_found=_('Приложение GitHub удалено из аккаунта, подключите GitHub ещё раз'))
    token = _json(response).get('token') or ''
    if not token:
        raise _unavailable()
    cache.set(key, token, TOKEN_SECONDS)
    return token


def forget_token(installation_id):
    if installation_id:
        cache.delete('hosting:gh:token:%d' % int(installation_id))


def clone_url(account, full_name):
    """The address the agent clones from, with a fresh installation token in it."""
    return 'https://x-access-token:%s@github.com/%s.git' % (installation_token(_installation(account)), full_name)


def _installation(account):
    if account is None or not account.installation_id:
        raise GithubError(_('GitHub не подключён'))
    return account.installation_id


def _get(account, path, **kwargs):
    return _call('GET', API + path, token=installation_token(_installation(account)), **kwargs)


# ---------------------------------------------------------------- connecting an account

def make_state(user_id, now=None):
    return signing.dumps({'u': int(user_id), 't': int(time.time() if now is None else now)}, salt=STATE_SALT)


def connect_url(request):
    """Where the button «Подключить GitHub» leads: GitHub's sign-in for the App first (the user comes back to the
    callback whatever the App's settings are); a user without the App installed is sent on to install_url."""
    return authorize_url(make_state(request.user.id))


def install_url(state):
    """The App's installation page; GitHub comes back to the callback when the App asks for authorization during
    installation or has the callback as its Setup URL."""
    _require_configured()
    return '%s/apps/%s/installations/new?state=%s' % (
        WEB, quote(config.secret(config.GITHUB_APP_SLUG)), quote(state))


def authorize_url(state):
    """GitHub's sign-in page for the App: used when the App is already installed and GitHub sent no code."""
    _require_configured()
    return '%s/login/oauth/authorize?%s' % (WEB, urlencode({
        'client_id': config.secret(config.GITHUB_CLIENT_ID), 'state': state}))


def check_state(request):
    """The state of the callback was made by connect_url for this very user, not long ago."""
    try:
        data = signing.loads(request.GET.get('state') or '', salt=STATE_SALT, max_age=STATE_MAX_AGE)
    except signing.BadSignature:
        raise GithubError(_('Ссылка устарела, подключите GitHub ещё раз'))
    if not isinstance(data, dict) or data.get('u') != request.user.id:
        raise GithubError(_('Ссылка устарела, подключите GitHub ещё раз'))


def _user_token(code):
    response = _call('POST', WEB + '/login/oauth/access_token', headers={
        'Accept': 'application/json', 'User-Agent': 'olymp.oshsu.kg'}, data={
        'client_id': config.secret(config.GITHUB_CLIENT_ID),
        'client_secret': config.secret(config.GITHUB_CLIENT_SECRET), 'code': code})
    token = _json(response).get('access_token') or ''
    if not token:
        raise GithubError(_('GitHub не подтвердил вход, попробуйте ещё раз'))
    return token


def _revoke_user_token(token):
    """The user's token is not needed after the check: GitHub forgets it too."""
    try:
        requests.delete('%s/applications/%s/token' % (API, config.secret(config.GITHUB_CLIENT_ID)),
                        auth=(config.secret(config.GITHUB_CLIENT_ID), config.secret(config.GITHUB_CLIENT_SECRET)),
                        json={'access_token': token}, headers=_headers(), timeout=TIMEOUT)
    except requests.RequestException:
        pass


def _own_installation(token, user_id, wanted=None):
    """The installation of the App on the user's own account (organizations are refused)."""
    found, other = None, False
    for page in range(1, MAX_PAGES + 1):
        data = _json(_call('GET', API + '/user/installations', token=token,
                           params={'per_page': 100, 'page': page}))
        items = data.get('installations') or []
        for item in items:
            account = item.get('account') or {}
            if account.get('id') == user_id and account.get('type', 'User') == 'User':
                if found is None or item.get('id') == wanted:
                    found = item
            else:
                other = True
        if len(items) < 100:
            break
    if found is None:
        if other:
            raise GithubError(_('Установите приложение на свой аккаунт GitHub, а не на организацию'))
        raise NotInstalled(_('Приложение не установлено на ваш аккаунт GitHub'))
    return found


def finish(request):
    """The callback: checks state, the OAuth code and the installation; creates or updates GithubAccount.
    Returns the account or raises GithubError."""
    from judge.models import GithubAccount
    _require_configured()
    check_state(request)
    code = (request.GET.get('code') or '').strip()
    if not code:
        raise GithubError(_('GitHub не подтвердил вход, попробуйте ещё раз'))
    token = _user_token(code)
    try:
        user = _json(_call('GET', API + '/user', token=token))
        user_id, login = user.get('id'), user.get('login') or ''
        if not isinstance(user_id, int) or not login:
            raise _unavailable()
        wanted = request.GET.get('installation_id')
        wanted = int(wanted) if wanted and wanted.isdigit() else None
        installation = _own_installation(token, user_id, wanted)
    finally:
        _revoke_user_token(token)
    profile = request.user.profile
    if GithubAccount.objects.filter(github_id=user_id).exclude(profile=profile).exists():
        raise GithubError(_('Этот аккаунт GitHub уже подключён к другому пользователю'))
    account, _created = GithubAccount.objects.update_or_create(profile=profile, defaults={
        'github_id': user_id, 'login': login[:100], 'installation_id': installation['id']})
    forget_account(account)
    return account


def disconnect(profile):
    """Forgets the user's GitHub account; projects stay, their next builds wait for GitHub again."""
    from judge.models import GithubAccount
    for account in GithubAccount.objects.filter(profile=profile):
        forget_account(account)
        account.delete()


def forget_account(account):
    cache.delete('hosting:gh:repos:%d' % account.id)
    forget_token(account.installation_id)


# ---------------------------------------------------------------- repositories

def _repo(item):
    return {'id': item.get('id'), 'full_name': item.get('full_name') or '', 'name': item.get('name') or '',
            'private': bool(item.get('private')), 'default_branch': item.get('default_branch') or 'main',
            'pushed_at': item.get('pushed_at') or ''}


def _own(account, item):
    return (item.get('owner') or {}).get('id') == account.github_id and not item.get('fork')


def repos(account, query=''):
    """[{"id", "full_name", "name", "private", "default_branch", "pushed_at"}] of the account's own repositories
    (no forks, no other owners) the App can read, filtered by `query`, newest pushes first."""
    key = 'hosting:gh:repos:%d' % account.id
    found = cache.get(key)
    if found is None:
        found = []
        for page in range(1, MAX_PAGES + 1):
            data = _json(_get(account, '/installation/repositories', params={'per_page': 100, 'page': page},
                              not_found=_('Приложение GitHub удалено из аккаунта, подключите GitHub ещё раз')))
            items = data.get('repositories') or []
            found += [_repo(item) for item in items if _own(account, item)]
            if len(items) < 100:
                break
        found.sort(key=lambda r: r['pushed_at'], reverse=True)
        cache.set(key, found, REPOS_SECONDS)
    query = (query or '').strip().lower()
    if query:
        found = [r for r in found if query in r['full_name'].lower()]
    return found


def check_repo(account, full_name, repo_id=None):
    """The repository dict as in repos(), or GithubError: not found, not the account's own, a fork.

    Always asks GitHub (no cache); with `repo_id` the repository is found by its number, so a renamed one is
    still the same project."""
    gone = _('Репозиторий не найден или приложению не дан доступ к нему')
    if repo_id:
        item = _json(_get(account, '/repositories/%d' % int(repo_id), not_found=gone))
    else:
        if not FULL_NAME.match(full_name or ''):
            raise GithubError(gone)
        item = _json(_get(account, '/repos/%s' % full_name, not_found=gone))
    if (item.get('owner') or {}).get('id') != account.github_id:
        raise GithubError(_('Можно только свои репозитории'))
    if item.get('fork'):
        raise GithubError(_('Форки не принимаются'))
    return _repo(item)


def branches(account, full_name):
    """Names of the repository's branches, the default one first."""
    repo = check_repo(account, full_name)
    key = 'hosting:gh:branches:%d' % repo['id']
    names = cache.get(key)
    if names is None:
        names = []
        for page in range(1, MAX_PAGES + 1):
            items = _json(_get(account, '/repos/%s/branches' % repo['full_name'],
                               params={'per_page': 100, 'page': page}))
            names += [item.get('name') for item in items if item.get('name')]
            if len(items) < 100:
                break
        cache.set(key, names, REPOS_SECONDS)
    default = repo['default_branch']
    return ([default] if default in names else []) + sorted(n for n in names if n != default)


def head(account, full_name, branch):
    """(sha, message) of the branch's last commit; message is the first line."""
    if not BRANCH.match(branch or '') or '..' in branch:
        raise GithubError(_('Ветка не найдена'))
    item = _json(_get(account, '/repos/%s/commits/%s' % (full_name, quote(branch, safe='')),
                      not_found=_('Ветка не найдена'), ok=(200,)))
    sha = item.get('sha') or ''
    message = ((item.get('commit') or {}).get('message') or '').strip().split('\n')[0]
    return sha, message[:300]


# ---------------------------------------------------------------- the stack, as the agent guesses it

def clean_dir(root_dir):
    """A folder inside the repository: no leading or trailing slashes, no '..'."""
    root = (root_dir or '').strip().strip('/')
    parts = [p for p in root.split('/') if p]
    if any(p in ('.', '..') or p.startswith('.git') for p in parts) or len(root) > 200:
        raise GithubError(_('Неверная папка в репозитории'))
    return '/'.join(parts)


class _Tree:
    """Files of one revision read through the contents API, each folder and file at most once."""

    def __init__(self, account, full_name, branch, root):
        self.account, self.full_name, self.branch, self.root = account, full_name, branch, root
        self.listings, self.files = {}, {}

    def _path(self, sub):
        return '/'.join(p for p in (self.root, sub) if p)

    def names(self, sub=''):
        if sub not in self.listings:
            path = self._path(sub)
            try:
                items = _json(_get(self.account, '/repos/%s/contents/%s' % (self.full_name, quote(path)),
                                   params={'ref': self.branch}, not_found='-'))
            except GithubError as e:
                if e.temporary:
                    raise
                items = []
            self.listings[sub] = {item.get('name'): item.get('type') for item in items} \
                if isinstance(items, list) else {}
        return self.listings[sub]

    def is_file(self, name, sub=''):
        return self.names(sub).get(name) == 'file'

    def is_dir(self, name):
        return self.names().get(name) == 'dir'

    def read(self, name):
        if name not in self.files:
            text = ''
            if self.is_file(name):
                try:
                    response = _get(self.account, '/repos/%s/contents/%s' % (self.full_name,
                                                                             quote(self._path(name))),
                                    params={'ref': self.branch}, raw=True, not_found='-')
                    text = response.content[:512 * 1024].decode('utf-8', errors='replace')
                except GithubError as e:
                    if e.temporary:
                        raise
            self.files[name] = text
        return self.files[name]


def _mentions(text, name):
    return re.search(r'(^|[^a-z0-9_-])%s([^a-z0-9_-]|$)' % re.escape(name), text, re.M) is not None


def _package(tree):
    try:
        data = json.loads(tree.read('package.json') or '{}')
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


NODE_SERVERS = ('express', 'fastify', 'koa', '@nestjs/core', '@hapi/hapi', 'hapi', 'socket.io', 'nuxt',
                '@remix-run/serve', 'restify', 'polka', 'hono', 'json-server')


def guess(tree):
    """HostedProject stack key for a tree, 'auto' when nothing fits (the agent will say why)."""
    if tree.is_file('Dockerfile'):
        return 'docker'
    if tree.is_file('manage.py'):
        return 'django'
    pkg = _package(tree)
    scripts = pkg.get('scripts') if isinstance(pkg.get('scripts'), dict) else {}
    if pkg:
        deps = {}
        for key in ('dependencies', 'devDependencies'):
            if isinstance(pkg.get(key), dict):
                deps.update(pkg[key])
        if 'next' in deps or any(name in deps for name in NODE_SERVERS) or \
                ('start' in scripts and 'build' not in scripts):
            return 'node'
        if 'build' in scripts and any(name in deps for name in FRONTEND):
            return 'react'
    reqs = '\n'.join(tree.read(n).lower() for n in PY_FILES)
    if reqs.strip():
        if _mentions(reqs, 'fastapi'):
            return 'fastapi'
        if _mentions(reqs, 'flask'):
            return 'flask'
        if _mentions(reqs, 'django'):
            return 'django'
    if tree.is_file('composer.json') or any(n.endswith('.php') for n in tree.names()) or \
            (tree.is_dir('public') and any(n.endswith('.php') for n in tree.names('public'))):
        return 'php'
    for sub in STATIC_DIRS:
        if (sub == '' or tree.is_dir(sub)) and tree.is_file('index.html', sub):
            return 'static'
    if pkg and 'build' in scripts:
        return 'react'
    return 'auto'


def detect(account, full_name, branch, root_dir=''):
    """The stack guessed from the files at the top of the repository (HostedProject.STACKS key; 'auto' when
    nothing fits). The same rules as the agent's detection on the VM."""
    root = clean_dir(root_dir)
    key = 'hosting:gh:detect:%s' % hashlib.sha256(('%d|%s|%s|%s' % (
        account.id, full_name, branch, root)).encode()).hexdigest()[:32]
    found = cache.get(key)
    if found is None:
        found = guess(_Tree(account, full_name, branch, root))
        cache.set(key, found, DETECT_SECONDS)
    return found


# ---------------------------------------------------------------- webhooks

def verify_webhook(body, signature):
    """X-Hub-Signature-256 of the body matches the webhook secret."""
    secret = config.secret(config.GITHUB_WEBHOOK_SECRET)
    if not secret or not signature or not signature.startswith('sha256='):
        return False
    expected = 'sha256=' + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
