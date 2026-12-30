"""A learner's «Проекты»: list, creating a project, its page with logs, variables, actions and figures.

Pages render the frame; the page scripts (resources/hosting/*.js) talk to the JSON views below. Rights come from
judge.utils.hosting.rules, every change of a project goes through judge.utils.hosting.service, GitHub through
judge.utils.hosting.github. A refusal is {"error": text} with a 4xx status.
"""
import json
import re
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from judge.models import AgentCommand, GithubAccount, HostedBuild, HostedProject, HostedSubmission, ProjectEnv
from judge.utils import cosmos_busy
from judge.utils.hosting import config as hosting_config, github, hints, rules, service, stats as hosting_stats
from judge.utils.hosting.rules import HostingError

BUILDS_PAGE = 20
WATCH_SECONDS = 10
PERIODS = ('day', 'week', 'month')
ROOT_DIR = re.compile(r'^[A-Za-z0-9._ -]+(?:/[A-Za-z0-9._ -]+)*$')
CHANGING = (HostedProject.NEW, HostedProject.QUEUED, HostedProject.BUILDING, HostedProject.DELETING)
# Orders whose result shows only when the agent has done them: until then the project is "about to change".
COMMANDS_IN_FLIGHT = ('start', 'stop', 'restart', 'rollback', 'unarchive')
TONES = {
    HostedProject.RUNNING: 'ok', HostedProject.QUEUED: 'busy', HostedProject.BUILDING: 'busy',
    HostedProject.NEW: 'busy', HostedProject.DELETING: 'busy', HostedProject.ERROR: 'bad',
    HostedProject.BLOCKED: 'bad', HostedProject.SLEEPING: 'muted', HostedProject.STOPPED: 'muted',
    HostedProject.ARCHIVED: 'muted',
}
BUILD_TONES = {HostedBuild.SUCCESS: 'ok', HostedBuild.FAILED: 'bad', HostedBuild.QUEUED: 'busy',
               HostedBuild.BUILDING: 'busy', HostedBuild.CANCELLED: 'muted'}


def menu_visible(request):
    """«Мои проекты» in the user menu: everybody signed in while the section is on, the owner always."""
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return False
    return hosting_config.get_config().enabled or rules.is_owner(user)


# ---------------------------------------------------------------- helpers

def fail(message, status=400):
    return JsonResponse({'error': str(message)}, status=status)


def payload(request):
    """The fields of a POST: a JSON body from the page scripts or an ordinary form."""
    if (request.content_type or '').startswith('application/json'):
        try:
            data = json.loads(request.body.decode('utf-8') or '{}')
        except (ValueError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}
    return request.POST


def text(data, name, limit=300):
    value = data.get(name)
    return '' if value is None else str(value).strip()[:limit]


def wants_json(request):
    return 'application/json' in request.META.get('HTTP_ACCEPT', '')


def project_for(request, pk):
    """The project if this user may see it; for anybody else it does not exist."""
    project = get_object_or_404(HostedProject.objects.select_related('owner__user', 'current_build'), pk=pk)
    if not rules.can_view(request.user, project):
        raise Http404()
    return project


def account_of(profile):
    return GithubAccount.objects.filter(profile=profile).first()


def iso(value):
    return value.isoformat() if value else None


def short(sha):
    return (sha or '')[:7]


def status_label(project):
    return str(dict(HostedProject.STATUS).get(project.status, project.status))


def stack_label(stack):
    return str(dict(HostedProject.STACKS).get(stack, stack or ''))


def archive_until(project, config=None):
    if project.status != HostedProject.ARCHIVED or not project.archived_at:
        return None
    config = config or hosting_config.get_config()
    return (project.archived_at + timedelta(days=config.archive_days)).date()


def can_rollback(project):
    if project.kind != HostedProject.WEB:
        return False
    older = project.builds.filter(status=HostedBuild.SUCCESS)
    if project.current_build_id:
        older = older.filter(id__lt=project.current_build_id)
    return older.exists()


def build_json(build):
    duration = None
    if build.started and build.finished:
        duration = max(0, int((build.finished - build.started).total_seconds()))
    return {
        'id': build.id, 'number': build.number, 'status': build.status,
        'label': str(dict(HostedBuild.STATUS).get(build.status, build.status)),
        'tone': BUILD_TONES.get(build.status, 'muted'), 'done': build.status in HostedBuild.DONE,
        'trigger': build.trigger, 'trigger_label': str(dict(HostedBuild.TRIGGERS).get(build.trigger, build.trigger)),
        'commit': build.commit, 'short': short(build.commit), 'message': build.commit_message,
        'branch': build.branch, 'stack': build.stack, 'error': hints.error_text(build.error),
        'created': iso(build.created), 'started': iso(build.started), 'finished': iso(build.finished),
        'duration': duration, 'by': build.by.display_name if build.by_id and build.by else '',
        'hint': hints.hint(build.log, build.error) if build.status == HostedBuild.FAILED else '',
    }


def state_json(project, config=None):
    config = config or hosting_config.get_config()
    latest = project.builds.order_by('-id').first()
    until = archive_until(project, config)
    return {
        'id': project.id, 'name': project.name, 'slug': project.slug, 'kind': project.kind,
        'status': project.status, 'label': status_label(project),
        'detail': hints.error_text(project.status_detail),
        'tone': TONES.get(project.status, 'muted'),
        'changing': project.status in CHANGING or AgentCommand.objects.filter(
            project=project, kind__in=COMMANDS_IN_FLIGHT, done__isnull=True).exists(),
        'build': {'id': latest.id, 'number': latest.number, 'status': latest.status} if latest else None,
        'current_build': project.current_build_id,
        'last_commit': {'sha': project.last_commit, 'short': short(project.last_commit),
                        'message': project.last_commit_message},
        'url': hosting_config.project_url(project, config),
        'stack': project.effective_stack, 'stack_label': stack_label(project.effective_stack),
        'archived_until': iso(until), 'expires': iso(project.expires),
        'rollback': can_rollback(project),
        'busy': cosmos_busy.olympiad_running(),
    }


def check_root_dir(value):
    value = (value or '').strip().strip('/')
    if not value:
        return ''
    if len(value) > 200 or not ROOT_DIR.match(value) or any(part in ('.', '..') for part in value.split('/')):
        raise HostingError(_('Неверная папка в репозитории'))
    return value


def check_name_text(value):
    value = (value or '').strip()
    if not value:
        raise HostingError(_('Введите название'))
    if len(value) > 60:
        raise HostingError(_('Название: до 60 знаков'))
    return value


def check_stack(value, kind):
    if kind == HostedProject.APP:
        return HostedProject.POCKETBASE
    value = value or HostedProject.AUTO
    allowed = [key for key, _label in HostedProject.STACKS if key != HostedProject.POCKETBASE]
    if value not in allowed:
        raise HostingError(_('Неизвестный стек'))
    return value


def stack_choices():
    return [{'value': key, 'label': str(label)} for key, label in HostedProject.STACKS
            if key != HostedProject.POCKETBASE]


def branch_names(found):
    """github.branches may give names or dicts with "name"."""
    names = []
    for item in found or ():
        name = item.get('name') if isinstance(item, dict) else item
        if name:
            names.append(str(name))
    return names


def suggest(profile, name):
    """The default address <login>-<name>: letters other than Latin are left out of the name."""
    clean = re.sub(r'[^a-z0-9]+', '-', (name or '').lower()).strip('-')
    return rules.suggest_slug(profile, clean)


def teaches_submissions(profile):
    return HostedSubmission.objects.filter(work__block__lesson__course__in=rules.taught_courses(profile)).exists()


def strings_for_status():
    return {key: str(label) for key, label in HostedProject.STATUS}


# ---------------------------------------------------------------- pages

@login_required
@require_GET
def index(request):
    profile = request.profile
    config = hosting_config.get_config()
    owner = rules.is_owner(request.user)
    projects = list(HostedProject.objects.filter(owner=profile).select_related('owner__user', 'current_build'))
    if not config.enabled and not owner and not projects:
        raise Http404()

    result = request.GET.get('github')
    if result == 'ok':
        messages.success(request, _('GitHub подключён'))
    elif result == 'error':
        messages.error(request, text(request.GET, 'msg', 200) or _('Не удалось подключить GitHub'))

    account = account_of(profile)
    blocked = rules.is_blocked(profile)
    states = [state_json(p, config) for p in projects]
    return render(request, 'hosting/student/index.html', {
        'title': _('Проекты'),
        'projects': states,
        'reason_web': rules.can_create(profile, HostedProject.WEB),
        'reason_app': rules.can_create(profile, HostedProject.APP),
        'account': account, 'blocked': blocked,
        'admin': rules.can_admin(request.user),
        'teacher': teaches_submissions(profile),
        'domain': config.domain,
        'config': {
            'state': reverse('hosting_state', args=[0]),
            'action': reverse('hosting_action', args=[0]),
            'statuses': strings_for_status(),
            'manage': not blocked, 'restart': not blocked,
            'projects': {str(p['id']): p for p in states},
            'empty': _('Проектов нет'), 'done': _('Готово'), 'error': _('Не получилось'),
            't': {
                'rebuild': _('Пересобрать'), 'restart': _('Перезапустить'), 'stop': _('Остановить'),
                'start': _('Запустить'), 'rollback': _('Откатить'), 'delete': _('Удалить'), 'unarchive': _('Вернуть'),
            },
            'confirmDelete': _('Удалить проект вместе с базой? Это нельзя отменить.'),
            'confirmRollback': _('Вернуть прошлую рабочую сборку?'),
        },
    })


@login_required
@require_http_methods(['GET', 'POST'])
def create(request):
    profile = request.profile
    kind = HostedProject.APP if (request.POST.get('kind') or request.GET.get('kind')) == HostedProject.APP \
        else HostedProject.WEB
    reason = rules.can_create(profile, kind)
    if reason:
        if request.method == 'POST' and wants_json(request):
            return fail(reason, 403)
        messages.error(request, reason)
        return redirect('hosting_index')
    account = account_of(profile) if kind == HostedProject.WEB else None

    if request.method == 'POST':
        try:
            project = create_from(request, profile, kind, account)
        except (HostingError, github.GithubError) as error:
            if wants_json(request):
                return fail(error)
            messages.error(request, str(error))
        else:
            target = reverse('hosting_view', args=[project.id])
            if wants_json(request):
                return JsonResponse({'redirect': target})
            return redirect(target)

    config = hosting_config.get_config()
    return render(request, 'hosting/student/new.html', {
        'title': _('База для приложения') if kind == HostedProject.APP else _('Новый проект'),
        'kind': kind, 'account': account, 'domain': config.domain,
        'stacks': stack_choices(),
        'values': request.POST if request.method == 'POST' else {},
        'config': {
            'kind': kind, 'repos': reverse('hosting_repos'), 'branches': reverse('hosting_branches'),
            'detect': reverse('hosting_detect'), 'check': reverse('hosting_check_name'),
            'create': reverse('hosting_new'), 'domain': config.domain,
            'stacks': {item['value']: item['label'] for item in stack_choices()},
        },
    })


def create_from(request, profile, kind, account):
    name = check_name_text(request.POST.get('name'))
    slug = (request.POST.get('slug') or '').strip() or suggest(profile, name)
    slug = rules.check_slug(slug)
    fields = {'name': name, 'slug': slug, 'kind': kind, 'by': profile}
    if kind == HostedProject.WEB:
        if account is None:
            raise HostingError(_('Подключите GitHub'))
        full_name = (request.POST.get('repo') or '').strip()
        if not full_name:
            raise HostingError(_('Выберите репозиторий'))
        repo = github.check_repo(account, full_name)
        branch = (request.POST.get('branch') or '').strip() or repo.get('default_branch') or ''
        if not branch:
            raise HostingError(_('Выберите ветку'))
        fields.update(stack=check_stack(request.POST.get('stack'), kind), repo_full_name=repo['full_name'],
                      repo_id=repo['id'], branch=branch[:200], root_dir=check_root_dir(request.POST.get('root_dir')))
    else:
        fields['stack'] = HostedProject.POCKETBASE
    return service.create_project(profile, **fields)


@login_required
@require_GET
def view(request, pk):
    project = project_for(request, pk)
    user = request.user
    config = hosting_config.get_config()
    manage = rules.can_manage(user, project)
    own = project.owner_id == request.profile.id
    teacher = not own and rules.is_teacher_of(user, project)
    submissions = []
    if teacher or (not own and rules.can_admin(user)):
        found = HostedSubmission.objects.filter(project=project).select_related(
            'build', 'work__block__lesson__course')
        if not rules.can_admin(user):
            found = found.filter(work__block__lesson__course__in=rules.taught_courses(request.profile))
        submissions = list(found[:10])
    state = state_json(project, config)
    web = project.kind == HostedProject.WEB
    back = reverse('hosting_index')
    if not own:
        back = reverse('hosting_teacher') if teacher else reverse('hosting_admin') if rules.can_admin(user) else back
    return render(request, 'hosting/student/view.html', {
        'back': back, 'archived_until': archive_until(project, config),
        'title': project.name, 'project': project, 'state': state, 'web': web,
        'manage': manage, 'restart': rules.can_restart(user, project), 'own': own, 'teacher': teacher,
        'blocked_user': own and rules.is_blocked(request.profile),
        'submissions': submissions, 'domain': config.domain,
        'api_url': state['url'], 'admin_url': state['url'] + '_/',
        'stacks': stack_choices(),
        'config': {
            'id': project.id, 'kind': project.kind, 'web': web, 'manage': manage, 'own': own,
            'restart': rules.can_restart(user, project), 'domain': config.domain,
            'state': state, 'branch': project.branch, 'stack': project.stack, 'root_dir': project.root_dir,
            'repo': project.repo_full_name, 'statuses': strings_for_status(),
            'urls': {
                'state': reverse('hosting_state', args=[project.id]),
                'logs': reverse('hosting_logs', args=[project.id]),
                'action': reverse('hosting_action', args=[project.id]),
                'env': reverse('hosting_env', args=[project.id]),
                'settings': reverse('hosting_settings', args=[project.id]),
                'stats': reverse('hosting_stats', args=[project.id]),
                'builds': reverse('hosting_builds', args=[project.id]),
                'check': reverse('hosting_check_name'), 'branches': reverse('hosting_branches'),
                'index': reverse('hosting_index'),
            },
            'max_env': rules.MAX_ENV, 'max_value': rules.MAX_ENV_VALUE,
        },
    })


# ---------------------------------------------------------------- JSON for the creating form

def github_or_fail(request):
    account = account_of(request.profile)
    if account is None:
        return None, fail(_('Подключите GitHub'))
    return account, None


@login_required
@require_GET
def repos(request):
    account, error = github_or_fail(request)
    if error:
        return error
    try:
        found = github.repos(account, text(request.GET, 'q', 100))
    except github.GithubError as e:
        return fail(e, 502)
    keys = ('id', 'full_name', 'name', 'private', 'default_branch', 'pushed_at')
    return JsonResponse({'repos': [{key: item.get(key) for key in keys} for item in found[:50]]})


@login_required
@require_GET
def branches(request):
    account, error = github_or_fail(request)
    if error:
        return error
    full_name = text(request.GET, 'repo', 200)
    if not full_name:
        return fail(_('Выберите репозиторий'))
    try:
        found = branch_names(github.branches(account, full_name))
    except github.GithubError as e:
        return fail(e, 502)
    return JsonResponse({'branches': found})


@login_required
@require_GET
def detect(request):
    account, error = github_or_fail(request)
    if error:
        return error
    full_name, branch = text(request.GET, 'repo', 200), text(request.GET, 'branch', 200)
    if not full_name or not branch:
        return fail(_('Выберите репозиторий'))
    try:
        root_dir = check_root_dir(request.GET.get('root'))
        stack = github.detect(account, full_name, branch, root_dir)
    except (HostingError, github.GithubError) as e:
        return fail(e)
    stack = stack if stack in dict(HostedProject.STACKS) else HostedProject.AUTO
    return JsonResponse({'stack': stack, 'label': stack_label(stack)})


@login_required
@require_GET
def check_name(request):
    """?slug= checks an address (?exclude= the project being changed); ?name= suggests one for a new name."""
    config = hosting_config.get_config()
    if 'slug' not in request.GET:
        name = text(request.GET, 'name', 60)
        slug = suggest(request.profile, name) if name else ''
        return JsonResponse({'slug': slug, 'host': '%s.%s' % (slug, config.domain) if slug else ''})
    exclude = None
    try:
        pk = int(request.GET.get('exclude') or 0)
    except ValueError:
        pk = 0
    if pk:
        project = HostedProject.objects.filter(pk=pk).select_related('owner__user').first()
        if project and rules.can_manage(request.user, project):
            exclude = project.id
    try:
        slug = rules.check_slug(request.GET.get('slug'), exclude_id=exclude)
    except HostingError as e:
        return JsonResponse({'ok': False, 'error': str(e)})
    return JsonResponse({'ok': True, 'slug': slug, 'host': '%s.%s' % (slug, config.domain)})


# ---------------------------------------------------------------- JSON for the project's page

@login_required
@require_GET
def state(request, pk):
    return JsonResponse(state_json(project_for(request, pk)))


@login_required
@require_GET
def builds(request, pk):
    project = project_for(request, pk)
    found = project.builds.select_related('by__user').order_by('-id')
    try:
        before = int(request.GET.get('before') or 0)
    except ValueError:
        before = 0
    if before:
        found = found.filter(id__lt=before)
    page = list(found[:BUILDS_PAGE + 1])
    return JsonResponse({'builds': [build_json(b) for b in page[:BUILDS_PAGE]], 'more': len(page) > BUILDS_PAGE})


def number(value, default=0):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


@login_required
@require_GET
def logs(request, pk):
    """The build log (?build=, the newest build when absent) or the running container's (?runtime=1) after
    ?after= characters: {text, next, done, reset}. `reset` means the log was cut and starts over."""
    project = project_for(request, pk)
    after = number(request.GET.get('after'))
    if request.GET.get('runtime'):
        if cosmos_busy.olympiad_running():
            return JsonResponse({'error': _('Идёт олимпиада, журнал недоступен'), 'busy': True}, status=503)
        key = 'hosting:watch:%d' % project.id
        if not cache.get(key):
            service.watch_logs(project)
            cache.set(key, 1, WATCH_SECONDS)
        found, position = service.runtime_log(project, after)
        found = found or ''
        position = number(position, after + len(found))
        reset = position < after
        return JsonResponse({'text': found, 'next': position, 'done': False, 'reset': reset})

    build_id = number(request.GET.get('build'))
    builds_of = project.builds.all()
    build = builds_of.filter(id=build_id).first() if build_id else builds_of.order_by('-id').first()
    if build is None:
        return JsonResponse({'text': '', 'next': 0, 'done': True, 'reset': False, 'build': None})
    log = build.log or ''
    reset = after > len(log)
    found = log if reset else log[after:]
    return JsonResponse({'text': found, 'next': len(log), 'done': build.status in HostedBuild.DONE,
                         'reset': reset, 'build': build_json(build)})


ACTIONS = ('rebuild', 'restart', 'stop', 'start', 'rollback', 'delete', 'unarchive', 'rename')
# What is still possible in a status where the project is not running normally.
ALLOWED_IN = {
    HostedProject.ARCHIVED: ('unarchive', 'delete', 'rename'),
    HostedProject.BLOCKED: ('delete', 'rename'),
    HostedProject.DELETING: ('delete',),
}


@login_required
@require_POST
def action(request, pk):
    project = project_for(request, pk)
    data = payload(request)
    name = text(data, 'action', 20)
    if name not in ACTIONS:
        return fail(_('Неизвестное действие'))
    user, profile = request.user, request.profile
    allowed = rules.can_restart(user, project) if name == 'restart' else rules.can_manage(user, project)
    if not allowed:
        return fail(_('Нет доступа'), 403)
    if project.status in ALLOWED_IN and name not in ALLOWED_IN[project.status] and not (
            rules.can_admin(user) and project.status != HostedProject.DELETING):
        if project.status == HostedProject.DELETING:
            return fail(_('Проект удаляется'), 409)
        return fail(_('Сейчас это недоступно'), 409)
    web = project.kind == HostedProject.WEB
    try:
        if name == 'rename':
            project.name = check_name_text(data.get('name'))
            project.save(update_fields=['name', 'updated'])
        elif name == 'rebuild':
            if not web:
                return fail(_('Сейчас это недоступно'), 409)
            service.queue_build(project, trigger=HostedBuild.MANUAL, by=profile)
        elif name == 'restart':
            service.restart(project, by=profile)
        elif name == 'stop':
            service.stop(project, by=profile)
        elif name == 'start':
            service.start(project, by=profile)
        elif name == 'rollback':
            if not can_rollback(project):
                return fail(_('Нет прошлой рабочей сборки'), 409)
            service.rollback(project, by=profile)
        elif name == 'unarchive':
            if project.status != HostedProject.ARCHIVED:
                return fail(_('Сейчас это недоступно'), 409)
            service.unarchive(project, by=profile)
        elif name == 'delete':
            service.delete_project(project, by=profile)
            return JsonResponse({'ok': True, 'redirect': reverse('hosting_index')})
    except (HostingError, github.GithubError) as e:
        return fail(e)
    project.refresh_from_db()
    return JsonResponse({'ok': True, 'state': state_json(project)})


def env_json(project):
    rows = ProjectEnv.objects.filter(project=project).only('key', 'updated').order_by('key')
    return {'items': [{'key': row.key, 'updated': iso(row.updated)} for row in rows],
            'max': rules.MAX_ENV, 'max_value': rules.MAX_ENV_VALUE}


@login_required
@require_http_methods(['GET', 'POST'])
def env(request, pk):
    """Variables: names only, values never leave the site after saving. POST {op: set|delete, key, value}."""
    project = project_for(request, pk)
    if not rules.can_manage(request.user, project):
        raise Http404()
    if project.kind != HostedProject.WEB:
        return fail(_('Сейчас это недоступно'), 409)
    if request.method == 'GET':
        return JsonResponse(env_json(project))
    if project.status == HostedProject.DELETING:
        return fail(_('Проект удаляется'), 409)
    data = payload(request)
    op = text(data, 'op', 10)
    try:
        key = rules.check_env_key(text(data, 'key', 120))
        if op == 'set':
            value = data.get('value')
            value = '' if value is None else str(value)
            if len(value) > rules.MAX_ENV_VALUE:
                raise HostingError(_('Значение: до %d знаков') % rules.MAX_ENV_VALUE)
            exists = ProjectEnv.objects.filter(project=project, key=key).exists()
            if not exists and ProjectEnv.objects.filter(project=project).count() >= rules.MAX_ENV:
                raise HostingError(_('Не больше %d переменных') % rules.MAX_ENV)
            service.set_env(project, key, value)
        elif op == 'delete':
            service.delete_env(project, key)
        else:
            return fail(_('Неизвестное действие'))
        service.apply(project)
    except HostingError as e:
        return fail(e)
    answer = dict(env_json(project), ok=True)
    if rules.env_needs_build(project, key):
        try:
            service.queue_build(project, trigger=HostedBuild.SETTINGS, by=request.profile)
        except HostingError:
            pass
        else:
            project.refresh_from_db()
            answer.update(rebuilding=True, state=state_json(project))
    return JsonResponse(answer)


@login_required
@require_POST
def settings(request, pk):
    """{branch, stack, root_dir, slug}: only the given fields change. A new branch, stack or folder rebuilds the
    project; a new address only reaches the agent with "apply"."""
    project = project_for(request, pk)
    if not rules.can_manage(request.user, project):
        return fail(_('Нет доступа'), 403)
    if project.status in (HostedProject.DELETING, HostedProject.ARCHIVED):
        return fail(_('Сейчас это недоступно'), 409)
    data = payload(request)
    web = project.kind == HostedProject.WEB
    changed, rebuild = [], False
    try:
        if 'slug' in data:
            slug = rules.check_slug(text(data, 'slug', 60), exclude_id=project.id)
            if slug != project.slug:
                project.slug = slug
                changed.append('slug')
        if web and 'branch' in data:
            branch = text(data, 'branch', 200)
            if not branch:
                raise HostingError(_('Выберите ветку'))
            if branch != project.branch:
                account = account_of(project.owner)
                if account is None:
                    raise HostingError(_('Подключите GitHub'))
                if branch not in branch_names(github.branches(account, project.repo_full_name)):
                    raise HostingError(_('Нет такой ветки'))
                project.branch = branch
                changed.append('branch')
                rebuild = True
        if web and 'stack' in data:
            stack = check_stack(text(data, 'stack', 20), project.kind)
            if stack != project.stack:
                project.stack = stack
                changed.append('stack')
                rebuild = True
        if web and 'root_dir' in data:
            root_dir = check_root_dir(data.get('root_dir'))
            if root_dir != project.root_dir:
                project.root_dir = root_dir
                changed.append('root_dir')
                rebuild = True
    except (HostingError, github.GithubError) as e:
        return fail(e)
    if changed:
        project.save(update_fields=changed + ['updated'])
        try:
            if 'slug' in changed:
                service.apply(project)
            if rebuild and project.status != HostedProject.BLOCKED:
                service.queue_build(project, trigger=HostedBuild.SETTINGS, by=request.profile)
        except (HostingError, github.GithubError) as e:
            return fail(e)
        project.refresh_from_db()
    return JsonResponse({'ok': True, 'changed': changed, 'state': state_json(project),
                         'branch': project.branch, 'stack': project.stack, 'root_dir': project.root_dir})


@login_required
@require_GET
def stats(request, pk):
    project = project_for(request, pk)
    period = request.GET.get('period') or 'day'
    if period not in PERIODS:
        return fail(_('Неверный период'))
    series = hosting_stats.project_series(project, period) or {}
    return JsonResponse({'period': period, 'series': series})
