"""Mail, Google sign-in and AI keys: settings that must never be in git or in the database.

They live in one JSON file on the server (settings.OLYMP_SECRETS_FILE, mode 600), filled in on the
administrator's page "Mail, Google and AI". The file is read when needed, so a change works without a restart.
Without the file the values from local_settings.py are used.
"""
import json
import os
import tempfile

from django.conf import settings

MAIL_BACKEND = 'judge.utils.mail_backend.SiteEmailBackend'
# Backends that only pretend to send.
SILENT_BACKENDS = (
    'django.core.mail.backends.console.EmailBackend',
    'django.core.mail.backends.dummy.EmailBackend',
    'django.core.mail.backends.filebased.EmailBackend',
)
SMTP_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
# Keys of the language models (judge/utils/quiz_ai.py); the proxy address may hold a password too.
AI_KEYS = ('ai_gemini_key', 'ai_groq_key', 'ai_proxy')


def path():
    return getattr(settings, 'OLYMP_SECRETS_FILE', None)


def load():
    try:
        with open(path(), encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(values):
    """Replaces the file at once; nobody but the site's own account can read it."""
    target = path()
    handle, temporary = tempfile.mkstemp(dir=os.path.dirname(target), prefix='.secrets-')
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as f:
            json.dump({key: value for key, value in values.items() if value}, f, ensure_ascii=False, indent=1)
        os.chmod(temporary, 0o600)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def mail_settings():
    """The mail server filled in on the administrator's page, or None."""
    data = load()
    return data if data.get('email_host') else None


def mail_ready():
    """Whether a letter really leaves the site."""
    if mail_settings():
        return True
    backend = settings.EMAIL_BACKEND
    if backend == MAIL_BACKEND:
        backend = getattr(settings, 'OLYMP_FALLBACK_EMAIL_BACKEND', SMTP_BACKEND)
    if backend in SILENT_BACKENDS:
        return False
    # Django's default (SMTP to this machine) is not a configured mail server.
    return backend != SMTP_BACKEND or settings.EMAIL_HOST not in ('', 'localhost', '127.0.0.1')


def google_keys():
    data = load()
    if data.get('google_client_id') and data.get('google_client_secret'):
        return data['google_client_id'], data['google_client_secret']
    return (getattr(settings, 'SOCIAL_AUTH_GOOGLE_OAUTH2_KEY', None),
            getattr(settings, 'SOCIAL_AUTH_GOOGLE_OAUTH2_SECRET', None))


def google_ready():
    return all(google_keys())
