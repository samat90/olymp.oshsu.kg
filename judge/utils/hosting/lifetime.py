"""End of life of projects: until the end of the semester (HostingConfig.fall_end, spring_end), then archived,
then removed after HostingConfig.archive_days; projects marked `keep` and the owner's projects live on.
Run daily by `manage.py hosting_daily` (server-config/web/etc/cron.d/olymp-hosting).

The autumn semester runs from September to January, the spring one from February to June; a project created in
the summer lives until the end of the autumn one. One created in the last GRACE_DAYS of a semester lives until the
end of the next one, so work started for the coming semester is not archived at once.
"""
import logging
from datetime import date, timedelta

from django.utils import timezone

logger = logging.getLogger('judge.hosting')

GRACE_DAYS = 14
WARN_DAYS = 7
DEFAULT_ENDS = ('01-31', '06-30')


def month_day(text, default):
    """(month, day) of "MM-DD"; a broken value gives the default."""
    for value in (text, default):
        try:
            month, day = (int(part) for part in str(value).strip().split('-'))
            date(2000, month, day)       # a leap year: 02-29 is allowed
            return month, day
        except (TypeError, ValueError):
            continue
    raise ValueError(default)


def on_year(year, month, day):
    """The date in `year`; 29 February falls on the 28th in other years."""
    try:
        return date(year, month, day)
    except ValueError:
        return date(year, month, day - 1)


def ends(config=None):
    from judge.utils.hosting.config import get_config
    config = config or get_config()
    return month_day(config.fall_end, DEFAULT_ENDS[0]), month_day(config.spring_end, DEFAULT_ENDS[1])


def semester_end(day, config=None):
    """The end of the semester that `day` falls in (a date): the nearest end of a semester on or after it."""
    found = [on_year(year, month, mday) for year in (day.year, day.year + 1) for month, mday in ends(config)]
    return min(end for end in found if end >= day)


def expiry_for(project, day=None):
    """`expires` for a new project, None for one that lives forever."""
    from judge.utils.hosting import rules
    if rules.lives_forever(project):
        return None
    day = day or timezone.localdate()
    end = semester_end(day)
    if (end - day).days < GRACE_DAYS:
        end = semester_end(end + timedelta(days=1))
    return end


def daily(now=None):
    """Warns a week before, archives expired projects, removes old archives, cleans figures. Returns counts.

    Nothing is done while an olympiad runs (its turn comes the next night)."""
    from judge.models import HostedProject
    from judge.utils.cosmos_busy import olympiad_running
    from judge.utils.hosting import notices, rules, service, stats
    from judge.utils.hosting.config import get_config

    counts = {'warned': 0, 'archived': 0, 'deleted': 0, 'figures': 0, 'skipped': False}
    if olympiad_running():
        counts['skipped'] = True
        return counts
    now = now or timezone.now()
    today = timezone.localdate(now)
    config = get_config()
    alive = HostedProject.objects.filter(keep=False, expires__isnull=False) \
        .exclude(status__in=(HostedProject.ARCHIVED, HostedProject.DELETING)).select_related('owner__user')

    for project in alive.filter(expires__gte=today, expires__lte=today + timedelta(days=WARN_DAYS)):
        if not rules.lives_forever(project) and notices.expiring(project):
            counts['warned'] += 1

    for project in alive.filter(expires__lt=today):
        if rules.lives_forever(project):
            continue
        try:
            service.archive(project)
        except Exception:
            logger.exception('Archiving project %s failed', project.id)
            continue
        HostedProject.objects.filter(id=project.id, archived_at__isnull=True).update(archived_at=now)
        notices.archived(project)
        counts['archived'] += 1

    old = HostedProject.objects.filter(status=HostedProject.ARCHIVED, keep=False,
                                       archived_at__lt=now - timedelta(days=config.archive_days)) \
        .select_related('owner__user')
    for project in old:
        if rules.lives_forever(project):
            continue
        try:
            service.delete_project(project)
        except Exception:
            logger.exception('Removing project %s failed', project.id)
            continue
        counts['deleted'] += 1

    # The old domain stops working by itself on its date: the projects get their new addresses.
    try:
        counts['reapplied'] = service.push_config()
    except Exception:
        logger.exception('Sending the settings to the agent failed')
    counts['figures'] = stats.cleanup()
    return counts
