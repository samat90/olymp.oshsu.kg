"""Shared rules of the study features: the Bishkek day, section switches and contest mode."""
import datetime
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext as _

from judge.models import MiscConfig

STUDY_TZ = ZoneInfo('Asia/Bishkek')


def today():
    return timezone.now().astimezone(STUDY_TZ).date()


def local_date(moment):
    return moment.astimezone(STUDY_TZ).date()


def day_bounds(date):
    """The first moment of the day and of the next one."""
    start = datetime.datetime.combine(date, datetime.time.min, tzinfo=STUDY_TZ)
    return start, start + datetime.timedelta(days=1)


def disabled_note(section):
    """Admins switch a section off with the misc config `<section>_disabled`; its value is shown to users."""
    key = 'study:off:%s' % section
    value = cache.get(key)
    if value is None:
        value = MiscConfig.objects.filter(key='%s_disabled' % section).values_list('value', flat=True).first() or ''
        cache.set(key, value, 30)
    return value.strip()


def is_study_admin(user):
    return user.is_authenticated and (user.is_superuser or user.is_staff)


def in_contest(request):
    """Study widgets and hints stay out of the way while the user takes part in a contest."""
    return bool(getattr(request, 'in_contest', False))


def closed_page(request, title, note, status=403):
    return render(request, 'study/message.html', {'title': title, 'message': note}, status=status)


def check_open(request, section, title):
    """A "section is closed" reply, or None when the section works (admins always get in)."""
    note = disabled_note(section)
    if note and not is_study_admin(request.user):
        return closed_page(request, title or _('Раздел закрыт'), note)
    return None
