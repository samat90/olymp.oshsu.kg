"""The owner of the platform: dashboard, all projects and users, queue, settings and secrets, the agent.

Every page and action is for rules.can_admin (the developers); anybody else gets 404. Pages refresh their live part
(?fragment=1) every 30 seconds, every two minutes while an olympiad runs. Actions answer JSON with a message and,
for a row of a list, the row drawn again.
"""
import datetime
import functools
import re

import requests
from django import forms
from django.contrib import messages
from django.core.cache import cache
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_POST

from judge.models import (HostedBuild, HostedDomain, HostedProject, HostingAgent, HostingConfig, HostingQuota,
                          Profile, ProjectMetric)
from judge.utils import roles
from judge.utils.cosmos_busy import olympiad_running
from judge.utils.hosting import cloudflare, config as hosting_config, github, lifetime, rules, service, stats, sync
from judge.utils.hosting.rules import HostingError

REFRESH = 30
BUSY_REFRESH = 120
ONLINE_SECONDS = 60
LIST_LIMIT = 200
DONE_LIMIT = 50
LOG_TAIL = 64 * 1024
OLD_DOMAIN_DAYS = 30
WELL_KNOWN_TIMEOUT = 5
PERIODS = ('day', 'week', 'month')
STACKS = dict(HostedProject.STACKS)
# The look of a status, the same as on the learner's pages (hs-badge hs-tone-* of resources/hosting/hosting.css).
TONES = {
    HostedProject.RUNNING: 'ok', HostedProject.QUEUED: 'busy', HostedProject.BUILDING: 'busy',
    HostedProject.NEW: 'busy', HostedProject.DELETING: 'busy', HostedProject.ERROR: 'bad',
    HostedProject.BLOCKED: 'bad',
}
BUILD_TONES = {HostedBuild.SUCCESS: 'ok', HostedBuild.FAILED: 'bad', HostedBuild.QUEUED: 'busy',
               HostedBuild.BUILDING: 'busy'}
TABS = (
    ('dashboard', 'hosting_admin', gettext_lazy('Обзор')),
    ('projects', 'hosting_admin_projects', gettext_lazy('Проекты')),
    ('users', 'hosting_admin_users', gettext_lazy('Пользователи')),
    ('queue', 'hosting_admin_queue', gettext_lazy('Очередь')),
    ('settings', 'hosting_admin_settings', gettext_lazy('Настройки')),
)
# (low, high) of the personal limits of a project or a user.
LIMITS = {'memory_mb': (32, 262144, int), 'cpus': (0.05, 64, float), 'disk_mb': (64, 10000000, int)}


def admin_page(view):
    @functools.wraps(view)
    def checked(request, *args, **kwargs):
        if not rules.can_admin(request.user):
            raise Http404()
        return view(request, *args, **kwargs)
    return checked


def page(request, name, tab, context):
    """The whole page, or only its live part for ?fragment=1."""
    context.update(tab=tab, tabs=TABS, refresh=BUSY_REFRESH if olympiad_running() else REFRESH,
                   part='hosting/admin/parts/%s.html' % name)
    context.setdefault('config', hosting_config.get_config())
    context.setdefault('title', _('Проекты'))
    if request.GET.get('fragment'):
        return render(request, context['part'], context)
    return render(request, 'hosting/admin/%s.html' % name, context)


def int_or_404(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise Http404()


def number(raw, low, high, kind=int):
    """None for an empty field, the number within [low, high], else HostingError."""
    raw = str(raw if raw is not None else '').strip().replace(',', '.')
    if not raw:
        return None
    try:
        value = kind(raw)
    except ValueError:
        raise HostingError(_('Неверное число'))
    if value != value or not low <= value <= high:
        raise HostingError(_('Допустимо от %(low)s до %(high)s') % {'low': low, 'high': high})
    return value


def waited(since, now=None):
    if since is None:
        return ''
    seconds = max(0, int(((now or timezone.now()) - since).total_seconds()))
    if seconds < 60:
        return _('%d с') % seconds
    if seconds < 3600:
        return _('%d мин') % (seconds // 60)
    return _('%(h)d ч %(m)d мин') % {'h': seconds // 3600, 'm': seconds % 3600 // 60}


def json_error(text, status=400):
    return JsonResponse({'error': str(text)}, status=status)


# ---------------------------------------------------------------- the agent

def agent_state():
    agent = HostingAgent.objects.filter(status=HostingAgent.ACTIVE).order_by('-approved', '-id').first()
    online = bool(agent and agent.last_seen and
                  agent.last_seen > timezone.now() - datetime.timedelta(seconds=ONLINE_SECONDS))
    pending = list(HostingAgent.objects.filter(status=HostingAgent.PENDING).order_by('-created')[:10])
    return {'agent': agent, 'online': online, 'pending': pending}


def tunnel_fingerprint(config):
    """What the VM answers at https://<domain>/.well-known/olymp-agent (through the tunnel), or None."""
    key = 'hosting:well-known:%s' % config.domain
    found = cache.get(key)
    if found is None:
        try:
            response = requests.get('https://%s/.well-known/olymp-agent' % config.domain, timeout=WELL_KNOWN_TIMEOUT)
            found = response.text.strip()[:64] if response.status_code == 200 else ''
        except requests.RequestException:
            found = ''
        cache.set(key, found, REFRESH)
    return found or None


def agent_context(config):
    state = agent_state()
    state['tunnel'] = tunnel_fingerprint(config) if state['pending'] else None
    return state


# ---------------------------------------------------------------- dashboard

def top_rows(items, field):
    """Rows of a top list of stats.dashboard ({"id", "slug", "owner", "value"}) with their projects."""
    items = [item for item in items or [] if isinstance(item, dict)]
    known = {p.id: p for p in HostedProject.objects.filter(id__in=[item.get('id') for item in items])}
    rows = []
    for item in items:
        row = {'project': known.get(item.get('id')), 'slug': item.get('slug', ''), 'owner': item.get('owner', ''),
               'visits': None, 'mem': None, 'cpu': None}
        row[field] = item.get('value')
        rows.append(row)
    return rows


def resource_rows(memory, cpu):
    """The projects taking most memory, then the ones only on the processor's list, each with both figures."""
    rows = top_rows(memory, 'mem')
    by_id = {row['project'].id: row for row in rows if row['project']}
    for row in top_rows(cpu, 'cpu'):
        same = by_id.get(row['project'].id) if row['project'] else None
        if same is not None:
            same['cpu'] = row['cpu']
        else:
            rows.append(row)
    return rows


def figures():
    data = stats.dashboard() or {}
    builds = data.get('builds') or {}
    return {
        'projects': data.get('projects') or 0,
        'users': data.get('users') or 0,
        'awake': data.get('awake') or 0,
        'sleeping': data.get('sleeping') or 0,
        'today': {'ok': builds.get('today_ok') or 0, 'failed': builds.get('today_failed') or 0},
        'week': {'ok': builds.get('week_ok') or 0, 'failed': builds.get('week_failed') or 0},
        'top_visits': top_rows(data.get('top_visits'), 'visits'),
        'top_resources': resource_rows(data.get('top_memory'), data.get('top_cpu')),
        'warnings': [str(w.get('text', '')) if isinstance(w, dict) else str(w) for w in data.get('warnings') or []],
    }


@admin_page
@require_GET
def dashboard(request):
    config = hosting_config.get_config()
    from judge.views.hosting.agent import last_vm_report
    context = {'figures': figures(), 'config': config, 'next': request.path, 'vm_report': last_vm_report()}
    context.update(agent_context(config))
    return page(request, 'dashboard', 'dashboard', context)


@admin_page
@require_GET
def metrics(request):
    period = request.GET.get('period')
    period = period if period in PERIODS else 'day'
    data = dict(stats.vm_series(period) or {})
    data['period'] = period
    if not data.get('mem_total') or not data.get('disk_total'):
        agent = agent_state()['agent']
        last = (agent.last_metrics or {}) if agent else {}
        last = last.get('vm', last)
        data['mem_total'] = data.get('mem_total') or last.get('mem_total') or 0
        data['disk_total'] = data.get('disk_total') or last.get('disk_total') or 0
    return JsonResponse(data)


# ---------------------------------------------------------------- projects

def platform_limits(config, quota, developer, app=False):
    if developer:
        return {'memory_mb': None, 'cpus': None, 'disk_mb': None}
    return {
        'memory_mb': (quota and quota.memory_mb) or (config.app_memory_mb if app else config.memory_mb),
        'cpus': (quota and quota.cpus) or config.cpus,
        'disk_mb': (quota and quota.disk_mb) or config.disk_mb,
    }


def project_list():
    last_build = HostedBuild.objects.filter(project=OuterRef('pk')).order_by('-id')
    last_metric = ProjectMetric.objects.filter(project=OuterRef('pk')).order_by('-time')
    return HostedProject.objects.select_related('owner__user').prefetch_related('domains').annotate(
        build_number=Subquery(last_build.values('number')[:1]),
        build_status=Subquery(last_build.values('status')[:1]),
        build_time=Subquery(last_build.values('created')[:1]),
        metric_mem=Subquery(last_metric.values('mem')[:1]),
        metric_cpu=Subquery(last_metric.values('cpu')[:1]),
    )


def decorate(projects, config):
    """Adds what a row shows: the address and the limits the project gets without its own."""
    projects = list(projects)
    owners = {p.owner_id for p in projects}
    quotas = {q.profile_id: q for q in HostingQuota.objects.filter(profile_id__in=owners)}
    for p in projects:
        p.host = hosting_config.project_host(p, config)
        p.tone = TONES.get(p.status, 'muted')
        p.developer = rules.is_owner(p.owner.user)
        p.base_limits = platform_limits(config, quotas.get(p.owner_id), p.developer, p.kind == HostedProject.APP)
        stack = p.effective_stack
        p.stack_label = '' if stack == HostedProject.AUTO else STACKS.get(stack, stack)
        p.has_database = p.kind == HostedProject.WEB and p.effective_stack != HostedProject.STATIC
    return projects


def project_row(request, project_id):
    config = hosting_config.get_config()
    found = decorate(project_list().filter(pk=project_id), config)
    if not found:
        return ''
    return render_to_string('hosting/admin/parts/project_row.html',
                            {'p': found[0], 'config': config, 'today': timezone.localdate()}, request)


@admin_page
@require_GET
def projects(request):
    config = hosting_config.get_config()
    query = (request.GET.get('q') or '').strip()[:100]
    status = request.GET.get('status') or ''
    found = project_list()
    if query:
        found = found.filter(Q(name__icontains=query) | Q(slug__icontains=query) |
                             Q(owner__user__username__icontains=query) | Q(repo_full_name__icontains=query) |
                             Q(domains__domain__icontains=query)).distinct()
    if status in dict(HostedProject.STATUS):
        found = found.filter(status=status)
    else:
        status = ''
    total = found.count()
    return page(request, 'projects', 'projects', {
        'rows': decorate(found.order_by('-created')[:LIST_LIMIT], config), 'total': total, 'limit': LIST_LIMIT,
        'query': query, 'status': status, 'statuses': HostedProject.STATUS, 'config': config,
        'today': timezone.localdate(),
    })


def by(request):
    return request.profile


def do_command(name):
    def run(request, project):
        getattr(service, name)(project, by=by(request))
        return _('Команда отправлена')
    return run


def do_rebuild(request, project):
    service.queue_build(project, trigger=HostedBuild.MANUAL, by=by(request))
    return _('Сборка в очереди')


def do_delete(request, project):
    service.delete_project(project, by=by(request))
    return _('Проект удаляется')


def do_block(request, project):
    reason = ' '.join((request.POST.get('reason') or '').split())[:300]
    if not reason:
        raise HostingError(_('Укажите причину'))
    service.block(project, reason, by=by(request))
    return _('Заблокирован')


def do_unblock(request, project):
    service.unblock(project, by=by(request))
    return _('Разблокирован')


def next_semester(base):
    """The end of the semester after the one `base` is in."""
    today = timezone.localdate()
    end = lifetime.semester_end(lifetime.semester_end(today) + datetime.timedelta(days=1))
    while end <= base:
        end = lifetime.semester_end(end + datetime.timedelta(days=1))
    return end


def do_extend(request, project):
    today = timezone.localdate()
    base = max(today, project.expires or today)
    if request.POST.get('semester'):
        until = next_semester(base)
    elif (request.POST.get('date') or '').strip():
        try:
            until = datetime.date.fromisoformat(request.POST['date'].strip())
        except ValueError:
            raise HostingError(_('Неверная дата'))
        if until < today:
            raise HostingError(_('Дата уже прошла'))
    else:
        days = number(request.POST.get('days'), 1, 3650)
        if days is None:
            raise HostingError(_('Укажите число дней или дату'))
        until = base + datetime.timedelta(days=days)
    project.expires = until
    project.save(update_fields=['expires'])
    return _('Работает до %s') % until.strftime('%d.%m.%Y')


def do_keep(request, project):
    project.keep = request.POST.get('value') == '1'
    project.kept_by = by(request) if project.keep else None
    project.save(update_fields=['keep', 'kept_by'])
    return _('Не удалится в конце семестра') if project.keep else _('Удалится в конце семестра')


def do_always_on(request, project):
    project.always_on = request.POST.get('value') == '1'
    project.save(update_fields=['always_on'])
    service.apply(project)
    return _('Работает всегда') if project.always_on else _('Засыпает без посещений')


def read_limits(request):
    return {name: number(request.POST.get(name), low, high, kind) for name, (low, high, kind) in LIMITS.items()}


def do_limits(request, project):
    for name, value in read_limits(request).items():
        setattr(project, name, value)
    project.save(update_fields=list(LIMITS))
    service.apply(project)
    return _('Лимиты сохранены')


def do_domain_add(request, project):
    domain = rules.check_domain(request.POST.get('domain'))
    config = hosting_config.get_config()
    own = hosting_config.domains(config) + [request.get_host().split(':')[0].lower()]
    if any(domain == d or domain.endswith('.' + d) for d in own if d):
        raise HostingError(_('Этот домен нельзя привязать'))
    if HostedDomain.objects.filter(domain=domain).exists():
        raise HostingError(_('Домен уже привязан'))
    row = HostedDomain.objects.create(project=project, domain=domain, added_by=by(request))
    row.dns_status = cloudflare.add_custom_domain(domain)[:200]
    row.save(update_fields=['dns_status'])
    service.apply(project)
    return '%s: %s' % (domain, row.dns_status)


def do_domain_remove(request, project):
    row = get_object_or_404(HostedDomain, pk=int_or_404(request.POST.get('domain')), project=project)
    domain = row.domain
    row.delete()
    status = cloudflare.remove_custom_domain(domain)
    service.apply(project)
    return _('Домен убран') if status == 'ok' else '%s: %s' % (domain, status)


def do_restore_db(request, project):
    service.restore_db(project, by=by(request))
    return _('База восстанавливается из ночной копии')


def do_cancel_build(request, project):
    build = get_object_or_404(HostedBuild.objects.defer('log'), pk=int_or_404(request.POST.get('build')),
                              project=project)
    if build.status not in (HostedBuild.QUEUED, HostedBuild.BUILDING):
        raise HostingError(_('Сборка уже закончилась'))
    service.command(project, 'cancel', {'build': build.id})
    build.status = HostedBuild.CANCELLED
    build.finished = timezone.now()
    build.save(update_fields=['status', 'finished'])
    others = HostedBuild.objects.filter(project=project, status__in=(HostedBuild.QUEUED, HostedBuild.BUILDING))
    if project.status in (HostedProject.QUEUED, HostedProject.BUILDING) and not others.exists():
        project.status = HostedProject.RUNNING if project.current_build_id else HostedProject.NEW
        project.save(update_fields=['status'])
    return _('Сборка отменена')


ACTIONS = {
    'stop': do_command('stop'), 'start': do_command('start'), 'restart': do_command('restart'),
    'rollback': do_command('rollback'), 'unarchive': do_command('unarchive'),
    'rebuild': do_rebuild, 'delete': do_delete, 'block': do_block, 'unblock': do_unblock, 'extend': do_extend,
    'keep': do_keep, 'always_on': do_always_on, 'limits': do_limits, 'domain_add': do_domain_add,
    'domain_remove': do_domain_remove, 'restore_db': do_restore_db, 'cancel_build': do_cancel_build,
}


@admin_page
@require_POST
def action(request):
    project = get_object_or_404(HostedProject.objects.select_related('owner__user'),
                                pk=int_or_404(request.POST.get('project')))
    handler = ACTIONS.get(request.POST.get('action'))
    if handler is None:
        return json_error(_('Неизвестное действие'))
    try:
        message = handler(request, project)
    except HostingError as error:
        return json_error(error)
    return JsonResponse({'ok': True, 'message': message, 'row': project_row(request, project.id)})


# ---------------------------------------------------------------- users

def annotated_profiles():
    projects = HostedProject.objects.filter(owner=OuterRef('pk')).values('owner').annotate(n=Count('id')).values('n')
    return Profile.objects.select_related('user').annotate(
        project_count=Coalesce(Subquery(projects, output_field=IntegerField()), Value(0)))


def user_list(query):
    found = annotated_profiles()
    if query:
        found = found.filter(Q(user__username__icontains=query) | Q(user__first_name__icontains=query) |
                             Q(user__last_name__icontains=query) | Q(username_display_override__icontains=query))
    else:
        found = found.filter(Q(project_count__gt=0) | Q(hosting_quota__isnull=False))
    return found.order_by('-project_count', 'user__username')


def decorate_users(profiles, config):
    profiles = list(profiles)
    quotas = {q.profile_id: q for q in HostingQuota.objects.filter(profile__in=profiles)}
    for p in profiles:
        p.quota = quotas.get(p.id)
        p.developer = roles.is_developer(p.user)
        if p.developer:
            p.base_projects = None
        else:
            p.base_projects = config.teacher_quota if p.is_teacher else config.default_quota
        p.allowed = None if p.developer else (
            p.quota.projects if p.quota and p.quota.projects is not None else p.base_projects)
        p.base_limits = platform_limits(config, None, p.developer)
        p.full_name = ' '.join(x for x in (p.user.first_name, p.user.last_name) if x)
    return profiles


def user_row(request, profile_id):
    config = hosting_config.get_config()
    found = decorate_users(annotated_profiles().filter(pk=profile_id), config)
    if not found:
        return ''
    return render_to_string('hosting/admin/parts/user_row.html', {'u': found[0], 'config': config}, request)


@admin_page
@require_GET
def users(request):
    config = hosting_config.get_config()
    query = (request.GET.get('q') or '').strip()[:100]
    found = user_list(query)
    total = found.count()
    return page(request, 'users', 'users', {
        'rows': decorate_users(found[:LIST_LIMIT], config), 'total': total, 'limit': LIST_LIMIT, 'query': query,
        'config': config,
    })


USER_ACTIONS = ('quota', 'limits', 'block', 'unblock')


def live_projects(profile):
    return HostedProject.objects.filter(owner=profile).exclude(
        status__in=(HostedProject.DELETING, HostedProject.ARCHIVED))


@admin_page
@require_POST
def user_action(request):
    profile = get_object_or_404(Profile.objects.select_related('user'), pk=int_or_404(request.POST.get('user')))
    name = request.POST.get('action')
    if name not in USER_ACTIONS:
        return json_error(_('Неизвестное действие'))
    quota, _created = HostingQuota.objects.get_or_create(profile=profile)
    try:
        if name == 'quota':
            quota.projects = number(request.POST.get('projects'), 0, 1000)
            quota.save(update_fields=['projects', 'updated'])
            message = _('Квота сохранена')
        elif name == 'limits':
            for field, value in read_limits(request).items():
                setattr(quota, field, value)
            quota.save(update_fields=list(LIMITS) + ['updated'])
            for project in live_projects(profile):
                service.apply(project)
            message = _('Лимиты сохранены')
        elif name == 'block':
            if roles.is_developer(profile.user):
                raise HostingError(_('Этого пользователя нельзя заблокировать'))
            # The same form of the reason as service.block keeps in the projects, so unblocking finds them.
            reason = ' '.join((request.POST.get('reason') or '').split())[:300]
            if not reason:
                raise HostingError(_('Укажите причину'))
            quota.blocked, quota.blocked_reason = True, reason
            quota.save(update_fields=['blocked', 'blocked_reason', 'updated'])
            for project in live_projects(profile).exclude(status=HostedProject.BLOCKED):
                service.block(project, reason, by=by(request))
            message = _('Заблокирован')
        else:
            # Only the projects blocked together with the user; one blocked on its own (abuse) stays blocked.
            if quota.blocked:
                for project in HostedProject.objects.filter(owner=profile, status=HostedProject.BLOCKED,
                                                            blocked_reason=quota.blocked_reason):
                    service.unblock(project, by=by(request))
            quota.blocked, quota.blocked_reason = False, ''
            quota.save(update_fields=['blocked', 'blocked_reason', 'updated'])
            message = _('Разблокирован')
    except HostingError as error:
        return json_error(error)
    return JsonResponse({'ok': True, 'message': message, 'row': user_row(request, profile.id)})


# ---------------------------------------------------------------- queue

@admin_page
@require_GET
def queue(request):
    log_id = request.GET.get('log')
    if log_id:
        build = get_object_or_404(HostedBuild, pk=int_or_404(log_id))
        return JsonResponse({'log': build.log[-LOG_TAIL:], 'error': build.error})
    now = timezone.now()
    builds = HostedBuild.objects.defer('log').select_related('project__owner__user')
    active = list(builds.filter(status__in=(HostedBuild.QUEUED, HostedBuild.BUILDING)).order_by('id'))
    active.sort(key=lambda b: b.status != HostedBuild.BUILDING)
    for build in active:
        build.tone = BUILD_TONES.get(build.status, 'muted')
        build.waited = waited(build.started if build.status == HostedBuild.BUILDING and build.started
                              else build.created, now)
    done = list(builds.filter(status__in=HostedBuild.DONE).order_by('-id')[:DONE_LIMIT])
    for build in done:
        build.tone = BUILD_TONES.get(build.status, 'muted')
        build.took = waited(build.started, build.finished) if build.started and build.finished else ''
    return page(request, 'queue', 'queue', {'active': active, 'done': done})


# ---------------------------------------------------------------- settings

DOMAIN_FIELDS = ('domain', 'old_domain', 'old_domain_until', 'tunnel_service', 'cf_account_id', 'cf_tunnel_id',
                 'cf_tunnel_name')
URL = re.compile(r'^https?://[A-Za-z0-9.\-]+(:\d{1,5})?(/\S*)?$')
SERVICE = re.compile(r'^https?://[A-Za-z0-9.\-]+(:\d{1,5})?/?$')
HOST = re.compile(r'^[A-Za-z0-9.\-:]{1,120}$')
CF_ID = re.compile(r'^[0-9a-f]{32}$|^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
TUNNEL_NAME = re.compile(r'^[A-Za-z0-9._-]{1,64}$')
MONTH_DAY = re.compile(r'^(\d\d)-(\d\d)$')
RANGES = {
    'default_quota': (0, 1000), 'teacher_quota': (0, 1000), 'memory_mb': (32, 262144), 'cpus': (0.05, 64),
    'disk_mb': (64, 10000000), 'app_memory_mb': (16, 262144), 'build_minutes': (1, 180), 'sleep_minutes': (1, 1440),
    'max_awake': (1, 1000), 'rate_limit': (1, 100000), 'archive_days': (0, 3650),
}
# The groups of fields on the page.
GROUPS = (
    (gettext_lazy('Раздел'), ('enabled',)),
    (gettext_lazy('Домен и сеть'), ('domain', 'old_domain', 'old_domain_until', 'site_urls', 'vm_address')),
    (gettext_lazy('Cloudflare'), ('cf_account_id', 'cf_tunnel_id', 'cf_tunnel_name', 'tunnel_service')),
    (gettext_lazy('Квоты и лимиты'), ('default_quota', 'teacher_quota', 'memory_mb', 'cpus', 'disk_mb',
                                      'app_memory_mb')),
    (gettext_lazy('Работа'), ('build_minutes', 'sleep_minutes', 'max_awake', 'rate_limit')),
    (gettext_lazy('Срок жизни'), ('fall_end', 'spring_end', 'archive_days')),
)


class ConfigForm(forms.ModelForm):
    old_domain_until = forms.DateTimeField(
        label=gettext_lazy('Прежний домен работает до'), required=False,
        input_formats=['%Y-%m-%dT%H:%M', '%Y-%m-%d'],
        widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'))

    class Meta:
        model = HostingConfig
        exclude = ('updated',)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.setdefault('class', 'st-input')
            if name in RANGES:
                field.widget.attrs.update(min=RANGES[name][0], max=RANGES[name][1])
            if name == 'cpus':
                field.widget.attrs['step'] = '0.05'
        # The page fills the old domain and its end in when the domain is changed (resources/hosting/admin.js).
        self.fields['domain'].widget.attrs.update({'data-prev': self.instance.domain, 'data-days': OLD_DOMAIN_DAYS})

    def clean_domain(self):
        try:
            return rules.check_domain(self.cleaned_data.get('domain'))
        except HostingError as error:
            raise forms.ValidationError(str(error))

    def clean_old_domain(self):
        value = (self.cleaned_data.get('old_domain') or '').strip()
        if not value:
            return ''
        try:
            return rules.check_domain(value)
        except HostingError as error:
            raise forms.ValidationError(str(error))

    def clean_site_urls(self):
        urls = (self.cleaned_data.get('site_urls') or '').split()
        if not urls:
            raise forms.ValidationError(_('Укажите хотя бы один адрес'))
        for url in urls:
            if not URL.match(url):
                raise forms.ValidationError(_('Неверный адрес: %s') % url)
        return ' '.join(url.rstrip('/') for url in urls)

    def clean_vm_address(self):
        value = (self.cleaned_data.get('vm_address') or '').strip()
        if not HOST.match(value):
            raise forms.ValidationError(_('Неверный адрес'))
        return value

    def clean_tunnel_service(self):
        value = (self.cleaned_data.get('tunnel_service') or '').strip().rstrip('/')
        if not SERVICE.match(value):
            raise forms.ValidationError(_('Неверный адрес'))
        return value

    def clean_cf_account_id(self):
        return self.cf_id('cf_account_id')

    def clean_cf_tunnel_id(self):
        return self.cf_id('cf_tunnel_id')

    def cf_id(self, name):
        value = (self.cleaned_data.get(name) or '').strip().lower()
        if value and not CF_ID.match(value):
            raise forms.ValidationError(_('Неверный код'))
        return value

    def clean_cf_tunnel_name(self):
        value = (self.cleaned_data.get('cf_tunnel_name') or '').strip()
        if not TUNNEL_NAME.match(value):
            raise forms.ValidationError(_('Неверное имя'))
        return value

    def month_day(self, name):
        value = (self.cleaned_data.get(name) or '').strip()
        match = MONTH_DAY.match(value)
        try:
            if not match:
                raise ValueError(value)
            datetime.date(2000, int(match.group(1)), int(match.group(2)))
        except ValueError:
            raise forms.ValidationError(_('Формат ММ-ДД'))
        return value

    def clean_fall_end(self):
        return self.month_day('fall_end')

    def clean_spring_end(self):
        return self.month_day('spring_end')

    def clean(self):
        data = super().clean()
        for name, (low, high) in RANGES.items():
            value = data.get(name)
            if value is not None and not low <= value <= high:
                self.add_error(name, _('Допустимо от %(low)s до %(high)s') % {'low': low, 'high': high})
        if data.get('old_domain') and data.get('old_domain') == data.get('domain'):
            data['old_domain'] = ''
            data['old_domain_until'] = None
        return data


# Secrets of the GitHub App and the Cloudflare token: (key in the secrets file, title, check of the value).
SECRETS = (
    (hosting_config.GITHUB_APP_ID, 'App ID', re.compile(r'^\d{1,12}$')),
    (hosting_config.GITHUB_APP_SLUG, 'App slug', re.compile(r'^[a-z0-9][a-z0-9-]{0,99}$')),
    (hosting_config.GITHUB_CLIENT_ID, 'Client ID', re.compile(r'^[A-Za-z0-9._-]{1,100}$')),
    (hosting_config.GITHUB_CLIENT_SECRET, 'Client secret', re.compile(r'^[A-Za-z0-9._-]{8,200}$')),
    (hosting_config.GITHUB_WEBHOOK_SECRET, 'Webhook secret', re.compile(r'^\S{8,200}$')),
    (hosting_config.GITHUB_PRIVATE_KEY, 'Private key (.pem)', None),
    (hosting_config.CLOUDFLARE_TOKEN, 'Cloudflare API token', re.compile(r'^[A-Za-z0-9_-]{20,200}$')),
)
SECRET_NAMES = tuple(key for key, _title, _check in SECRETS)
PEM_LIMIT = 16 * 1024


@sensitive_variables()
def read_secrets(request):
    """The changed secrets {key: value or '' to remove}, or HostingError."""
    changed = {}
    for key, title, check in SECRETS:
        if request.POST.get('forget_' + key):
            changed[key] = ''
            continue
        value = (request.POST.get(key) or '').strip()
        upload = request.FILES.get(key + '_file') if key == hosting_config.GITHUB_PRIVATE_KEY else None
        if upload is not None:
            if upload.size > PEM_LIMIT:
                raise HostingError(_('%s: файл слишком большой') % title)
            try:
                value = upload.read().decode('utf-8').strip()
            except UnicodeDecodeError:
                raise HostingError(_('%s: это не файл .pem') % title)
        if not value:
            continue
        if key == hosting_config.GITHUB_PRIVATE_KEY:
            if len(value) > PEM_LIMIT or '-----BEGIN' not in value or 'PRIVATE KEY-----' not in value:
                raise HostingError(_('%s: это не закрытый ключ .pem') % title)
            value = value.replace('\r\n', '\n') + '\n'
        elif not check.match(value):
            raise HostingError(_('%s: неверное значение') % title)
        changed[key] = value
    return changed


def secret_states():
    return [{'key': key, 'title': title, 'set': bool(hosting_config.secret(key)),
             'pem': key == hosting_config.GITHUB_PRIVATE_KEY} for key, title, _check in SECRETS]


def github_urls(request):
    base = 'https://%s' % request.get_host()
    return {'callback': base + reverse('hosting_github_callback'), 'webhook': base + reverse('hosting_github_webhook')}


def sync_lines(config):
    try:
        return cloudflare.sync_domain(config)
    except cloudflare.CloudflareError as error:
        return [str(error)]


def settings_page(request, form, lines=None):
    return page(request, 'settings', 'settings', {
        'form': form, 'groups': GROUPS, 'secrets': secret_states(), 'github': github_urls(request),
        'lines': lines, 'cloudflare_ready': cloudflare.configured(), 'old_days': OLD_DOMAIN_DAYS,
    })


def save_config(request, form):
    """Saves the settings; returns the lines of the tunnel's update when the domain changed, else None."""
    previous = HostingConfig.objects.get(pk=hosting_config.get_config().pk)
    config = form.save(commit=False)
    if config.domain != previous.domain:
        if not config.old_domain:
            config.old_domain = previous.domain
        if config.old_domain and not config.old_domain_until:
            config.old_domain_until = timezone.now() + datetime.timedelta(days=OLD_DOMAIN_DAYS)
    if config.old_domain == config.domain:
        config.old_domain, config.old_domain_until = '', None
    config.save()
    hosting_config.forget()
    service.push_config()
    changed = any(getattr(config, name) != getattr(previous, name) for name in DOMAIN_FIELDS)
    if changed and cloudflare.configured():
        return sync_lines(config)
    return None


@sensitive_post_parameters(*SECRET_NAMES)
@admin_page
def settings(request):
    config = hosting_config.get_config()
    instance = HostingConfig.objects.get(pk=config.pk)
    if request.method != 'POST':
        return settings_page(request, ConfigForm(instance=instance))
    what = request.POST.get('action')
    if what == 'save':
        form = ConfigForm(request.POST, instance=instance)
        if not form.is_valid():
            messages.error(request, _('Исправьте поля с ошибками'))
            return settings_page(request, form)
        lines = save_config(request, form)
        messages.success(request, _('Сохранено'))
        if lines is not None:
            return settings_page(request, ConfigForm(instance=HostingConfig.objects.get(pk=config.pk)), lines)
    elif what == 'secrets':
        try:
            changed = read_secrets(request)
        except HostingError as error:
            messages.error(request, str(error))
        else:
            if changed:
                try:
                    hosting_config.set_secrets(changed)
                except OSError as error:
                    messages.error(request, _('Не удалось сохранить файл настроек: %s') % error)
                else:
                    messages.success(request, _('Сохранено'))
    elif what == 'check_cloudflare':
        ok, text = cloudflare.check_token()
        (messages.success if ok else messages.error)(request, text)
    elif what == 'check_github':
        ok, text = github.check_app()
        (messages.success if ok else messages.error)(request, text)
    elif what == 'sync':
        hosting_config.forget()
        return settings_page(request, ConfigForm(instance=instance), sync_lines(hosting_config.get_config()))
    return redirect(request.path)


# ---------------------------------------------------------------- agent

def safe_next(request):
    target = request.POST.get('next') or ''
    allowed = {reverse('hosting_admin'), reverse('hosting_admin_agent')}
    return target if target in allowed else reverse('hosting_admin_agent')


@admin_page
def agent(request):
    if request.method == 'POST':
        record = get_object_or_404(HostingAgent, pk=int_or_404(request.POST.get('agent')))
        what = request.POST.get('action')
        try:
            if what == 'approve' and record.status == HostingAgent.PENDING:
                # The fingerprint the owner saw: a newer request of another key is not approved by mistake.
                sync.approve(record, fingerprint=request.POST.get('fingerprint') or None)
                messages.success(request, _('Агент подключён'))
            elif what in ('reject', 'revoke') and record.status != HostingAgent.REVOKED:
                sync.revoke(record)
                messages.success(request, _('Агент отключён'))
            else:
                messages.error(request, _('Неизвестное действие'))
        except HostingError as error:
            messages.error(request, str(error))
        return redirect(safe_next(request))
    config = hosting_config.get_config()
    context = {'config': config, 'next': request.path,
               'revoked': HostingAgent.objects.filter(status=HostingAgent.REVOKED).order_by('-id')[:5]}
    context.update(agent_context(config))
    return page(request, 'agent', 'dashboard', context)
