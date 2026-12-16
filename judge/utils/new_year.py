"""New Year decorations: a garland under the menu and light snow.

The administrator's page «Тема сайта» decides: by dates every year (December 15 to January 10 inclusive unless the
dates are changed there, Osh time), always on, or off. Pages where people solve, write code or take a contest stay
quiet: no snow there, and the garland does not blink.
"""
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.db import DatabaseError
from django.utils import timezone

OSH = ZoneInfo('Asia/Bishkek')
CACHE_KEY = 'site_theme:v1'
DEFAULT = ('auto', (12, 15), (1, 10))

QUIET_PREFIXES = (
    '/problem/', '/submission/', '/src/', '/contest/', '/compiler', '/typing', '/games', '/quiz/', '/tests/',
    '/t/', '/sandbox', '/edit/', '/my-problems/', '/runner', '/widgets',
)
QUIET_PARTS = ('/learn/', '/edit/')


def settings_row():
    """(mode, (start month, day), (end month, day)) from the administrator's page, kept a minute in the cache."""
    value = cache.get(CACHE_KEY)
    if value is None:
        from judge.models import SiteTheme
        try:
            theme = SiteTheme.objects.first()
        except DatabaseError:
            return DEFAULT
        value = DEFAULT if theme is None else (
            theme.mode, (theme.start_month, theme.start_day), (theme.end_month, theme.end_day))
        cache.set(CACHE_KEY, value, 60)
    return value


def forget():
    cache.delete(CACHE_KEY)


def in_window(month_day, start, end):
    if start <= end:
        return start <= month_day <= end
    return month_day >= start or month_day <= end  # over the New Year


def in_season(now=None):
    mode, start, end = settings_row()
    if mode == 'on':
        return True
    if mode == 'off':
        return False
    day = (now or timezone.now()).astimezone(OSH)
    return in_window((day.month, day.day), tuple(start), tuple(end))


def is_quiet(request):
    if getattr(request, 'in_contest', False):
        return True
    path = request.path
    if path.startswith(QUIET_PREFIXES) or path.endswith('/edit'):
        return True
    return any(part in path for part in QUIET_PARTS)


def state(request):
    """None when off, otherwise 'quiet' or 'on'."""
    if not in_season():
        return None
    return 'quiet' if is_quiet(request) else 'on'
