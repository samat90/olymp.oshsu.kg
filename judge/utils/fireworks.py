"""Fireworks over every page for a few minutes from midnight of January 1, Osh time, every year.

Pages carry the script from December 31 until the fireworks end, with the server clock in milliseconds and the
moment of midnight, so a page opened in the evening starts them by itself (resources/fireworks/fireworks.js).
"""
import datetime

from django.utils import timezone

from judge.utils.new_year import OSH

LENGTH = 300  # seconds
TRY_LENGTH = 40
TRY_PARAM = 'fireworks'


def midnight(now):
    """January 1, 00:00 Osh time: the coming one, or the one that came today."""
    local = now.astimezone(OSH)
    year = local.year + 1 if local.month == 12 else local.year
    return datetime.datetime(year, 1, 1, tzinfo=OSH)


def millis(moment):
    return int(moment.timestamp() * 1000)


def plan(now=None):
    """{'at', 'now', 'length'} while the script is needed, otherwise None."""
    now = now or timezone.now()
    at = midnight(now)
    if at - datetime.timedelta(days=1) <= now < at + datetime.timedelta(seconds=LENGTH):
        return {'at': millis(at), 'now': millis(now), 'length': LENGTH}
    return None


def context(request):
    now = timezone.now()
    user = getattr(request, 'user', None)
    if TRY_PARAM in request.GET and user is not None and user.is_superuser:
        return {'FIREWORKS': {'at': millis(now) + 1500, 'now': millis(now), 'length': TRY_LENGTH}}
    return {'FIREWORKS': plan(now)}
