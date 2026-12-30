"""Who may do what in «Проекты», how many projects and how much memory each one gets.

Owner of the platform: the developer accounts (judge.utils.roles): any number of projects, no resource limits, no
end of life, always on by default. Teachers and everybody else: HostingConfig.teacher_quota / default_quota
projects, unless the administrator set a personal number (HostingQuota). Teachers also see the projects handed in
as answers to steps of their courses (HostedSubmission), can restart them and grade the work, but never delete them
or change limits.
"""
import re

from django.utils.translation import gettext as _

from judge.utils import roles
from judge.utils.hosting.config import get_config

SLUG = re.compile(r'^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$')
ENV_KEY = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,99}$')
DOMAIN = re.compile(r'^(?=.{4,200}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$')
RESERVED = {
    'www', 'api', 'app', 'admin', 'agent', 'mail', 'smtp', 'ftp', 'ns1', 'ns2', 'olymp', 'judge', 'projects',
    'static', 'media', 'cdn', 'status', 'docs', 'help', 'support', 'login', 'auth', 'oauth', 'github', 'git',
    'traefik', 'dashboard', 'db', 'postgres', 'mariadb', 'mysql', 'redis', 'test', 'dev', 'localhost', 'root',
    'oshsu', 'osh', 'oshgu',
}
# Variables the platform sets itself; a project can't override them.
SYSTEM_ENV = {'PORT', 'DATABASE_URL', 'DB_HOST', 'DB_PORT', 'DB_NAME', 'DB_USER', 'DB_PASSWORD', 'OLYMP_HOST',
              'OLYMP_URL', 'HOSTNAME', 'PATH', 'HOME', 'PGHOST', 'PGPORT', 'PGDATABASE', 'PGUSER', 'PGPASSWORD'}
MAX_ENV = 50
MAX_ENV_VALUE = 8000


class HostingError(ValueError):
    """A refusal to show to the user as it is."""


def is_owner(user):
    return roles.is_developer(user)


def can_admin(user):
    """The administrator's pages and actions of «Проекты»."""
    return roles.is_developer(user)


def quota_row(profile):
    from judge.models import HostingQuota
    return HostingQuota.objects.filter(profile=profile).first()


def is_blocked(profile):
    row = quota_row(profile)
    return bool(row and row.blocked)


def project_quota(profile):
    """How many projects the user may have; None: any number."""
    if is_owner(profile.user):
        return None
    row = quota_row(profile)
    if row is not None and row.projects is not None:
        return row.projects
    config = get_config()
    return config.teacher_quota if profile.is_teacher else config.default_quota


def can_create(profile, kind=None):
    """None when the user may create one more project, else the reason."""
    from judge.models import HostedProject
    config = get_config()
    if not config.enabled and not is_owner(profile.user):
        return _('Раздел «Проекты» выключен')
    if is_blocked(profile):
        return _('Вам закрыт доступ к «Проектам»')
    quota = project_quota(profile)
    if quota is not None:
        used = HostedProject.objects.filter(owner=profile).exclude(status=HostedProject.DELETING).count()
        if used >= quota:
            return _('Достигнут лимит проектов: %d') % quota
    return None


def limits(project):
    """{"memory_mb", "cpus", "disk_mb"} for the agent; None in a value means no limit (the owner's projects)."""
    from judge.models import HostedProject
    if is_owner(project.owner.user):
        values = {'memory_mb': None, 'cpus': None, 'disk_mb': None}
    else:
        config = get_config()
        row = quota_row(project.owner)
        app = project.kind == HostedProject.APP
        values = {
            'memory_mb': (row and row.memory_mb) or (config.app_memory_mb if app else config.memory_mb),
            'cpus': (row and row.cpus) or config.cpus,
            'disk_mb': (row and row.disk_mb) or config.disk_mb,
        }
    for key in values:
        own = getattr(project, key)
        if own:
            values[key] = own
    return values


def default_always_on(profile):
    return is_owner(profile.user)


def lives_forever(project):
    return project.keep or is_owner(project.owner.user)


def is_teacher_of(user, project):
    """A teacher of a course where this project was handed in."""
    if not user.is_authenticated:
        return False
    from judge.models import HostedSubmission
    profile = user.profile
    return HostedSubmission.objects.filter(project=project).filter(
        work__block__lesson__course__in=taught_courses(profile)).exists()


def taught_courses(profile):
    """Courses whose works this person checks: the author, coauthors and teachers."""
    from django.db.models import Q
    from judge.models import Course
    return Course.objects.filter(Q(author=profile) | Q(coauthors=profile) | Q(teachers=profile)).distinct()


def can_view(user, project):
    if not user.is_authenticated:
        return False
    return project.owner_id == user.profile.id or can_admin(user) or is_teacher_of(user, project)


def can_manage(user, project):
    """Settings, variables, rebuild, stop, delete: the owner of the project (unless blocked) and the admin."""
    if not user.is_authenticated:
        return False
    if can_admin(user):
        return True
    return project.owner_id == user.profile.id and not is_blocked(user.profile)


def can_restart(user, project):
    return can_manage(user, project) or is_teacher_of(user, project)


def check_slug(slug, exclude_id=None):
    """The normalized subdomain, or HostingError."""
    from judge.models import HostedProject
    slug = (slug or '').strip().lower()
    if not SLUG.match(slug):
        raise HostingError(_('Адрес: латинские буквы, цифры и дефис, до 40 знаков'))
    if slug in RESERVED or '--' in slug:
        raise HostingError(_('Этот адрес занят'))
    taken = HostedProject.objects.filter(slug=slug)
    if exclude_id:
        taken = taken.exclude(id=exclude_id)
    if taken.exists():
        raise HostingError(_('Этот адрес занят'))
    return slug


def suggest_slug(profile, name):
    base = re.sub(r'[^a-z0-9]+', '-', ('%s-%s' % (profile.user.username, name)).lower()).strip('-')[:40].strip('-')
    base = base or 'project'
    candidate, n = base, 2
    while True:
        try:
            return check_slug(candidate)
        except HostingError:
            suffix = '-%d' % n
            candidate = base[:40 - len(suffix)].strip('-') + suffix
            n += 1
            if n > 99:
                return ''


# Variables a frontend build puts into its files (agent: detect.py frontend_env): a change needs a build.
BUILD_ENV_PREFIXES = ('VITE_', 'REACT_APP_', 'NEXT_PUBLIC_', 'PUBLIC_', 'NUXT_PUBLIC_', 'VUE_APP_')


def env_needs_build(project, key):
    """A change of `key` reaches the site only with a new build (React and Node.js builds embed it)."""
    return key.startswith(BUILD_ENV_PREFIXES) and project.effective_stack in ('react', 'node') \
        and project.current_build_id is not None


def check_env_key(key):
    key = (key or '').strip()
    if not ENV_KEY.match(key):
        raise HostingError(_('Имя переменной: латинские буквы, цифры и _'))
    if key.upper() in SYSTEM_ENV or key.upper().startswith('OLYMP_'):
        raise HostingError(_('Эту переменную задаёт платформа'))
    return key


def check_domain(domain):
    domain = (domain or '').strip().lower().rstrip('.')
    if domain.startswith(('http://', 'https://')):
        domain = domain.split('://', 1)[1].split('/', 1)[0]
    if not DOMAIN.match(domain):
        raise HostingError(_('Неверный домен'))
    return domain
