"""Sending and counting notifications (judge.models.Notification).

The header asks for news every minute or so (every few seconds for the jury of a running olympiad, so a
violation shows at once). The answer is cached per person and the cache is dropped whenever something changes,
so an idle poll costs one cache read.
"""
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy as _l

from judge.models import Notification, Profile

STATE_KEY = 'notif-state:%d'
STATE_TTL = 300
JURY_KEY = 'notif-jury:%d'
JURY_TTL = 60
GROUP_WINDOW = timedelta(minutes=10)
KEEP_READ = timedelta(days=90)

POLL_SECONDS = 60
POLL_SECONDS_JURY = 8


def admins_with(perm):
    """Profiles of active users who have the permission `app.codename`, superusers included."""
    app_label, codename = perm.split('.', 1)
    perm_q = Q(user_permissions__codename=codename, user_permissions__content_type__app_label=app_label) | \
        Q(groups__permissions__codename=codename, groups__permissions__content_type__app_label=app_label)
    users = User.objects.filter(Q(is_superuser=True) | perm_q, is_active=True).values('id')
    return Profile.objects.filter(user__in=users)


def forget(profile_ids):
    cache.delete_many([STATE_KEY % pid for pid in profile_ids])


def notify(recipients, kind, data=None, url='', group=''):
    """One notification to each recipient (profiles or their ids). With `group`, an unread notification of the
    same group from the last few minutes is updated instead of adding another one."""
    ids = {getattr(r, 'id', r) for r in recipients}
    ids.discard(None)
    if not ids:
        return
    data = data or {}
    with transaction.atomic():
        if group:
            recent = Notification.objects.filter(recipient_id__in=ids, group=group, is_read=False,
                                                 created__gte=timezone.now() - GROUP_WINDOW)
            for row in recent.select_for_update():
                merged = dict(data)
                merged['count'] = int(row.data.get('count', 1)) + 1
                # Raising the id would break the order; the newest time and data are enough.
                Notification.objects.filter(id=row.id).update(data=merged, url=url, created=timezone.now())
                ids.discard(row.recipient_id)
        Notification.objects.bulk_create(
            [Notification(recipient_id=pid, kind=kind, data=data, url=url, group=group) for pid in ids])
    everyone = {getattr(r, 'id', r) for r in recipients}
    everyone.discard(None)
    forget(everyone)
    from judge.utils.webpush import notifications_pushed
    notifications_pushed(everyone, kind, group)


def state(profile):
    """{'unread': n, 'last': id of the newest notification} for the badge."""
    key = STATE_KEY % profile.id
    value = cache.get(key)
    if value is None:
        rows = Notification.objects.filter(recipient=profile)
        last = rows.order_by('-id').values_list('id', flat=True).first() or 0
        value = {'unread': rows.filter(is_read=False).count(), 'last': last,
                 'changed': rows.filter(is_read=False).order_by('-created')
                                .values_list('created', flat=True).first()}
        value['changed'] = value['changed'].timestamp() if value['changed'] else 0
        cache.set(key, value, STATE_TTL)
    return value


def mark_read(profile, ids=None):
    rows = Notification.objects.filter(recipient=profile, is_read=False)
    if ids is not None:
        rows = rows.filter(id__in=ids)
    if rows.update(is_read=True):
        forget([profile.id])


def clean_old(profile):
    Notification.objects.filter(recipient=profile, is_read=True,
                                created__lt=timezone.now() - KEEP_READ).delete()


def is_watching_jury(user):
    """Whether the user is the jury of an olympiad with anti-cheating protection that is running now."""
    if not user.is_authenticated:
        return False
    key = JURY_KEY % user.id
    value = cache.get(key)
    if value is None:
        from judge.models import Contest
        now = timezone.now()
        from judge.utils.olympiads import TRAINING_TAG
        running = (Contest.objects.filter(start_time__lte=now, end_time__gt=now, anticheat_enabled=True)
                   .exclude(tags__name=TRAINING_TAG))
        if not user.has_perm('judge.edit_all_contest'):
            profile = user.profile
            running = running.filter(Q(authors=profile) | Q(curators=profile))
        value = running.exists()
        cache.set(key, value, JURY_TTL)
    return value


def poll_seconds(user):
    return POLL_SECONDS_JURY if is_watching_jury(user) else POLL_SECONDS


KIND_ICONS = {
    Notification.TEACHER_REQUEST: 'fa-graduation-cap',
    Notification.TEACHER_DECISION: 'fa-graduation-cap',
    Notification.VIOLATION: 'fa-eye',
    Notification.CO_ORGANIZER: 'fa-users',
    Notification.MESSAGE_REPORT: 'fa-flag',
    Notification.EXAM: 'fa-check-square-o',
    Notification.COURSE: 'fa-book',
    Notification.HOSTING: 'fa-server',
}

EXAM_TEXTS = {
    # what: (title, line); %(test)s is the title of the test
    'open': (_l('Открыта форма'), _l('Форма «%(test)s» открыта, можно начинать.')),
    'closing': (_l('Форма скоро закроется'), _l('Форма «%(test)s» закроется %(when)s.')),
    'graded': (_l('Оценка выставлена'), _l('Форма «%(test)s»: %(grade)s.')),
    'appeal_reply': (_l('Ответ на апелляцию'), _l('Форма «%(test)s»: преподаватель ответил на апелляцию.')),
    'all_done': (_l('Ответили все'), _l('Форму «%(test)s» заполнили все участники класса.')),
    'appeal': (_l('Новая апелляция'), _l('%(user)s подал(а) апелляцию по форме «%(test)s».')),
    'ai_done': (_l('Проверка ИИ закончена'), _l('Форма «%(test)s»: ИИ проверил открытые ответы, их можно утвердить.')),
}


def describe(row):
    """The title and the line of a notification, in the current language."""
    d = row.data or {}
    count = int(d.get('count', 1))
    if row.kind == Notification.TEACHER_REQUEST:
        title = _('Новая заявка преподавателя')
        text = _('%(name)s (%(user)s) просит статус преподавателя.') % {'name': d.get('name', ''),
                                                                        'user': d.get('user', '')}
    elif row.kind == Notification.TEACHER_DECISION:
        if d.get('status') == 'approved':
            title = _('Заявка одобрена')
            text = _('Теперь вы преподаватель.')
        else:
            title = _('Заявка отклонена')
            text = d.get('reason') or _('Причина указана в профиле.')
    elif row.kind == Notification.VIOLATION:
        title = _('Нарушение: %(user)s') % {'user': d.get('user', '')}
        if d.get('what') == 'paste':
            text = _('Вставка текста в редактор: %(detail)s.') % {'detail': d.get('detail', '')}
        else:
            text = _('Уход со страницы соревнования: %(detail)s.') % {'detail': d.get('detail', '')}
        text = '%s · %s' % (d.get('contest', ''), text)
        if count > 1:
            text += ' ' + _('Повторов: %(count)d.') % {'count': count}
    elif row.kind == Notification.CO_ORGANIZER:
        title = _('Вы организатор соревнования')
        text = _('Вас добавили в организаторы соревнования «%(contest)s» (%(user)s).') % {
            'user': d.get('by', ''), 'contest': d.get('contest', '')}
    elif row.kind == Notification.MESSAGE_REPORT:
        title = _('Жалоба на сообщение')
        text = _('Жалоба от %(reporter)s на сообщение от %(user)s.') % {
            'reporter': d.get('reporter', ''), 'user': d.get('user', '')}
    elif row.kind == Notification.EXAM and d.get('what') in EXAM_TEXTS:
        title, line = EXAM_TEXTS[d['what']]
        title = str(title)
        text = str(line) % {'test': d.get('test', ''), 'when': d.get('when', ''), 'grade': d.get('grade', ''),
                            'user': d.get('user', '')}
    elif row.kind == Notification.COURSE and d.get('what') == 'request':
        title = _('Заявка на курс')
        if count > 1:
            text = _('Курс «%(course)s»: новых заявок %(count)d.') % {'course': d.get('course', ''), 'count': count}
        else:
            text = _('%(user)s просит записать на курс «%(course)s».') % {
                'user': d.get('user', ''), 'course': d.get('course', '')}
    elif row.kind == Notification.COURSE and d.get('what') == 'approved':
        title = _('Заявка одобрена')
        text = _('Вы записаны на курс «%(course)s».') % {'course': d.get('course', '')}
    elif row.kind == Notification.COURSE and d.get('what') == 'rejected':
        title = _('Заявка отклонена')
        text = _('Курс «%(course)s».') % {'course': d.get('course', '')}
        if d.get('reason'):
            text += ' ' + d['reason']
    elif row.kind == Notification.COURSE and d.get('what') == 'expelled':
        title = _('Вы отчислены с курса')
        text = _('Курс «%(course)s». Вернуться можно по заявке.') % {'course': d.get('course', '')}
    elif row.kind == Notification.HOSTING:
        from judge.utils.hosting import notices
        found = notices.describe(row)
        title, text = found['title'], found['text']
    else:
        title, text = _('Уведомление'), ''
    return {'title': title, 'text': text, 'icon': KIND_ICONS.get(row.kind, 'fa-bell')}


def as_json(row):
    value = describe(row)
    value.update(id=row.id, kind=row.kind, read=row.is_read, time=row.created.isoformat(),
                 url=row.url and '/notifications/%d/open' % row.id)
    return value


def unread_messages(profile):
    """Unread private messages for the envelope in the header."""
    from judge.utils.messages import unread_count
    return unread_count(profile)


def badge(request):
    """Counts for the header, read lazily by the template."""
    if not request.user.is_authenticated:
        return None
    profile = request.profile
    return {'unread': state(profile)['unread'], 'messages': unread_messages(profile),
            'now': timezone.now().timestamp(), 'interval': poll_seconds(request.user)}
