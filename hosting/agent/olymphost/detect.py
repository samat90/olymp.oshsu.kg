"""What a repository is: the stack when the user chose "auto", and the details the templates need."""
import json
import os
import re

STACKS = ('react', 'django', 'flask', 'fastapi', 'php', 'static', 'node', 'docker', 'pocketbase')
FRONTEND = ('react', 'react-dom', 'vite', 'next', 'vue', 'svelte', '@sveltejs/kit', '@angular/core', 'preact',
            'solid-js', 'astro', 'parcel', 'react-scripts')
PY_FILES = ('requirements.txt', 'pyproject.toml', 'Pipfile', 'setup.py')
SKIP_DIRS = {'.git', 'node_modules', 'venv', '.venv', 'env', '__pycache__', 'vendor', 'site-packages', 'dist',
             'build', '.tox', 'migrations', 'static', 'staticfiles', 'tests', 'test'}


class DetectError(Exception):
    pass


def decode(data):
    """Text of a file in UTF-8, or in UTF-16 as Windows PowerShell writes `pip freeze > requirements.txt`."""
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16', errors='replace')
    if data.startswith(b'\xef\xbb\xbf'):
        return data[3:].decode('utf-8', errors='replace')
    if len(data) >= 4 and data.count(b'\x00') * 3 > len(data):
        return data.decode('utf-16-le' if data[1:2] == b'\x00' else 'utf-16-be', errors='replace')
    return data.decode('utf-8', errors='replace')


def utf16(path):
    """True when the file is UTF-16, which pip and the like may not read."""
    try:
        with open(path, 'rb') as f:
            head = f.read(4096)
    except OSError:
        return False
    return head.startswith((b'\xff\xfe', b'\xfe\xff')) or (len(head) >= 4 and head.count(b'\x00') * 3 > len(head))


def _read(path, limit=512 * 1024):
    try:
        with open(path, 'rb') as f:
            return decode(f.read(limit))
    except OSError:
        return ''


def _exists(root, *names):
    return any(os.path.isfile(os.path.join(root, n)) for n in names)


def package_json(root):
    try:
        data = json.loads(_read(os.path.join(root, 'package.json')) or '{}')
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _deps(pkg):
    deps = {}
    for key in ('dependencies', 'devDependencies'):
        if isinstance(pkg.get(key), dict):
            deps.update(pkg[key])
    return deps


def python_requirements(root):
    """Lower-case text of every dependency file, to look for frameworks in."""
    return '\n'.join(_read(os.path.join(root, n)).lower() for n in PY_FILES)


def _mentions(text, name):
    return re.search(r'(^|[^a-z0-9_-])%s([^a-z0-9_-]|$)' % re.escape(name), text, re.M) is not None


PG_DRIVERS = {'py': ('psycopg2', 'psycopg2-binary', 'psycopg', 'psycopg-binary', 'asyncpg', 'pg8000'),
              'node': ('pg', 'postgres', 'pg-promise', '@neondatabase/serverless'),
              'go': ('github.com/lib/pq', 'github.com/jackc/pgx')}
MY_DRIVERS = {'py': ('pymysql', 'mysqlclient', 'mysql-connector-python', 'aiomysql'),
              'node': ('mysql', 'mysql2'),
              'go': ('github.com/go-sql-driver/mysql',)}


def db_drivers(root, stack=''):
    """The servers the project can talk to: a subset of ('mysql', 'postgres'). DATABASE_URL is given only for these,
    so an app without a driver keeps its own SQLite. Our Django template brings the PostgreSQL driver (unless their
    db.sqlite3 is in the repository: its data stays), PHP has the MySQL one."""
    reqs = python_requirements(root)
    deps = _deps(package_json(root))
    gomod = _read(os.path.join(root, 'go.mod'))
    prisma = _read(os.path.join(root, 'prisma', 'schema.prisma')).lower()
    found = set()
    for engine, names in (('postgres', PG_DRIVERS), ('mysql', MY_DRIVERS)):
        if any(_mentions(reqs, n) for n in names['py']) or any(n in deps for n in names['node']) or \
                any(n in gomod for n in names['go']):
            found.add(engine)
    if '@prisma/client' in deps or 'prisma' in deps:
        if re.search(r'provider\s*=\s*"postgres(ql)?"', prisma):
            found.add('postgres')
        if re.search(r'provider\s*=\s*"mysql"', prisma):
            found.add('mysql')
    if stack == 'django':
        sub = manage_dir(root) or ''
        if not os.path.isfile(os.path.join(root, sub, 'db.sqlite3')):
            found.add('postgres')
    if stack == 'php':
        found.add('mysql')
    return sorted(found)


SERVERS = ('express', 'fastify', 'koa', '@nestjs/core', '@hapi/hapi', 'hapi', 'socket.io', 'next', 'nuxt',
           '@remix-run/serve', 'restify', 'polka', 'hono', 'json-server')
NODE_ENTRIES = ('server.js', 'index.js', 'app.js', 'main.js', 'server.mjs', 'index.mjs', 'app.mjs', 'src/server.js',
                'src/index.js', 'src/app.js', 'src/main.js')
PY_IMPORT = re.compile(r'^\s*(?:from|import)\s+(fastapi|flask|django)\b', re.M)


def manage_dir(root):
    """The folder of manage.py ('' = the root), looked for two levels down; None without one."""
    if _exists(root, 'manage.py'):
        return ''
    found = []
    for path in _python_files(root, depth=2):
        if os.path.basename(path) == 'manage.py' and 'execute_from_command_line' in _read(path):
            found.append(os.path.relpath(os.path.dirname(path), root))
    found.sort(key=lambda rel: (rel.count(os.sep), rel))
    return found[0] if found else None


def _imported_framework(root):
    """fastapi, flask or django imported by the code itself (no dependency file names them)."""
    seen = set()
    for path in _ranked(root):
        seen.update(PY_IMPORT.findall(_read(path, 64 * 1024)))
    for name in ('fastapi', 'flask', 'django'):
        if name in seen:
            return name
    return ''


def node_server(root, pkg=None):
    """True when package.json describes a server rather than a site that is only built."""
    pkg = package_json(root) if pkg is None else pkg
    if not pkg:
        return False
    deps = _deps(pkg)
    scripts = pkg.get('scripts') if isinstance(pkg.get('scripts'), dict) else {}
    if 'next' in deps:
        config = ''.join(_read(os.path.join(root, n)) for n in ('next.config.js', 'next.config.mjs', 'next.config.ts'))
        return not re.search(r'''output\s*:\s*['"]export['"]''', config)
    if any(name in deps for name in SERVERS):
        return True
    return 'start' in scripts and 'build' not in scripts


def stack(root):
    """The stack of a checked-out repository, or DetectError with a reason the user understands."""
    if _exists(root, 'Dockerfile'):
        return 'docker'
    if _exists(root, 'manage.py'):
        return 'django'
    pkg = package_json(root)
    if pkg:
        deps = _deps(pkg)
        scripts = pkg.get('scripts') if isinstance(pkg.get('scripts'), dict) else {}
        if node_server(root, pkg):
            return 'node'
        if 'build' in scripts and any(name in deps for name in FRONTEND):
            return 'react'
    reqs = python_requirements(root)
    if reqs.strip():
        if _mentions(reqs, 'fastapi'):
            return 'fastapi'
        if _mentions(reqs, 'flask'):
            return 'flask'
        if _mentions(reqs, 'django') and manage_dir(root) is not None:
            return 'django'
    if manage_dir(root) is not None:
        return 'django'
    if not pkg:
        framework = _imported_framework(root)
        if framework == 'django' and manage_dir(root) is None:
            framework = ''
        if framework:
            return framework
    if _exists(root, 'composer.json') or any(n.endswith('.php') for n in _listdir(root)) or \
            any(n.endswith('.php') for n in _listdir(os.path.join(root, 'public'))):
        return 'php'
    if static_root(root) is not None:
        return 'static'
    if pkg and 'build' in (pkg.get('scripts') or {}):
        return 'react'
    if pkg and node_entry(root, pkg):
        return 'node'
    raise DetectError('stack not recognised: add a Dockerfile or choose the stack')


def node_entry(root, pkg=None):
    """The file `node` starts when package.json has no start script."""
    pkg = package_json(root) if pkg is None else pkg
    main = pkg.get('main') if isinstance(pkg.get('main'), str) else ''
    for name in ([main] if main else []) + list(NODE_ENTRIES):
        name = name.lstrip('./')
        if name and '..' not in name.split('/') and os.path.isfile(os.path.join(root, name)):
            return name
    return ''


def node_start(root):
    pkg = package_json(root)
    scripts = pkg.get('scripts') if isinstance(pkg.get('scripts'), dict) else {}
    if scripts.get('start'):
        if _exists(root, 'pnpm-lock.yaml'):
            return 'pnpm start'
        if _exists(root, 'yarn.lock'):
            return 'yarn start'
        return 'npm start'
    entry = node_entry(root, pkg)
    if entry:
        return 'node %s' % entry
    raise DetectError('start command not found: add "start" to the scripts of package.json')


def node_port(root):
    """8080 when the server reads PORT, else the one number it listens on."""
    texts = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith('.'))
        if rel != '.' and rel.count(os.sep) >= 2:
            dirnames[:] = []
        for name in filenames:
            if name.endswith(('.js', '.mjs', '.cjs', '.ts')):
                texts.append(_read(os.path.join(dirpath, name), 256 * 1024))
    text = '\n'.join(texts)
    if 'process.env.PORT' in text or "process.env['PORT']" in text or 'env.PORT' in text:
        return 8080
    ports = set(re.findall(r'\.listen\(\s*(\d{2,5})\b', text))
    ports |= set(re.findall(r'\b(?:const|let|var)\s+(?:PORT|port)\s*=\s*(\d{2,5})\b', text))
    numbers = sorted({int(n) for n in ports if 0 < int(n) < 65536})
    return numbers[0] if len(numbers) == 1 else 8080


SQLITE_EXT = ('.db', '.sqlite', '.sqlite3')
# A quoted file name ending in .db/.sqlite/.sqlite3, also as SQLAlchemy's "sqlite:///" and PDO's "sqlite:" URLs.
SQLITE_REF = re.compile(r"""['"](?:sqlite:(?:///)?)?(\.?/?[\w\-./]+\.(?:db|sqlite3?))['"]""")
# PHP's paths from the file's own folder: __DIR__ . '/x.db', dirname(__FILE__) . '/x.db', dirname(__DIR__) . '/x.db'.
PHP_DIR_REF = re.compile(r"""(__DIR__|dirname\(\s*__FILE__\s*\)|dirname\(\s*__DIR__\s*\))\s*\.\s*['"]"""
                         r"""(/[\w\-./]+\.(?:db|sqlite3?))['"]""")
# Folders a PHP app writes files into, kept in the volume as a whole (only data/ of Python apps is the volume itself).
PHP_DIRS = ('data', 'storage', 'uploads', 'upload')


def sqlite_paths(root, cwd='', base='/app/'):
    """SQLite files of the app relative to the repository: committed ones and the names its code opens (relative
    paths count from `cwd`, the folder the app runs in, and for PHP also from the file's own folder; absolute ones
    under `base`, the repository's place in the image). The start script links them into the volume."""
    found = set()
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        here = '' if rel == '.' else rel
        level = 0 if rel == '.' else rel.count(os.sep) + 1
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith('.'))
        if level >= 2:
            dirnames[:] = []
        for name in filenames:
            path = os.path.join(dirpath, name)
            if name.endswith(SQLITE_EXT):
                found.add(os.path.relpath(path, root))
                continue
            if not name.endswith(('.py', '.js', '.mjs', '.cjs', '.ts', '.php')):
                continue
            text = _read(path, 256 * 1024)
            php = name.endswith('.php')
            if php:
                for where, ref in PHP_DIR_REF.findall(text):
                    folder = os.path.join(here, '..') if where.startswith('dirname(') and '__DIR__' in where \
                        else here
                    found.add(os.path.normpath(os.path.join(folder, ref.lstrip('/'))))
                text = PHP_DIR_REF.sub('', text)
            for ref in SQLITE_REF.findall(text):
                if ref.startswith('/'):
                    if not ref.startswith(base):
                        continue
                    found.add(ref[len(base):])
                    continue
                # A name the code opens counts where its folder is in the repository, so no stray folders appear.
                for start in ([cwd, here] if php and here != cwd else [cwd]):
                    rel = os.path.normpath(os.path.join(start, ref))
                    if os.path.isdir(os.path.join(root, os.path.dirname(rel))):
                        found.add(rel)
    clean = []
    for rel in sorted(found):
        rel = os.path.normpath(rel).replace(os.sep, '/')
        parts = rel.split('/')
        if rel.startswith(('/', '.')) or '..' in parts or len(parts) > 4 or parts[0] in ('data', 'instance'):
            continue
        if base != '/app/' and parts[0] in PHP_DIRS:
            continue
        if not re.match(r'^[\w\-./]+$', rel):
            continue
        clean.append(rel)
    return clean[:20]


def _listdir(path):
    try:
        return os.listdir(path)
    except OSError:
        return []


def static_root(root):
    """The folder with index.html of a static site, relative to the repository ('' = the root)."""
    for sub in ('', 'public', 'dist', 'docs', 'site', 'build', 'www', 'html', 'src'):
        if os.path.isfile(os.path.join(root, sub, 'index.html')):
            return sub
    return None


def php_root(root):
    """Laravel and the like serve from public/."""
    if os.path.isfile(os.path.join(root, 'public', 'index.php')):
        return 'public'
    if not any(n.endswith('.php') for n in _listdir(root)) and \
            any(n.endswith('.php') for n in _listdir(os.path.join(root, 'public'))):
        return 'public'
    return ''


def node_install(root):
    if _exists(root, 'pnpm-lock.yaml'):
        return 'corepack enable && pnpm install --frozen-lockfile'
    if _exists(root, 'yarn.lock'):
        return 'corepack enable && yarn install --frozen-lockfile || yarn install'
    if _exists(root, 'bun.lockb', 'bun.lock'):
        return 'npm install -g bun && bun install'
    if _exists(root, 'package-lock.json', 'npm-shrinkwrap.json'):
        return 'npm ci'
    return 'npm install'


def node_build(root):
    if _exists(root, 'pnpm-lock.yaml'):
        return 'pnpm run build'
    if _exists(root, 'yarn.lock'):
        return 'yarn build'
    return 'npm run build'


def requirements_file(root, sub=''):
    """requirements.txt at the root, else in the app's folder, else requirements/<prod|base|common>.txt."""
    for rel in ('requirements.txt', sub + '/requirements.txt' if sub else '', 'requirements/prod.txt',
                'requirements/production.txt', 'requirements/base.txt', 'requirements/common.txt'):
        if rel and os.path.isfile(os.path.join(root, rel)):
            return rel
    return ''


def pyproject_dependencies(root):
    """Dependencies listed in pyproject.toml (PEP 621 or Poetry), so the project needs no build backend."""
    text = _read(os.path.join(root, 'pyproject.toml'))
    if not text:
        return []
    try:
        import tomllib
        data = tomllib.loads(text)
    except Exception:  # noqa: BLE001 - not TOML or an old Python
        return []
    deps = list((data.get('project') or {}).get('dependencies') or [])
    poetry = ((data.get('tool') or {}).get('poetry') or {})
    for name, spec in (poetry.get('dependencies') or {}).items():
        if name.lower() == 'python':
            continue
        version = spec if isinstance(spec, str) else (spec.get('version', '') if isinstance(spec, dict) else '')
        version = version.strip()
        if version.startswith('^'):
            version = '>=' + version[1:]
        elif version.startswith('~'):
            version = '~=' + version[1:].lstrip('=')
        elif version in ('*', ''):
            version = ''
        elif version[0].isdigit():
            version = '==' + version
        deps.append(name + version)
    return [d for d in deps if isinstance(d, str) and d.strip() and not d.strip().startswith(('-', 'git+', '.'))]


def python_install(root, sub=''):
    """The shell command that installs the project's Python dependencies."""
    found = requirements_file(root, sub)
    if found:
        return 'pip install -r %s' % found
    if _exists(root, 'Pipfile'):
        return 'pip install pipenv && pipenv install --system --deploy --ignore-pipfile || pipenv install --system'
    if _exists(root, 'pyproject.toml') and pyproject_dependencies(root):
        return 'pip install -r /olymphost/requirements.txt'
    if _exists(root, 'pyproject.toml', 'setup.py'):
        return 'pip install .'
    return 'true'


def _python_files(root, depth=3):
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        level = 0 if rel == '.' else rel.count(os.sep) + 1
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith('.'))
        if level >= depth:
            dirnames[:] = []
        for name in sorted(filenames):
            if name.endswith('.py'):
                yield os.path.join(dirpath, name)


def _module_name(root, path):
    rel = os.path.relpath(path, root)[:-3]
    parts = rel.split(os.sep)
    if parts[-1] == '__init__':
        parts = parts[:-1]
    return '.'.join(parts)


PREFERRED = ('app.py', 'main.py', 'wsgi.py', 'asgi.py', 'run.py', 'application.py', 'server.py', 'api.py',
             '__init__.py')


def _ranked(root):
    files = list(_python_files(root))

    def rank(path):
        name = os.path.basename(path)
        depth = os.path.relpath(path, root).count(os.sep)
        return (depth, PREFERRED.index(name) if name in PREFERRED else len(PREFERRED), path)
    return sorted(files, key=rank)


def app_target(root, cls):
    """'module:variable' (or 'module:factory()' for Flask) of the application object of a Flask or FastAPI app."""
    assign = re.compile(r'^(\w+)\s*(?::\s*\w+\s*)?=\s*(?:\w+\.)?%s\(' % cls, re.M)
    factory = re.compile(r'^def\s+(create_app|make_app|get_app)\s*\(', re.M)
    for path in _ranked(root):
        text = _read(path)
        if cls not in text:
            continue
        module = _module_name(root, path)
        if not module or not re.match(r'^[A-Za-z_][\w.]*$', module):
            continue
        m = assign.search(text)
        if m:
            return '%s:%s' % (module, m.group(1))
        m = factory.search(text)
        if m and cls == 'Flask':
            return '%s:%s()' % (module, m.group(1))
    raise DetectError('%s application not found (for example app = %s(__name__))' % (cls, cls))


def django_settings(root):
    """The settings module named in manage.py (`root` is the folder of manage.py)."""
    text = _read(os.path.join(root, 'manage.py'))
    m = re.search(r'''DJANGO_SETTINGS_MODULE['"]\s*,\s*['"]([\w.]+)['"]''', text)
    if m:
        return m.group(1)
    for path in _ranked(root):
        if os.path.basename(path) == 'settings.py':
            return _module_name(root, path)
    raise DetectError('Django settings not found in manage.py')


def dockerfile_port(root):
    """The port their Dockerfile exposes when it is a single one, else 8080."""
    text = _read(os.path.join(root, 'Dockerfile'))
    stages = re.split(r'^\s*FROM\s', text, flags=re.M | re.I)
    last = stages[-1] if stages else ''
    ports = []
    for m in re.finditer(r'^\s*EXPOSE\s+(.+)$', last, re.M | re.I):
        for token in m.group(1).split():
            number = token.split('/')[0]
            if number.isdigit():
                ports.append(int(number))
    if 8080 in ports or len(set(ports)) != 1:
        return 8080
    return ports[0]


def frontend_env(env):
    """Variables a frontend build embeds into its files (public by nature)."""
    prefixes = ('VITE_', 'REACT_APP_', 'NEXT_PUBLIC_', 'PUBLIC_', 'NUXT_PUBLIC_', 'VUE_APP_')
    return {k: v for k, v in (env or {}).items() if k.startswith(prefixes)}
