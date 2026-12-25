from datetime import datetime, timedelta
from types import SimpleNamespace

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from judge.timezone import TimezoneMiddleware


@override_settings(DEFAULT_USER_TIME_ZONE='Asia/Bishkek')
class TimezoneMiddlewareTest(SimpleTestCase):
    def zone(self, profile_tz=None):
        profile = SimpleNamespace(timezone=profile_tz) if profile_tz else None
        return TimezoneMiddleware().get_timezone(SimpleNamespace(profile=profile))

    def test_times_typed_by_a_user_get_the_real_offset(self):
        # A deadline typed into a form becomes aware in the user's zone: Bishkek is +06:00, not its
        # old local mean time.
        with timezone.override(self.zone()):
            moment = timezone.make_aware(datetime(2026, 12, 14, 18, 0))
        self.assertEqual(moment.utcoffset(), timedelta(hours=6))

    def test_profile_zone_is_used(self):
        with timezone.override(self.zone('Europe/Moscow')):
            moment = timezone.make_aware(datetime(2026, 12, 14, 18, 0))
        self.assertEqual(moment.utcoffset(), timedelta(hours=3))

    def test_unknown_zone_falls_back_to_the_site_zone(self):
        self.assertEqual(str(self.zone('Nowhere/Atlantis')), 'Asia/Bishkek')
