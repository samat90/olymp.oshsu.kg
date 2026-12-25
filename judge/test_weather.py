"""The weather of Osh in the sky of the home page."""
from unittest import mock

import requests
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.models.tests.util import create_user
from judge.utils import weather


def reply(code, cover=0, wx=None, clouds=(), age=600, metar=True):
    """Answers of both services: the forecast model and the report of Osh airport."""
    def get(url, **kwargs):
        response = mock.Mock()
        if url == weather.URL:
            response.json.return_value = {'current': {'weather_code': code, 'cloud_cover': cover}}
        elif metar:
            report = {'obsTime': weather.time.time() - age, 'rawOb': 'METAR UCFO',
                      'clouds': [{'cover': item} for item in clouds]}
            if wx:
                report['wxString'] = wx
            response.json.return_value = [report]
        else:
            raise requests.ConnectionError
        return response
    return get


def service(**kwargs):
    return mock.patch.object(weather.requests, 'get', **kwargs)


def later(seconds):
    return mock.patch.object(weather.time, 'time', return_value=weather.time.time() + seconds)


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class WeatherTest(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def sky(self, **kwargs):
        cache.clear()
        with service(side_effect=reply(**kwargs)):
            return weather.current()['weather']

    def test_codes_of_the_model_without_the_airport(self):
        for codes, sky in [((0, 1), 'clear'), ((2,), 'partly'), ((3,), 'cloudy'), ((45, 48), 'fog'),
                           ((51, 55, 61, 67, 80, 82), 'rain'), ((71, 77, 85, 86), 'snow'), ((95, 96, 99), 'thunder')]:
            for code in codes:
                self.assertEqual(self.sky(code=code, metar=False), sky, code)

    def test_the_share_of_cloud_counts(self):
        for cover, sky in [(10, 'clear'), (30, 'partly'), (69, 'partly'), (70, 'cloudy'), (100, 'cloudy')]:
            self.assertEqual(self.sky(code=0, cover=cover, metar=False), sky, cover)

    def test_what_the_airport_sees_comes_first(self):
        for wx, sky in [('BR', 'fog'), ('HZ', 'fog'), ('FZFG', 'fog'), ('-RA', 'rain'), ('-DZ BR', 'rain'),
                        ('-SHSN', 'snow'), ('RASN', 'snow'), ('TSRA', 'thunder'), ('VCTS', 'thunder')]:
            self.assertEqual(self.sky(code=0, wx=wx), sky, wx)

    def test_clouds_are_the_larger_of_the_two(self):
        self.assertEqual(self.sky(code=0, clouds=['OVC']), 'cloudy')
        self.assertEqual(self.sky(code=0, clouds=['FEW', 'SCT']), 'partly')
        self.assertEqual(self.sky(code=3, cover=100, clouds=['FEW']), 'cloudy')

    def test_rain_of_the_model_is_only_clouds_when_the_airport_is_dry(self):
        self.assertEqual(self.sky(code=61, cover=40), 'cloudy')

    def test_an_old_report_is_not_used(self):
        self.assertEqual(self.sky(code=0, wx='-RA', age=weather.METAR_MAX_AGE + 60), 'clear')

    def test_one_request_serves_everybody(self):
        with service(side_effect=reply(61, metar=False)) as get:
            first, second = weather.current(), weather.current()
        self.assertEqual((first['weather'], first['live'], first['code']), ('rain', True, 61))
        self.assertEqual(first, second)
        self.assertEqual(get.call_count, 2)  # the model and the airport, once each
        self.assertEqual(get.call_args.kwargs['timeout'], weather.TIMEOUT)

    def test_the_airport_alone_is_enough(self):
        def only_airport(url, **kwargs):
            if url == weather.URL:
                raise requests.Timeout
            return reply(0, wx='-SN')(url)
        with service(side_effect=only_airport):
            self.assertEqual(weather.current()['weather'], 'snow')

    def test_without_the_services_the_sky_is_clear_and_they_are_not_asked_again_at_once(self):
        with service(side_effect=requests.ConnectionError) as get:
            self.assertEqual(weather.current(), {'weather': 'clear', 'live': False})
            self.assertEqual(weather.current(), {'weather': 'clear', 'live': False})
        self.assertEqual(get.call_count, 2)

    def test_a_strange_answer_is_a_failure(self):
        with service(return_value=mock.Mock(json=mock.Mock(return_value={'error': True}))):
            self.assertEqual(weather.current(), {'weather': 'clear', 'live': False})

    def test_old_weather_is_asked_again(self):
        with service(side_effect=reply(61, metar=False)):
            weather.current()
        cache.delete(weather.RETRY_KEY)
        with later(weather.FRESH_SECONDS + 1), service(side_effect=reply(73, metar=False)):
            self.assertEqual(weather.current()['weather'], 'snow')

    def test_the_last_known_weather_survives_an_outage(self):
        with service(side_effect=reply(45, metar=False)):
            weather.current()
        cache.delete(weather.RETRY_KEY)
        with later(weather.FRESH_SECONDS + 1), service(side_effect=requests.Timeout):
            self.assertEqual(weather.current()['weather'], 'fog')

    def test_reading_never_goes_to_the_network(self):
        with service() as get:
            self.assertEqual(weather.known(), 'clear')
        get.assert_not_called()


class WeatherPageTest(TestCase):
    fixtures = ['language_all.json']

    def setUp(self):
        cache.clear()

    def test_the_open_page_asks_the_site(self):
        with service(side_effect=reply(3, cover=90, metar=False)):
            response = self.client.get(reverse('home_weather'))
        self.assertEqual(response.json(), {'weather': 'cloudy', 'live': True, 'code': 3, 'cloud_cover': 90,
                                           'report': None})

    def test_the_home_page_shows_what_is_known_without_waiting(self):
        with service() as get:
            response = self.client.get(reverse('home'))
        self.assertContains(response, 'data-weather="clear"')
        self.assertContains(response, reverse('home_weather'))
        get.assert_not_called()

    def test_visitors_cannot_choose_the_weather(self):
        response = self.client.get(reverse('home') + '?weather=snow')
        self.assertContains(response, 'data-weather="clear"')
        self.assertNotContains(response, 'data-weather-forced')

    def test_a_superuser_can_look_at_any_weather(self):
        self.client.force_login(create_user(username='boss', is_superuser=True, is_staff=True))
        response = self.client.get(reverse('home') + '?weather=thunder')
        self.assertContains(response, 'data-weather="thunder"')
        self.assertContains(response, 'data-weather-forced')
        self.assertContains(self.client.get(reverse('home') + '?weather=<b>'), 'data-weather="clear"')
