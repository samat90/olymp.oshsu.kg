"""«В сети» and «был(а) в сети» of a person, as in a messenger.

Online: a page of the site is open and seen. Every signed-in request says so (judge.user_log, at most once per
THROTTLE seconds); the open pages ask for news at least once a minute while they are seen, so a person drops out
WINDOW seconds after the last page went away without a word. A page that goes hidden (another tab, a locked phone,
a closed tab) says «away» at once (base.html), and the next page or the page coming back says «here».

One cache key per person: "<unix time>|<1 online, 0 away>". Last seen: that time, or Profile.last_access when the
key is gone.
"""
import time
from datetime import datetime, timedelta, timezone as dt_timezone

from django.core.cache import cache
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _

KEY = 'olpres:%d'
MARK = 'olpres:w:%d'
THROTTLE = 15
WINDOW = 90
TTL = 7 * 24 * 3600


def touch(user_id, force=False):
    """The person is here now."""
    if force:
        cache.delete(MARK % user_id)
    if cache.add(MARK % user_id, 1, THROTTLE):
        cache.set(KEY % user_id, '%d|1' % time.time(), TTL)


def away(user_id):
    """The last seen page of the person went away."""
    cache.set(KEY % user_id, '%d|0' % time.time(), TTL)
    cache.delete(MARK % user_id)


def state(profile, now=None):
    """(online, last seen as an aware datetime or None)."""
    now = time.time() if now is None else now
    raw = cache.get(KEY % profile.user_id)
    stamp, online = None, False
    if raw:
        try:
            ts, flag = str(raw).split('|', 1)
            stamp = float(ts)
            online = flag == '1' and now - stamp < WINDOW
        except ValueError:
            stamp = None
    seen = datetime.fromtimestamp(stamp, tz=dt_timezone.utc) if stamp is not None else None
    last_access = profile.last_access
    if last_access is not None and (seen is None or last_access > seen):
        seen = last_access
    return online, seen


def label(online, seen, now=None):
    """The line under the name, in the active language and time zone."""
    if online:
        return _('online')
    if seen is None:
        return ''
    now = timezone.localtime(now or timezone.now())
    seen = timezone.localtime(seen)
    clock = seen.strftime('%H:%M')
    if seen.date() == now.date():
        return _('last seen today at %(time)s') % {'time': clock}
    if seen.date() == (now - timedelta(days=1)).date():
        return _('last seen yesterday at %(time)s') % {'time': clock}
    return _('last seen %(date)s at %(time)s') % {'date': date_format(seen, 'd.m.Y'), 'time': clock}


def of(other, hidden=False):
    """{'online', 'text'} of `other` for a dialog; nothing when one of the two blocked the other."""
    if hidden or not other.user.is_active:
        return {'online': False, 'text': ''}
    online, seen = state(other)
    return {'online': online, 'text': label(online, seen)}
