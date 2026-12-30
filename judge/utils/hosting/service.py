"""Projects, builds and orders to the agent: the one place that changes HostedProject state from the site's side.

Views (student, admin, teacher pages, the GitHub webhook) call these functions; the agent's answers come through
judge.utils.hosting.sync. Every function checks nothing about rights (the views do, judge.utils.hosting.rules) but
does check quotas and validity, raising rules.HostingError with a text for the user. `by` is the Profile acting;
what the administrator does to somebody else's project is written to the activity log.
"""
import logging

from django.core.cache import cache
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.translation import gettext as _

from judge.utils.hosting import config, github, protocol, rules, sync
from judge.utils.hosting.github import GithubError
from judge.utils.hosting.rules import HostingError

logger = logging.getLogger('judge.hosting.service')

DOMAINS_KEY = 'hosting:config:domains'
KEEP_IMAGES = 3          # successful images the agent keeps per project (rollback goes among them)


def _models():
    from judge import models
    return models


def _log(by, project, text):
    """The administrator's action on somebody else's project, in the activity log."""
    if by is None or by.id == project.owner_id:
        return
    from judge.utils import activity
    request, level = activity.actor()
    if request is not None:
        activity.write(request, level, 'update', 'HostedProject', project.pk, '%s: %s' % (project.slug, text))


def _locked(project):
    m = _models()
    return m.HostedProject.objects.select_for_update().get(pk=project.pk)


def _refresh(project, fresh):
    """The caller's object shows what was saved."""
    for field in fresh._meta.concrete_fields:
        setattr(project, field.attname, getattr(fresh, field.attname))
    return project


def _account(profile):
    m = _models()
    return m.GithubAccount.objects.filter(profile=profile).first()


def _github(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except GithubError as e:
        raise HostingError(str(e))


def _ensure_usable(project, *, archived_ok=False):
    m = _models().HostedProject
    if project.status == m.DELETING:
        raise HostingError(_('Проект удаляется'))
    if project.status == m.ARCHIVED and not archived_ok:
        raise HostingError(_('Проект в архиве'))
    if project.status == m.BLOCKED or project.blocked_reason:
        raise HostingError(_('Проект заблокирован'))


def clean_root(root_dir):
    return _github(github.clean_dir, root_dir)


# ---------------------------------------------------------------- projects and builds

def create_project(owner, *, name, slug, kind, stack='auto', repo_full_name='', repo_id=None, branch='',
                   root_dir='', by=None):
    """A new project of `owner` (a Profile) and its first build (or the PocketBase start for kind "app").

    Checks rules.can_create, rules.check_slug, that a web project's repository is the owner's own and not a fork
    (github.check_repo), sets expires (lifetime.expiry_for), always_on (rules.default_always_on)."""
    from judge.utils.hosting import lifetime
    m = _models()
    P = m.HostedProject
    reason = rules.can_create(owner, kind)
    if reason:
        raise HostingError(reason)
    name = ' '.join((name or '').split())
    if not name:
        raise HostingError(_('Введите название'))
    if len(name) > 60:
        raise HostingError(_('Название: до 60 знаков'))
    if kind not in (P.WEB, P.APP):
        raise HostingError(_('Неверный вид проекта'))
    with transaction.atomic():
        slug = rules.check_slug(slug)
        fields = {'owner': owner, 'name': name, 'slug': slug, 'kind': kind,
                  'always_on': rules.default_always_on(owner)}
        if kind == P.APP:
            fields['stack'] = P.POCKETBASE
        else:
            if stack not in dict(P.STACKS) or stack == P.POCKETBASE:
                raise HostingError(_('Неверный стек'))
            account = _account(owner)
            if account is None:
                raise HostingError(_('Подключите GitHub'))
            repo = _github(github.check_repo, account, repo_full_name, repo_id)
            branch = (branch or '').strip() or repo['default_branch']
            root = clean_root(root_dir)
            fields.update(stack=stack, repo_full_name=repo['full_name'], repo_id=repo['id'], branch=branch[:200],
                          root_dir=root)
            if stack == P.AUTO:
                try:
                    found = github.detect(account, repo['full_name'], branch, root)
                except GithubError:
                    found = P.AUTO
                fields['detected_stack'] = found if found in P.BUILT_STACKS else ''
        project = P.objects.create(**fields)
        project.expires = lifetime.expiry_for(project)
        project.save(update_fields=['expires'])
        queue_build(project, trigger=m.HostedBuild.CREATE, by=by or owner, check=False, checked=True)
    _log(by, project, 'create')
    return project


def queue_build(project, *, trigger, by=None, commit='', message='', check=True, checked=False):
    """A HostedBuild in the queue and the "deploy" command (the token is put into its spec when the agent takes it).
    A queued (not started) build of the same project is replaced by the new one. The repository is checked on
    GitHub here (`check`), or when the agent takes the build (pushes: check=False); `checked` says the caller has
    just checked it."""
    m = _models()
    P, B = m.HostedProject, m.HostedBuild
    with transaction.atomic():
        fresh = _locked(project)
        _ensure_usable(fresh)
        if fresh.kind == P.WEB:
            account = _account(fresh.owner)
            if account is None:
                raise HostingError(_('Подключите GitHub'))
            if check:
                repo = _github(github.check_repo, account, fresh.repo_full_name, fresh.repo_id)
                if repo['full_name'] != fresh.repo_full_name:
                    fresh.repo_full_name = repo['full_name']
            if not commit:
                commit, message = _github(github.head, account, fresh.repo_full_name, fresh.branch)
        was = fresh.status
        for old in B.objects.select_for_update().filter(project=fresh, status=B.QUEUED):
            old.status, old.error, old.finished = B.CANCELLED, 'newer build', timezone.now()
            old.save(update_fields=['status', 'error', 'finished'])
            waiting = m.AgentCommand.objects.select_for_update().filter(
                project=fresh, kind='deploy', done__isnull=True)
            for cmd in waiting:
                if cmd.payload.get('build') != old.id:
                    continue
                was = cmd.payload.get('_was') or was
                if cmd.sent is None:
                    cmd.done, cmd.ok, cmd.error = timezone.now(), False, 'newer build'
                    cmd.save(update_fields=['done', 'ok', 'error'])
        number = (B.objects.filter(project=fresh).aggregate(n=Max('number'))['n'] or 0) + 1
        stack = fresh.effective_stack
        build = B.objects.create(project=fresh, number=number, trigger=trigger, status=B.QUEUED,
                                 commit=(commit or '')[:40], commit_message=(message or '').split('\n')[0][:300],
                                 branch=fresh.branch, stack=stack if stack != P.AUTO else '', by=by)
        fresh.status, fresh.status_detail = P.QUEUED, ''
        fresh.save(update_fields=['status', 'status_detail', 'repo_full_name', 'updated'])
        payload = {'build': build.id, 'spec': dict(spec(fresh), commit=build.commit), '_was': was}
        if fresh.kind == P.WEB and not check and not checked:
            payload['_check'] = True
        command(fresh, 'deploy', payload)
    _refresh(project, fresh)
    if trigger in (B.MANUAL, B.SETTINGS):
        _log(by, project, 'build')
    return build


def on_push(repo_id, branch, commit, message):
    """GitHub push webhook: a build for every project of that repository and branch; returns their count."""
    m = _models()
    P = m.HostedProject
    count = 0
    projects = P.objects.filter(repo_id=repo_id, branch=branch, kind=P.WEB, blocked_reason='').exclude(
        status__in=(P.ARCHIVED, P.BLOCKED, P.DELETING))
    for project in projects:
        try:
            queue_build(project, trigger=m.HostedBuild.PUSH, commit=commit, message=message, check=False)
            count += 1
        except HostingError as e:
            logger.info('push to project %s: %s', project.slug, e)
    return count


def spec(project, *, with_token=False):
    """SPEC of judge.utils.hosting.protocol for this project as it is now; `with_token` puts a fresh clone URL."""
    m = _models()
    P = m.HostedProject
    conf = config.get_config()
    stack = project.effective_stack
    if project.kind == P.APP:
        database = ''
    else:
        database = 'mariadb' if stack == P.PHP else 'postgres'
    clone_url = ''
    if with_token and project.repo_full_name:
        clone_url = _github(github.clone_url, _account(project.owner), project.repo_full_name)
    return {
        'project': project.id, 'slug': project.slug, 'kind': project.kind,
        'stack': P.POCKETBASE if project.kind == P.APP else project.stack,
        'hosts': config.project_hosts(project, conf),
        'repo': project.repo_full_name, 'clone_url': clone_url,
        'branch': project.branch, 'commit': '', 'root_dir': project.root_dir,
        'env': {row.key: row.value for row in project.env.all()},
        'limits': rules.limits(project),
        'always_on': bool(project.always_on),
        'blocked': bool(project.blocked_reason),
        'build_minutes': conf.build_minutes,
        'database': database,
    }


def command(project, kind, payload=None):
    """Queues an AgentCommand (protocol.COMMANDS); returns it."""
    if kind not in protocol.COMMANDS:
        raise ValueError(kind)
    return _models().AgentCommand.objects.create(project=project, kind=kind, payload=payload or {})


def apply(project):
    """Sends the current settings (limits, domains, variables, flags) without a rebuild: command "apply".
    An apply not yet handed out is brought up to date instead of adding another."""
    m = _models()
    if project.status == m.HostedProject.DELETING:
        return None
    payload = {'spec': spec(project)}
    with transaction.atomic():
        waiting = m.AgentCommand.objects.select_for_update().filter(
            project=project, kind='apply', sent__isnull=True, done__isnull=True).order_by('-id').first()
        later = waiting and m.AgentCommand.objects.filter(project=project, id__gt=waiting.id).exists()
        if waiting is not None and not later:
            waiting.payload = payload
            waiting.save(update_fields=['payload'])
            return waiting
        return command(project, 'apply', payload)


def _needs_build(project):
    if project.current_build_id is None:
        raise HostingError(_('Проект ещё не собран'))


def start(project, by=None):
    _ensure_usable(project)
    _needs_build(project)
    project.status_detail = ''
    project.save(update_fields=['status_detail', 'updated'])
    command(project, 'start')
    _log(by, project, 'start')


def stop(project, by=None):
    m = _models()
    if project.status in (m.HostedProject.DELETING, m.HostedProject.ARCHIVED):
        raise HostingError(_('Проект уже остановлен'))
    if not m.HostedBuild.objects.filter(project=project).exists():
        raise HostingError(_('Проект ещё не собран'))
    project.status, project.status_detail = m.HostedProject.STOPPED, ''
    project.save(update_fields=['status', 'status_detail', 'updated'])
    command(project, 'stop')
    _log(by, project, 'stop')


def restart(project, by=None):
    _ensure_usable(project)
    _needs_build(project)
    project.status_detail = ''
    project.save(update_fields=['status_detail', 'updated'])
    command(project, 'restart')
    _log(by, project, 'restart')


def rollback_target(project):
    """The previous successful build whose image the agent still keeps, or None."""
    m = _models()
    B = m.HostedBuild
    kept = list(B.objects.filter(project=project, status=B.SUCCESS).exclude(image='').order_by('-id')[:KEEP_IMAGES])
    current = project.current_build
    for build in kept:
        if build.id == project.current_build_id or (current is not None and build.image == current.image):
            continue
        if current is None or build.id < current.id:
            return build
    return None


def rollback(project, by=None):
    """Runs the previous successful build again; HostingError when there is none whose image the agent keeps."""
    _ensure_usable(project)
    target = rollback_target(project)
    if target is None:
        raise HostingError(_('Нет прошлой рабочей сборки'))
    command(project, 'rollback', {'build': target.id, 'image': target.image, 'spec': spec(project)})
    _log(by, project, 'rollback #%d' % target.number)
    return target


def _cancel_queue(project, reason):
    """Builds not started yet and commands not handed out are dropped."""
    m = _models()
    now = timezone.now()
    m.HostedBuild.objects.filter(project=project, status=m.HostedBuild.QUEUED).update(
        status=m.HostedBuild.CANCELLED, error=reason, finished=now)
    m.AgentCommand.objects.filter(project=project, sent__isnull=True, done__isnull=True).update(
        done=now, ok=False, error=reason)


def delete_project(project, by=None):
    """Status "deleting" and the "delete" command; the row goes when the agent acknowledges it. Pressed again while
    deleting (the agent refused or lost it), the command goes once more."""
    m = _models()
    with transaction.atomic():
        fresh = _locked(project)
        if fresh.status == m.HostedProject.DELETING and m.AgentCommand.objects.filter(
                project=fresh, kind='delete', done__isnull=True).exists():
            return
        _cancel_queue(fresh, 'deleted')
        fresh.status, fresh.status_detail = m.HostedProject.DELETING, ''
        fresh.save(update_fields=['status', 'status_detail', 'updated'])
        command(fresh, 'delete')
    _refresh(project, fresh)
    _log(by, project, 'delete')


def block(project, reason, by=None):
    """Stops the project and marks it blocked (by the admin, or by the agent for abuse); notifies the owner."""
    from judge.utils.hosting import notices
    m = _models()
    reason = ' '.join((reason or '').split())[:300] or _('Заблокирован администратором')
    if project.status == m.HostedProject.DELETING:
        raise HostingError(_('Проект удаляется'))
    with transaction.atomic():
        fresh = _locked(project)
        _cancel_queue(fresh, 'blocked')
        fresh.blocked_reason = reason
        if fresh.status != m.HostedProject.ARCHIVED:
            fresh.status = m.HostedProject.BLOCKED
        fresh.status_detail = ''
        fresh.save(update_fields=['blocked_reason', 'status', 'status_detail', 'updated'])
        apply(fresh)
    _refresh(project, fresh)
    notices.blocked(project, reason)
    _log(by, project, 'block: %s' % reason)


def unblock(project, by=None):
    m = _models()
    P = m.HostedProject
    with transaction.atomic():
        fresh = _locked(project)
        fresh.blocked_reason = ''
        if fresh.status == P.BLOCKED:
            fresh.status = P.SLEEPING if fresh.current_build_id else P.NEW
        fresh.save(update_fields=['blocked_reason', 'status', 'updated'])
        apply(fresh)
    _refresh(project, fresh)
    _log(by, project, 'unblock')


# ---------------------------------------------------------------- variables

def set_env(project, key, value):
    """Adds or replaces a variable (rules.check_env_key, limits rules.MAX_ENV, MAX_ENV_VALUE); takes effect with
    "apply"."""
    m = _models()
    key = rules.check_env_key(key)
    value = '' if value is None else str(value)
    if len(value) > rules.MAX_ENV_VALUE:
        raise HostingError(_('Значение: до %d знаков') % rules.MAX_ENV_VALUE)
    if '\x00' in value:
        raise HostingError(_('Недопустимые символы в значении'))
    with transaction.atomic():
        fresh = _locked(project)
        if fresh.status == m.HostedProject.DELETING:
            raise HostingError(_('Проект удаляется'))
        row = m.ProjectEnv.objects.filter(project=fresh, key=key).first()
        if row is None:
            if m.ProjectEnv.objects.filter(project=fresh).count() >= rules.MAX_ENV:
                raise HostingError(_('Не больше %d переменных') % rules.MAX_ENV)
            row = m.ProjectEnv(project=fresh, key=key)
        row.value = value
        row.save()
        apply(fresh)
    return row


def delete_env(project, key):
    m = _models()
    with transaction.atomic():
        fresh = _locked(project)
        deleted, _rows = m.ProjectEnv.objects.filter(project=fresh, key=(key or '').strip()).delete()
        if deleted:
            apply(fresh)
    return bool(deleted)


# ---------------------------------------------------------------- the running log

def watch_logs(project):
    """The project's page shows the running log: the agent sends it for the next 30 seconds (sync "watch")."""
    sync.watch(project)


def runtime_log(project, after=0):
    """(text, position) of the running container's log received from the agent after `after`."""
    return sync.read_log(project.id, after)


# ---------------------------------------------------------------- the platform's settings

def push_config():
    """Sends CONFIG to the agent after the settings changed. When the domains changed, every project gets its new
    addresses ("apply"). Call it after saving HostingConfig, and daily (the old domain stops working by itself)."""
    m = _models()
    P = m.HostedProject
    config.forget()
    sync.bump_config()
    domains = config.domains()
    if cache.get(DOMAINS_KEY) == domains:
        return 0
    count = 0
    for project in P.objects.exclude(status__in=(P.NEW, P.DELETING, P.ARCHIVED)).filter(current_build__isnull=False):
        apply(project)
        count += 1
    cache.set(DOMAINS_KEY, domains, None)
    return count


# ---------------------------------------------------------------- data, archive

def backup(project):
    m = _models()
    if project.status in (m.HostedProject.DELETING, m.HostedProject.ARCHIVED):
        raise HostingError(_('Проект недоступен'))
    return command(project, 'backup')


def restore_db(project, by=None):
    m = _models()
    if project.status in (m.HostedProject.DELETING, m.HostedProject.ARCHIVED):
        raise HostingError(_('Проект недоступен'))
    if project.backup_at is None:
        raise HostingError(_('Резервной копии ещё нет'))
    cmd = command(project, 'restore_db')
    _log(by, project, 'restore db')
    return cmd


def archive(project):
    """The agent keeps the project's data and image aside and frees the rest; the row stays "archived"."""
    m = _models()
    if project.status in (m.HostedProject.DELETING, m.HostedProject.ARCHIVED):
        return None
    with transaction.atomic():
        fresh = _locked(project)
        _cancel_queue(fresh, 'archived')
        cmd = command(fresh, 'archive')
    _refresh(project, fresh)
    return cmd


def unarchive(project, by=None):
    """Brings an archived project back (rebuilt from its repository with its data) until the next end of term."""
    from judge.utils.hosting import lifetime
    m = _models()
    if project.status != m.HostedProject.ARCHIVED:
        raise HostingError(_('Проект не в архиве'))
    if project.blocked_reason:
        raise HostingError(_('Проект заблокирован'))
    with transaction.atomic():
        fresh = _locked(project)
        fresh.status, fresh.status_detail = m.HostedProject.QUEUED, ''
        fresh.expires = lifetime.expiry_for(fresh)
        fresh.save(update_fields=['status', 'status_detail', 'expires', 'updated'])
        cmd = command(fresh, 'unarchive', {'spec': spec(fresh)})
    _refresh(project, fresh)
    _log(by, project, 'unarchive')
    return cmd
