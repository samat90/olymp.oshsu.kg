"""While an olympiad runs, the server works for the olympiad.

The game «Код Вселенной» then writes nothing and reads no progress: the browser keeps its data and sends it later.
The answer is kept in the cache for a minute, so the whole site asks the database at most once a minute.
Admins may force it with the misc config `cosmos_busy`: "on" or "off" (anything else: by the contests).
"""
from django.core.cache import cache
from django.utils import timezone

CACHE_KEY = 'cosmos:busy'
CACHE_SECONDS = 60
RETRY_AFTER = 600


def _forced():
    from judge.models import MiscConfig
    value = MiscConfig.objects.filter(key='cosmos_busy').values_list('value', flat=True).first()
    value = (value or '').strip().lower()
    if value == 'on':
        return True
    if value == 'off':
        return False
    return None


def _contest_running():
    from judge.models import Contest
    from judge.utils.olympiads import TRAINING_TAG
    now = timezone.now()
    return Contest.objects.filter(is_visible=True, start_time__lte=now, end_time__gt=now) \
        .exclude(tags__name=TRAINING_TAG).exists()


def olympiad_running():
    """True while a visible contest that is not a training runs now, or when admins forced it."""
    value = cache.get(CACHE_KEY)
    if value is None:
        forced = _forced()
        value = forced if forced is not None else _contest_running()
        cache.set(CACHE_KEY, value, CACHE_SECONDS)
    return bool(value)


def forget():
    cache.delete(CACHE_KEY)
