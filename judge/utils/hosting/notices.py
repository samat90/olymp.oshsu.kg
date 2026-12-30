"""Notifications of «Проекты» under the bell (Notification.HOSTING, judge.utils.notifications).

Each goes to the owner of the project and opens the project's page. `data` keeps what the text needs (the event,
the project's name and id, the build number, dates), the text itself is written in the reader's language when
shown (describe).
"""
from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

FAILED = 'build_failed'
FIXED = 'build_fixed'
BLOCKED = 'blocked'
SLEPT = 'slept'
EXPIRING = 'expiring'
ARCHIVED = 'archived'
SLEPT_EVERY = timedelta(days=1)


def send(project, event, group='', **extra):
    from judge.models import Notification
    from judge.utils.notifications import notify
    data = {'event': event, 'project': project.name or project.slug, 'project_id': project.id}
    data.update(extra)
    notify([project.owner_id], Notification.HOSTING, data, url=reverse('hosting_view', args=[project.pk]),
           group=group)


def build_failed(build):
    """Repeated failures within a few minutes update one notification (judge.utils.notifications.GROUP_WINDOW)."""
    send(build.project, FAILED, group='hosting:build:%d' % build.project_id, number=build.number,
         error=(build.error or '')[:200])


def build_fixed(build):
    """The first good build after a failed one."""
    send(build.project, FIXED, number=build.number)


def blocked(project, reason):
    send(project, BLOCKED, reason=(reason or '')[:300])


def sent_since(project, group, since):
    from judge.models import Notification
    return Notification.objects.filter(recipient_id=project.owner_id, kind=Notification.HOSTING, group=group,
                                       created__gte=since).exists()


def slept_by_limit(project):
    """Put to sleep because too many projects were awake (HostingConfig.max_awake); at most once a day per project.
    Returns whether a notification was sent."""
    group = 'hosting:slept:%d' % project.id
    if sent_since(project, group, timezone.now() - SLEPT_EVERY):
        return False
    send(project, SLEPT, group=group)
    return True


def expiring(project):
    """A week before the end of the semester; once for each end date. Returns whether it was sent."""
    if not project.expires:
        return False
    group = 'hosting:expiring:%d:%s' % (project.id, project.expires.isoformat())
    if sent_since(project, group, timezone.now() - timedelta(days=60)):
        return False
    send(project, EXPIRING, group=group, date=project.expires.isoformat())
    return True


def archived(project):
    """Moved to the archive; it can be brought back until it is removed for good."""
    from judge.utils.hosting.config import get_config
    removed = timezone.localdate() + timedelta(days=get_config().archive_days)
    send(project, ARCHIVED, date=removed.isoformat())


def day_text(value):
    try:
        return date.fromisoformat(value).strftime('%d.%m.%Y')
    except (TypeError, ValueError):
        return ''


def describe(notification):
    """The title and the line of a hosting notification in the reader's language (used by
    judge.utils.notifications.describe)."""
    d = notification.data or {}
    event = d.get('event')
    values = {'project': d.get('project', ''), 'number': d.get('number', ''), 'date': day_text(d.get('date')),
              'reason': d.get('reason', '')}
    count = int(d.get('count', 1) or 1)
    if event == FAILED:
        title = _('Сборка не удалась')
        text = _('Проект «%(project)s»: сборка №%(number)s с ошибкой.') % values
        if count > 1:
            text += ' ' + _('Повторов: %(count)d.') % {'count': count}
    elif event == FIXED:
        title = _('Сборка прошла')
        text = _('Проект «%(project)s» снова работает: сборка №%(number)s.') % values
    elif event == BLOCKED:
        title = _('Проект заблокирован')
        text = (_('Проект «%(project)s» остановлен: %(reason)s') if values['reason']
                else _('Проект «%(project)s» остановлен.')) % values
    elif event == SLEPT:
        title = _('Проект усыплён')
        text = _('Проект «%(project)s» усыплён: работает слишком много проектов. Проснётся при заходе.') % values
    elif event == EXPIRING:
        title = _('Срок проекта заканчивается')
        text = _('Проект «%(project)s» работает до %(date)s.') % values
    elif event == ARCHIVED:
        title = _('Проект в архиве')
        text = _('Проект «%(project)s» в архиве. Удаление %(date)s.') % values
    else:
        title, text = _('Проекты'), ''
    return {'title': title, 'text': text}
