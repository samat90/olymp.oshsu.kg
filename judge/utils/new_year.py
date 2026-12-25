"""How the site looks: colours of the menu bar, the footer and the accent, and the New Year decorations (a garland
under the menu and light snow).

Everything comes from the administrator's page «Оформление сайта» (one row of SiteTheme). The New Year decorations
go by dates every year (December 15 to January 10 inclusive unless the dates are changed there, Osh time), always
or never. Pages where people solve, write code or take a contest stay quiet: no snow there, and the garland does not
blink.
"""
import re
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.db import DatabaseError
from django.utils import timezone

OSH = ZoneInfo('Asia/Bishkek')
CACHE_KEY = 'site_theme:v2'
DEFAULT = {
    'mode': 'auto', 'start': (12, 15), 'end': (1, 10), 'garland': True, 'snow': True,
    'header': '', 'footer': '', 'accent': '',
}
COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')

QUIET_PREFIXES = (
    '/problem/', '/submission/', '/src/', '/contest/', '/compiler', '/typing', '/games', '/quiz/', '/forms/',
    '/f/', '/tests/', '/t/', '/sandbox', '/edit/', '/my-problems/', '/runner', '/widgets',
)
QUIET_PARTS = ('/learn/', '/edit/')


def settings_row():
    """The administrator's settings as a dict (see DEFAULT), kept a minute in the cache."""
    value = cache.get(CACHE_KEY)
    if value is None:
        from judge.models import SiteTheme
        try:
            theme = SiteTheme.objects.first()
        except DatabaseError:
            return DEFAULT
        if theme is None:
            value = DEFAULT
        else:
            value = {
                'mode': theme.mode,
                'start': (theme.start_month, theme.start_day),
                'end': (theme.end_month, theme.end_day),
                'garland': theme.garland,
                'snow': theme.snow,
                'header': theme.header_color,
                'footer': theme.footer_color,
                'accent': theme.accent_color,
            }
        cache.set(CACHE_KEY, value, 60)
    return value


def forget():
    cache.delete(CACHE_KEY)


def in_window(month_day, start, end):
    if start <= end:
        return start <= month_day <= end
    return month_day >= start or month_day <= end  # over the New Year


def in_season(now=None):
    row = settings_row()
    if row['mode'] == 'on':
        return True
    if row['mode'] == 'off':
        return False
    day = (now or timezone.now()).astimezone(OSH)
    return in_window((day.month, day.day), tuple(row['start']), tuple(row['end']))


def is_quiet(request):
    if getattr(request, 'in_contest', False):
        return True
    path = request.path
    if path.startswith(QUIET_PREFIXES) or path.endswith('/edit'):
        return True
    return any(part in path for part in QUIET_PARTS)


def state(request):
    """None when off, otherwise 'quiet' or 'on'."""
    row = settings_row()
    if not (row['garland'] or row['snow']) or not in_season():
        return None
    return 'quiet' if is_quiet(request) else 'on'


def luminance(color):
    """Relative luminance of #rrggbb, 0 (black) to 1 (white)."""
    def channel(value):
        value /= 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(int(color[i:i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def white_text_readable(color):
    """The menu text is white: it needs at least 3:1 contrast with the bar."""
    return 1.05 / (luminance(color) + 0.05) >= 3


def look_css(row=None):
    """CSS for the colours chosen on the administrator's page; empty when everything is default."""
    row = row or settings_row()
    parts = []
    header, footer, accent = (row.get(key) or '' for key in ('header', 'footer', 'accent'))
    if COLOR.match(header):
        parts.append('#nav-container, nav ul li ul { background: %s; }' % header)
        parts.append('@media (max-width: 1150px) { #nav-list { background: %s !important; } }' % header)
    if COLOR.match(footer):
        if luminance(footer) > 0.45:
            text, line = '#1b2430', 'rgba(0, 0, 0, .1)'
        else:
            text, line = '#eef2f7', 'rgba(255, 255, 255, .12)'
        parts.append('footer { background: %s; border-top-color: %s; }' % (footer, line))
        parts.append('footer #footer-content, footer #footer-content .footer-credit, footer #footer-content a '
                     '{ color: %s; }' % text)
        parts.append('footer #footer-content .ny-toggle { color: %s !important; }' % text)
    if COLOR.match(accent):
        parts.append('html:root { --ui-accent: %s; }' % accent)
    return '\n'.join(parts)


def context(request):
    row = settings_row()
    ny = state(request)
    header = row.get('header') or ''
    return {
        'NEW_YEAR': ny,
        'NEW_YEAR_GARLAND': bool(ny and row['garland']),
        'NEW_YEAR_SNOW': bool(ny and row['snow']),
        'SITE_LOOK_CSS': look_css(row),
        'SITE_HEADER_COLOR': header if COLOR.match(header) else '',
    }
