from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.db import connection
from django.utils import timezone
from django.utils.timezone import make_aware


class TimezoneMiddleware(object):
    def __init__(self, get_response=None):
        self.get_response = get_response

    def get_timezone(self, request):
        tzname = settings.DEFAULT_USER_TIME_ZONE
        if request.profile:
            tzname = request.profile.timezone
        # zoneinfo, not pytz: since Django 5 make_aware() no longer knows pytz zones and would give
        # them the old local mean time offset (+04:58 for Bishkek instead of +06:00).
        try:
            return ZoneInfo(tzname)
        except (ZoneInfoNotFoundError, ValueError):
            return ZoneInfo(settings.DEFAULT_USER_TIME_ZONE)

    def __call__(self, request):
        with timezone.override(self.get_timezone(request)):
            return self.get_response(request)


def from_database_time(datetime):
    if datetime is None:
        return datetime
    # PostgreSQL backend returns timezone-aware datetimes already; SQLite/MySQL return naive.
    if timezone.is_aware(datetime):
        return datetime
    tz = connection.timezone
    if tz is None:
        return datetime
    return make_aware(datetime, tz)
