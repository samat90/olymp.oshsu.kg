"""Where the agent keeps things and what it does by default; every value can be changed by an environment variable
(hosting/compose.yml sets them for the VM)."""
import os
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))


def _env(name, default):
    value = os.environ.get(name)
    return default if value is None or value == '' else value


def _templates():
    for path in (os.path.join(HERE, '..', '..', 'templates'), '/opt/olymphost/templates'):
        if os.path.isdir(path):
            return os.path.abspath(path)
    return '/opt/olymphost/templates'


@dataclass
class Settings:
    state_dir: str = '/state'
    backups_dir: str = '/backups'
    dynamic_dir: str = '/dynamic'
    access_log: str = '/logs/access.log'
    secrets_dir: str = '/secrets'
    volumes_dir: str = '/host/volumes'
    templates_dir: str = field(default_factory=_templates)
    work_dir: str = '/tmp/olymphost'
    site_urls: tuple = ('https://olymp.oshsu.kg',)
    network: str = 'olymphost-hosting'
    subnet: str = '172.30.0.0/16'
    # Upstream resolvers for the projects; empty: the VM's own, reached through docker's resolver.
    dns: tuple = ()
    waker_port: int = 8090
    waker_url: str = 'http://olymphost-agent:8090'
    postgres: str = 'olymphost-postgres'
    mariadb: str = 'olymphost-mariadb'
    helper_image: str = 'olymphost/agent:local'
    # A separate BuildKit in the hosting network, so the steps of a build reach only the internet ("" = docker's own).
    builder: str = 'olymphost'
    builder_image: str = 'moby/buildkit:v0.27.0'
    builder_memory: str = '3g'
    builder_cpus: float = 1.5
    builder_cache_gb: int = 6
    builder_pids: int = 4096
    # A built image larger than this is refused (MB).
    max_image_mb: int = 4096
    # Below this much free space on the VM's disk (GB, and per cent of it) a build stops and the project that grew
    # the most is stopped.
    min_free_gb: float = 5.0
    min_free_percent: float = 5.0
    # A certificate bundle added to the builds of the templates, for networks that intercept TLS.
    extra_ca: str = ''
    pids_limit: int = 512
    keep_images: int = 3
    log_cap: int = 300 * 1024
    # Seconds between the figures (metrics, idle and abuse checks); shorter only in tests.
    tick: int = 60
    # Seconds Traefik gets to read the routes without a project before its container stops (no 502 meanwhile).
    route_delay: float = 2.0
    test_mode: bool = False

    @classmethod
    def from_env(cls):
        s = cls()
        s.state_dir = _env('OLYMPHOST_STATE', s.state_dir)
        s.backups_dir = _env('OLYMPHOST_BACKUPS', s.backups_dir)
        s.dynamic_dir = _env('OLYMPHOST_DYNAMIC', s.dynamic_dir)
        s.access_log = _env('OLYMPHOST_ACCESS_LOG', s.access_log)
        s.secrets_dir = _env('OLYMPHOST_SECRETS', s.secrets_dir)
        s.volumes_dir = _env('OLYMPHOST_VOLUMES', s.volumes_dir)
        s.templates_dir = _env('OLYMPHOST_TEMPLATES', s.templates_dir)
        s.work_dir = _env('OLYMPHOST_WORK', s.work_dir)
        s.site_urls = tuple(_env('OLYMP_SITE_URLS', ' '.join(s.site_urls)).split())
        s.network = _env('OLYMPHOST_NETWORK', s.network)
        s.subnet = _env('OLYMPHOST_SUBNET', s.subnet)
        s.dns = tuple(_env('OLYMPHOST_DNS', ' '.join(s.dns)).split())
        s.waker_port = int(_env('OLYMPHOST_WAKER_PORT', s.waker_port))
        s.waker_url = _env('OLYMPHOST_WAKER_URL', s.waker_url)
        s.postgres = _env('OLYMPHOST_POSTGRES', s.postgres)
        s.mariadb = _env('OLYMPHOST_MARIADB', s.mariadb)
        s.helper_image = _env('OLYMPHOST_HELPER_IMAGE', s.helper_image)
        s.builder = os.environ.get('OLYMPHOST_BUILDER', s.builder).strip()
        s.builder_image = _env('OLYMPHOST_BUILDER_IMAGE', s.builder_image)
        s.builder_memory = _env('OLYMPHOST_BUILDER_MEMORY', s.builder_memory)
        s.builder_cpus = float(_env('OLYMPHOST_BUILDER_CPUS', s.builder_cpus))
        s.builder_cache_gb = int(_env('OLYMPHOST_BUILDER_CACHE_GB', s.builder_cache_gb))
        s.builder_pids = int(_env('OLYMPHOST_BUILDER_PIDS', s.builder_pids))
        s.max_image_mb = int(_env('OLYMPHOST_MAX_IMAGE_MB', s.max_image_mb))
        s.min_free_gb = float(_env('OLYMPHOST_MIN_FREE_GB', s.min_free_gb))
        s.min_free_percent = float(_env('OLYMPHOST_MIN_FREE_PERCENT', s.min_free_percent))
        s.extra_ca = _env('OLYMPHOST_EXTRA_CA', s.extra_ca)
        s.pids_limit = int(_env('OLYMPHOST_PIDS_LIMIT', s.pids_limit))
        s.test_mode = _env('OLYMPHOST_TEST_MODE', '') == '1'
        s.tick = int(_env('OLYMPHOST_TICK', s.tick))
        return s
