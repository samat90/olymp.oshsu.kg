"""Figures of «Проекты»: stored from the agent's "metrics" events, read by the dashboard and the project pages.

The agent sends the VM and every project once a minute. The VM is kept minute by minute (HostingMetric), projects
in ten-minute rows (ProjectMetric): visits are added up, CPU and memory averaged over the minutes of the row, disk
is the latest value. Both are kept for KEEP_DAYS. Series are averaged in the database into at most ~MAX_POINTS
points, so a month of minutes costs one grouped query.
"""
from datetime import datetime, timedelta, timezone as dt_timezone

from django.db.models import Avg, BigIntegerField, Count, F, Func, Max, Q, Sum
from django.utils import timezone
from django.utils.translation import gettext as _

BUCKET = 600                      # seconds in one ProjectMetric row
KEEP_DAYS = 31
MAX_POINTS = 144
PERIODS = {'day': timedelta(days=1), 'week': timedelta(days=7), 'month': timedelta(days=30)}
DISK_WARN = 85                    # percent of the VM disk
MEMORY_WARN = 90                  # percent of the VM memory, on average over MEMORY_WINDOW
MEMORY_WINDOW = timedelta(minutes=10)
AGENT_OFFLINE = timedelta(minutes=3)
TOP = 5
INT_MAX = 2 ** 31 - 1


class Slot(Func):
    """The number of the `step`-second interval a time falls in (PostgreSQL)."""
    output_field = BigIntegerField()

    def __init__(self, expression, step):
        super().__init__(expression, step=int(step))

    def as_sql(self, compiler, connection, **extra):
        extra['template'] = 'CAST(FLOOR(EXTRACT(EPOCH FROM %%(expressions)s) / %d) AS BIGINT)' % self.extra['step']
        return super().as_sql(compiler, connection, **extra)


def number(value, integer=False):
    """A non-negative figure from the agent; anything else counts as 0."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return 0
    if value != value or value < 0:     # NaN
        return 0
    return min(int(round(value)), INT_MAX) if integer else min(value, 1e9)


def bucket_of(moment):
    """The start of the ten-minute row a moment belongs to."""
    return datetime.fromtimestamp(int(moment.timestamp()) // BUCKET * BUCKET, tz=dt_timezone.utc)


def ingest(agent, payload):
    """Saves one "metrics" event: a HostingMetric row, ten-minute ProjectMetric rows, last visits, agent figures."""
    from judge.models import HostedProject, HostingMetric, ProjectMetric
    now = timezone.now()
    vm = payload.get('vm') if isinstance(payload.get('vm'), dict) else {}
    figures = {key: number(vm.get(key), integer=True) for key in
               ('mem_used', 'mem_total', 'disk_used', 'disk_total', 'awake', 'sleeping')}
    figures['awake'] = min(figures['awake'], 32767)
    figures['sleeping'] = min(figures['sleeping'], 32767)
    figures['cpu'] = round(number(vm.get('cpu')), 2)
    HostingMetric.objects.create(time=now, **figures)
    agent.last_metrics = dict(figures, time=now.isoformat())
    agent.save(update_fields=['last_metrics'])

    raw = payload.get('projects') if isinstance(payload.get('projects'), dict) else {}
    wanted = {}
    for key, values in raw.items():
        if str(key).isdigit() and isinstance(values, dict):
            wanted[int(key)] = values
    if not wanted:
        return
    known = set(HostedProject.objects.filter(id__in=wanted).values_list('id', flat=True))
    start = bucket_of(now)
    # Minutes of this row so far, this one included: the running average of CPU and memory is weighted by them
    # (a project missing from a minute counts as idle in it).
    minutes = max(HostingMetric.objects.filter(time__gte=start, time__lte=now).count(), 1)
    rows = {row.project_id: row for row in ProjectMetric.objects.filter(project_id__in=known, time=start)}
    new, changed, visited = [], [], []
    for project_id in known:
        values = wanted[project_id]
        visits = number(values.get('visits'), integer=True)
        cpu, mem, disk = number(values.get('cpu')), number(values.get('mem')), number(values.get('disk'), True)
        if visits:
            visited.append(project_id)
        row = rows.get(project_id)
        if row is None:
            # The row starts now: the minutes before it in this interval had nothing.
            new.append(ProjectMetric(project_id=project_id, time=start, visits=visits, cpu=round(cpu / minutes, 3),
                                     mem=int(round(mem / minutes)), disk=disk))
            continue
        row.visits = min(row.visits + visits, INT_MAX)
        row.cpu = round(row.cpu + (cpu - row.cpu) / minutes, 3)
        row.mem = max(int(round(row.mem + (mem - row.mem) / minutes)), 0)
        row.disk = disk
        changed.append(row)
    if new:
        ProjectMetric.objects.bulk_create(new, ignore_conflicts=True)
    if changed:
        ProjectMetric.objects.bulk_update(changed, ['visits', 'cpu', 'mem', 'disk'])
    if visited:
        HostedProject.objects.filter(id__in=visited).update(last_visit=now)


def period_span(period):
    return PERIODS.get(period, PERIODS['day'])


def period_step(period):
    """Seconds in one point of a series: a whole number of ten-minute rows."""
    seconds = int(period_span(period).total_seconds())
    rows = -(-seconds // (MAX_POINTS * BUCKET))
    return rows * BUCKET


def slot_time(slot, step):
    return datetime.fromtimestamp(int(slot) * step, tz=dt_timezone.utc).isoformat()


def percent(part, whole):
    return round(100.0 * part / whole, 1) if whole else 0.0


def vm_series(period):
    """VM load for 'day' | 'week' | 'month': {"t": [...iso], "cpu": [...], "mem": [...], "disk": [...]} averaged into
    at most ~150 points; mem and disk in percent, also in MB ("mem_mb", "disk_mb") with the totals."""
    from judge.models import HostingMetric
    step = period_step(period)
    since = timezone.now() - period_span(period)
    rows = HostingMetric.objects.filter(time__gte=since).annotate(slot=Slot(F('time'), step)).values('slot') \
        .annotate(cpu=Avg('cpu'), mem_used=Avg('mem_used'), mem_total=Max('mem_total'), disk_used=Avg('disk_used'),
                  disk_total=Max('disk_total'), awake=Avg('awake'), sleeping=Avg('sleeping')).order_by('slot')
    series = {'period': period if period in PERIODS else 'day', 'step': step, 't': [], 'cpu': [], 'mem': [],
              'disk': [], 'mem_mb': [], 'disk_mb': [], 'awake': [], 'sleeping': [], 'mem_total': 0, 'disk_total': 0}
    for row in rows:
        series['t'].append(slot_time(row['slot'], step))
        series['cpu'].append(round(row['cpu'] or 0, 1))
        series['mem'].append(percent(row['mem_used'] or 0, row['mem_total']))
        series['disk'].append(percent(row['disk_used'] or 0, row['disk_total']))
        series['mem_mb'].append(int(round(row['mem_used'] or 0)))
        series['disk_mb'].append(int(round(row['disk_used'] or 0)))
        series['awake'].append(round(row['awake'] or 0, 1))
        series['sleeping'].append(round(row['sleeping'] or 0, 1))
        series['mem_total'], series['disk_total'] = row['mem_total'] or 0, row['disk_total'] or 0
    return series


def project_series(project, period):
    """The same for one project: visits (added up per point), cpu (percent of one core) and mem, disk (MB)."""
    from judge.models import ProjectMetric
    step = period_step(period)
    since = bucket_of(timezone.now() - period_span(period))
    rows = ProjectMetric.objects.filter(project=project, time__gte=since).annotate(slot=Slot(F('time'), step)) \
        .values('slot').annotate(visits=Sum('visits'), cpu=Avg('cpu'), mem=Avg('mem'), disk=Max('disk')) \
        .order_by('slot')
    series = {'period': period if period in PERIODS else 'day', 'step': step, 't': [], 'visits': [], 'cpu': [],
              'mem': [], 'disk': []}
    for row in rows:
        series['t'].append(slot_time(row['slot'], step))
        series['visits'].append(row['visits'] or 0)
        series['cpu'].append(round(row['cpu'] or 0, 1))
        series['mem'].append(int(round(row['mem'] or 0)))
        series['disk'].append(row['disk'] or 0)
    return series


def project_info(row, value_key, digits=None):
    value = row[value_key] or 0
    return {'id': row['project_id'], 'slug': row['project__slug'], 'name': row['project__name'],
            'owner': row['project__owner__user__username'],
            'value': round(value, digits) if digits is not None else value}


def top(rows, field, aggregate, digits=None):
    names = ('project_id', 'project__slug', 'project__name', 'project__owner__user__username')
    found = rows.values(*names).annotate(value=aggregate(field)).filter(value__gt=0).order_by('-value', 'project_id')
    return [project_info(row, 'value', digits) for row in found[:TOP]]


def current_agent():
    from judge.models import HostingAgent
    return HostingAgent.objects.filter(status=HostingAgent.ACTIVE).order_by(F('last_seen').desc(nulls_last=True)) \
        .first()


def dashboard():
    """Counts for the admin's dashboard: projects, users, awake and sleeping, builds today and this week (ok and
    failed), top projects by visits and by resources, warnings when disk or memory run short or the agent is
    silent."""
    from judge.models import HostedBuild, HostedProject, HostingMetric, ProjectMetric
    now = timezone.now()
    projects = HostedProject.objects.exclude(status=HostedProject.DELETING)
    by_status = dict(projects.order_by().values_list('status').annotate(n=Count('id')))
    total = sum(by_status.values())
    users = projects.order_by().values('owner_id').distinct().count()

    agent = current_agent()
    vm = (agent.last_metrics if agent else None) or {}
    awake = vm.get('awake', by_status.get(HostedProject.RUNNING, 0))
    sleeping = vm.get('sleeping', by_status.get(HostedProject.SLEEPING, 0))

    day_start = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = now - timedelta(days=7)
    builds = HostedBuild.objects.filter(created__gte=min(week_start, day_start)).aggregate(
        today_ok=Count('id', filter=Q(created__gte=day_start, status=HostedBuild.SUCCESS)),
        today_failed=Count('id', filter=Q(created__gte=day_start, status=HostedBuild.FAILED)),
        week_ok=Count('id', filter=Q(created__gte=week_start, status=HostedBuild.SUCCESS)),
        week_failed=Count('id', filter=Q(created__gte=week_start, status=HostedBuild.FAILED)),
    )
    week_rows = ProjectMetric.objects.filter(time__gte=week_start).order_by()
    hour_rows = ProjectMetric.objects.filter(time__gte=bucket_of(now - timedelta(hours=1))).order_by()

    warnings = []
    disk_share = percent(vm.get('disk_used', 0), vm.get('disk_total', 0))
    if disk_share > DISK_WARN:
        warnings.append({'kind': 'disk', 'value': disk_share,
                         'text': _('Мало места на диске VM: занято %(p)s%%') % {'p': disk_share}})
    memory = HostingMetric.objects.filter(time__gte=now - MEMORY_WINDOW).aggregate(
        used=Avg('mem_used'), total=Avg('mem_total'))
    memory_share = percent(memory['used'] or 0, memory['total'] or 0)
    if memory_share > MEMORY_WARN:
        warnings.append({'kind': 'memory', 'value': memory_share,
                         'text': _('Мало памяти на VM: занято %(p)s%%') % {'p': memory_share}})
    online = bool(agent and agent.last_seen and now - agent.last_seen <= AGENT_OFFLINE)
    if agent is None:
        warnings.append({'kind': 'agent', 'value': None, 'text': _('Агент не подключён')})
    elif not online:
        warnings.append({'kind': 'agent', 'value': None, 'text': _('Агент не на связи')})

    return {
        'projects': total, 'by_status': by_status, 'users': users, 'awake': awake, 'sleeping': sleeping,
        'builds': builds, 'vm': vm, 'agent': {'online': online, 'last_seen': agent.last_seen if agent else None},
        'top_visits': top(week_rows, 'visits', Sum),
        'top_memory': top(hour_rows, 'mem', Avg, 0),
        'top_cpu': top(hour_rows, 'cpu', Avg, 1),
        'warnings': warnings,
    }


def cleanup():
    """Removes figures older than 31 days; returns how many rows went."""
    from judge.models import HostingMetric, ProjectMetric
    edge = timezone.now() - timedelta(days=KEEP_DAYS)
    vm, _kinds = HostingMetric.objects.filter(time__lt=edge).delete()
    projects, _kinds = ProjectMetric.objects.filter(time__lt=edge).delete()
    return vm + projects
