"""The Dockerfile of a project: generated from hosting/templates/<stack> or the project's own one (stack docker)."""
import json
import logging
import os
import platform
import shutil
import time
import urllib.request

from . import detect

log = logging.getLogger('olymphost.templates')

PB_RELEASES = 'https://api.github.com/repos/pocketbase/pocketbase/releases/latest'
_pocketbase = {'version': '', 'at': 0}


def arch():
    machine = platform.machine().lower()
    return {'x86_64': 'amd64', 'amd64': 'amd64', 'aarch64': 'arm64', 'arm64': 'arm64'}.get(machine, 'amd64')


def pocketbase_version(fallback=''):
    """The newest PocketBase release, looked up at most every six hours."""
    if _pocketbase['version'] and time.time() - _pocketbase['at'] < 6 * 3600:
        return _pocketbase['version']
    try:
        request = urllib.request.Request(PB_RELEASES, headers={'Accept': 'application/vnd.github+json',
                                                               'User-Agent': 'olymphost'})
        with urllib.request.urlopen(request, timeout=20) as response:
            tag = json.loads(response.read().decode()).get('tag_name') or ''
        version = tag.lstrip('v')
        if version and all(part.isdigit() for part in version.split('.')):
            _pocketbase.update(version=version, at=time.time())
            return version
    except (OSError, ValueError) as e:
        log.warning('PocketBase release not found: %s', e)
    if fallback:
        return fallback
    raise detect.DetectError('the newest PocketBase release could not be found, try again later')


class Generated:
    def __init__(self, stack, dockerfile, support, port=8080, args=None, info=''):
        self.stack = stack
        self.dockerfile = dockerfile        # path of the Dockerfile to build with
        self.support = support              # folder of the named build context "olymphost" (or None)
        self.port = port
        self.args = args or {}              # build arguments (public variables of frontends)
        self.info = info                    # one line for the build log


def _read(templates, stack, name):
    with open(os.path.join(templates, stack, name)) as f:
        return f.read()


def _fill(text, marks):
    for key, value in marks.items():
        text = text.replace('{{%s}}' % key, value)
    return text


def _python_marks(root, support, sub=''):
    install = detect.python_install(root, sub)
    if install == 'pip install -r /olymphost/requirements.txt':
        with open(os.path.join(support, 'requirements.txt'), 'w') as f:
            f.write('\n'.join(detect.pyproject_dependencies(root)) + '\n')
        copy = 'COPY --from=olymphost requirements.txt /olymphost/requirements.txt'
    elif install.startswith('pip install -r') and detect.utf16(os.path.join(root, install.split()[-1])):
        # Saved by Windows PowerShell in UTF-16: pip gets a UTF-8 copy.
        with open(os.path.join(root, install.split()[-1]), 'rb') as f:
            text = detect.decode(f.read())
        with open(os.path.join(support, 'requirements.txt'), 'w') as f:
            f.write(text.replace('\r\n', '\n'))
        install = 'pip install -r /olymphost/requirements.txt'
        copy = 'COPY --from=olymphost requirements.txt /olymphost/requirements.txt'
        return {'INSTALL': install, 'COPY_DEPS': copy, 'NOTE': 'requirements.txt is UTF-16, read as UTF-8'}
    elif install.startswith('pip install -r'):
        rel = install.split()[-1]
        copy = 'COPY %s ./%s' % (rel, rel) if '/' in rel else 'COPY requirements.txt ./'
        if rel.startswith('requirements/'):
            copy = 'COPY requirements/ ./requirements/'
    elif install.startswith('pip install pipenv'):
        copy = 'COPY Pipfile* ./'
    elif install == 'true':
        copy = ''
    else:
        copy = 'COPY . .'
    return {'INSTALL': install, 'COPY_DEPS': copy}


def generate(stack, root, env, templates, support, extra_ca='', pocketbase_fallback=''):
    """Writes the Dockerfile and the files it copies into `support` and tells how to build `root`."""
    if stack == 'docker':
        if not os.path.isfile(os.path.join(root, 'Dockerfile')):
            raise detect.DetectError('Dockerfile not found')
        port = detect.dockerfile_port(root)
        return Generated('docker', os.path.join(root, 'Dockerfile'), None, port, info='own Dockerfile')
    if stack not in detect.STACKS:
        raise detect.DetectError('unknown stack %s' % stack)
    if os.path.isdir(support):
        shutil.rmtree(support)
    os.makedirs(support)
    marks = {'CA': ''}
    if extra_ca:
        marks['CA'] = _read(templates, 'common', 'ca.part').strip()
        _write_ca(extra_ca, os.path.join(support, 'ca.pem'))
    args, info = {}, ''
    sqlite, dirs = [], []
    if stack in ('react', 'node'):
        locks = [n for n in ('package-lock.json', 'npm-shrinkwrap.json', 'yarn.lock', 'pnpm-lock.yaml', 'bun.lockb',
                             'bun.lock', '.npmrc') if os.path.isfile(os.path.join(root, n))]
        marks['DEPS'] = ' '.join(['package.json'] + locks)
    if stack == 'node':
        args = detect.frontend_env(env)
        scripts = detect.package_json(root).get('scripts') or {}
        start = detect.node_start(root)
        port = detect.node_port(root)
        marks.update(INSTALL=detect.node_install(root),
                     BUILD=detect.node_build(root) if isinstance(scripts, dict) and scripts.get('build') else 'true',
                     ARGS='\n'.join('ARG %s' % k for k in sorted(args)), START=start, PORT=str(port))
        sqlite = detect.sqlite_paths(root)
        info = 'start: %s, port %d' % (start, port)
    elif stack == 'react':
        args = detect.frontend_env(env)
        marks.update(INSTALL=detect.node_install(root), BUILD=detect.node_build(root),
                     ARGS='\n'.join('ARG %s' % k for k in sorted(args)), NODE_OPTIONS=_legacy_openssl(root))
    elif stack == 'static':
        sub = detect.static_root(root)
        if sub is None:
            raise detect.DetectError('index.html not found')
        marks['ROOT'] = (sub + '/') if sub else '.'
        info = 'site folder: %s' % (sub or '/')
    elif stack == 'django':
        sub = detect.manage_dir(root)
        if sub is None:
            raise detect.DetectError('manage.py not found')
        app = os.path.join(root, sub) if sub else root
        marks.update(_python_marks(root, support, sub), SETTINGS=detect.django_settings(app), APP_DIR=sub)
        if os.path.isfile(os.path.join(app, 'db.sqlite3')):
            sqlite = [os.path.join(sub, 'db.sqlite3') if sub else 'db.sqlite3']
        info = 'settings: %s' % marks['SETTINGS'] + (', folder: %s' % sub if sub else '')
    elif stack in ('flask', 'fastapi'):
        target = detect.app_target(root, 'Flask' if stack == 'flask' else 'FastAPI')
        marks.update(_python_marks(root, support), TARGET=target)
        sqlite = detect.sqlite_paths(root)
        info = 'application: %s' % target
    elif stack == 'php':
        sub = detect.php_root(root)
        marks['ROOT'] = '/' + sub if sub else ''
        sqlite = detect.sqlite_paths(root, sub, '/var/www/html/')
        dirs = list(detect.PHP_DIRS)
        info = 'document root: /%s' % sub
    elif stack == 'pocketbase':
        version = pocketbase_version(pocketbase_fallback)
        copies = ['COPY %s /pb/%s' % (d, d) for d in ('pb_public', 'pb_hooks', 'pb_migrations')
                  if os.path.isdir(os.path.join(root, d))]
        marks.update(PB_VERSION=version, ARCH=arch(), COPY_PB='\n'.join(copies))
        info = 'PocketBase %s' % version
    if stack in ('django', 'flask', 'fastapi', 'php', 'node'):
        shutil.copy(os.path.join(templates, 'common', 'link.sh'), os.path.join(support, 'link.sh'))
        os.chmod(os.path.join(support, 'link.sh'), 0o755)
        with open(os.path.join(support, 'sqlite.list'), 'w') as f:
            f.write(''.join(rel + '\n' for rel in sqlite))
        with open(os.path.join(support, 'dirs.list'), 'w') as f:
            f.write(''.join(rel + '\n' for rel in dirs))
        if sqlite:
            info = (info + ', ' if info else '') + 'sqlite: %s' % ', '.join(sqlite)
    note = marks.pop('NOTE', '')
    if note:
        info = (info + ', ' if info else '') + note
    folder = os.path.join(templates, stack)
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        text = _fill(_read(templates, stack, name), marks)
        target = os.path.join(support, 'Dockerfile' if name == 'Dockerfile' else name)
        with open(target, 'w') as f:
            f.write(text)
        if name.endswith('.sh'):
            os.chmod(target, 0o755)
    dockerfile = os.path.join(os.path.dirname(support.rstrip('/')), 'Dockerfile.olymphost')
    os.replace(os.path.join(support, 'Dockerfile'), dockerfile)
    return Generated(stack, dockerfile, support, int(marks.get('PORT') or 8080), args, info)


def _legacy_openssl(root):
    """react-scripts before 5 and webpack 4 need the old OpenSSL hashes on Node 17+."""
    deps = detect._deps(detect.package_json(root))
    old = False
    for name, first in (('react-scripts', 5), ('webpack', 5)):
        version = str(deps.get(name, '')).lstrip('^~>=v ')
        if version[:1].isdigit() and int(version.split('.')[0]) < first:
            old = True
    return 'ENV NODE_OPTIONS=--openssl-legacy-provider' if old else ''


def _write_ca(extra, target):
    """The system bundle with the extra certificates, so that both keep working inside the build."""
    parts = []
    for path in ('/etc/ssl/certs/ca-certificates.crt', '/etc/ssl/cert.pem'):
        if os.path.isfile(path):
            with open(path) as f:
                parts.append(f.read().strip())
            break
    with open(extra) as f:
        parts.append(f.read().strip())
    with open(target, 'w') as f:
        f.write('\n'.join(parts) + '\n')
