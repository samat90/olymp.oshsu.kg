"""The project's own settings with what the platform needs on top: its addresses, static files, the database."""
import importlib
import os
from urllib.parse import unquote, urlsplit

_own = importlib.import_module(os.environ['OLYMPHOST_SETTINGS'])
for _name in dir(_own):
    if _name.isupper():
        globals()[_name] = getattr(_own, _name)

_hosts = [h for h in os.environ.get('OLYMP_HOSTS', '').split(',') if h]
ALLOWED_HOSTS = list(globals().get('ALLOWED_HOSTS') or []) + _hosts + ['localhost', '127.0.0.1']
CSRF_TRUSTED_ORIGINS = list(globals().get('CSRF_TRUSTED_ORIGINS') or []) + ['https://' + h for h in _hosts]
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
if not globals().get('STATIC_URL'):
    STATIC_URL = '/static/'
if not globals().get('STATIC_ROOT'):
    STATIC_ROOT = '/app/staticfiles'
if not globals().get('MEDIA_ROOT'):
    MEDIA_ROOT = '/data/media'

_middleware = list(globals().get('MIDDLEWARE') or [])
_whitenoise = 'whitenoise.middleware.WhiteNoiseMiddleware'
if _whitenoise not in _middleware:
    _security = 'django.middleware.security.SecurityMiddleware'
    _middleware.insert(_middleware.index(_security) + 1 if _security in _middleware else 0, _whitenoise)
MIDDLEWARE = _middleware

ENGINES = {'postgres': 'django.db.backends.postgresql', 'postgresql': 'django.db.backends.postgresql',
           'mysql': 'django.db.backends.mysql', 'mariadb': 'django.db.backends.mysql'}


def _database(url):
    parts = urlsplit(url)
    return {'ENGINE': ENGINES[parts.scheme], 'NAME': unquote(parts.path.lstrip('/')),
            'USER': unquote(parts.username or ''), 'PASSWORD': unquote(parts.password or ''),
            'HOST': parts.hostname or '', 'PORT': str(parts.port or ''), 'CONN_MAX_AGE': 60}


_url = os.environ.get('DATABASE_URL', '')
_databases = dict(globals().get('DATABASES') or {})
_default = _databases.get('default') or {}
if _url and urlsplit(_url).scheme in ENGINES and (not _default or 'sqlite3' in str(_default.get('ENGINE', ''))):
    _databases['default'] = _database(_url)
    DATABASES = _databases

# With DEBUG on, an error goes to the log (the owner sees it on the project's page) and the visitor gets a plain
# 500: Django's debug page would show the settings, the code and the request to anyone.
if globals().get('DEBUG'):
    DEBUG_PROPAGATE_EXCEPTIONS = True
