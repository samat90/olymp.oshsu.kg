"""Settings of «Проекты»: the HostingConfig row and the secrets kept in the secrets file (judge.utils.site_secrets).

Secrets never go to the database or to git: the GitHub App, the Cloudflare token and the agent's shared key are in
the server's secrets file, entered on the administrator's page /projects/admin/settings.
"""
from django.core.cache import cache

from judge.utils import site_secrets

CACHE_KEY = 'hosting:config'
CACHE_SECONDS = 60

# Keys in the secrets file.
GITHUB_APP_ID = 'hosting_github_app_id'
GITHUB_APP_SLUG = 'hosting_github_app_slug'          # github.com/apps/<slug>
GITHUB_CLIENT_ID = 'hosting_github_client_id'
GITHUB_CLIENT_SECRET = 'hosting_github_client_secret'
GITHUB_WEBHOOK_SECRET = 'hosting_github_webhook_secret'
GITHUB_PRIVATE_KEY = 'hosting_github_private_key'    # the .pem text
CLOUDFLARE_TOKEN = 'hosting_cloudflare_token'
AGENT_KEY = 'hosting_agent_key'
SECRET_KEYS = (GITHUB_APP_ID, GITHUB_APP_SLUG, GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET, GITHUB_WEBHOOK_SECRET,
               GITHUB_PRIVATE_KEY, CLOUDFLARE_TOKEN, AGENT_KEY)


def get_config():
    """The settings row, cached for a minute; call forget() after saving it."""
    from judge.models import HostingConfig
    config = cache.get(CACHE_KEY)
    if config is None:
        config, _ = HostingConfig.objects.get_or_create(pk=1)
        cache.set(CACHE_KEY, config, CACHE_SECONDS)
    return config


def forget():
    cache.delete(CACHE_KEY)


def secret(name):
    value = site_secrets.load().get(name) or ''
    return value if name == GITHUB_PRIVATE_KEY else value.strip()


def set_secrets(values):
    """Changes some secrets and keeps the rest of the file (mail, AI keys) as it is; an empty value removes one."""
    data = site_secrets.load()
    for name, value in values.items():
        if name not in SECRET_KEYS:
            raise KeyError(name)
        if value:
            data[name] = value
        else:
            data.pop(name, None)
    site_secrets.save(data)


def site_urls(config=None):
    config = config or get_config()
    return [url.rstrip('/') for url in (config.site_urls or '').split() if url.startswith(('http://', 'https://'))]


def domains(config=None):
    """The domain of the projects first, then the old one while it still works."""
    from django.utils import timezone
    config = config or get_config()
    found = [config.domain.strip().lower()] if config.domain else []
    old = (config.old_domain or '').strip().lower()
    if old and old not in found and (config.old_domain_until is None or config.old_domain_until > timezone.now()):
        found.append(old)
    return found


def project_host(project, config=None):
    config = config or get_config()
    return '%s.%s' % (project.slug, config.domain.strip().lower())


def project_url(project, config=None):
    return 'https://%s/' % project_host(project, config)


def project_hosts(project, config=None):
    """Every address of a project: the main one, the same name on the old domain, then the custom domains."""
    config = config or get_config()
    hosts = ['%s.%s' % (project.slug, domain) for domain in domains(config)]
    hosts += [d.domain for d in project.domains.all()]
    return hosts
