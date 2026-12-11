"""The weather of Osh in the sky of the home page."""
from unittest import mock

import requests
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.utils import weather


def reply(code):
    response = mock.Mock()
    response.json.return_value = {'current': {'weather_code': code}}
    return response


def service(**kwargs):
    return mock.patch.object(weather.requests, 'get', **kwargs)


def later(seconds):
    return mock.patch.object(weather.time, 'time', return_value=weather.time.time() + seconds)


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class WeatherTest(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_codes_of_the_service(self):
        for codes, sky in [((0, 1), 'clear'), ((2,), 'partly'), ((3,), 'cloudy'), ((45, 48), 'fog'),
                           ((51, 55, 61, 67, 80, 82, 95, 99), 'rain'), ((71, 77, 85, 86), 'snow')]:
            for code in codes:
                self.assertEqual(weather.sky_of(code), sky, code)

    def test_one_request_serves_everybody(self):
        with service(return_value=reply(61)) as get:
            self.assertEqual(weather.current(), {'weather': 'rain', 'live': True})
            self.assertEqual(weather.current(), {'weather': 'rain', 'live': True})
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.kwargs['timeout'], weather.TIMEOUT)

    def test_without_the_service_the_sky_is_clear_and_it_is_not_asked_again_at_once(self):
        with service(side_effect=requests.ConnectionError) as get:
            self.assertEqual(weather.current(), {'weather': 'clear', 'live': False})
            self.assertEqual(weather.current(), {'weather': 'clear', 'live': False})
        self.assertEqual(get.call_count, 1)

    def test_a_strange_answer_is_a_failure(self):
        with service(return_value=mock.Mock(json=mock.Mock(return_value={'error': True}))):
            self.assertEqual(weather.current(), {'weather': 'clear', 'live': False})

    def test_old_weather_is_asked_again(self):
        with service(return_value=reply(61)):
            weather.current()
        cache.delete(weather.RETRY_KEY)
        with later(weather.FRESH_SECONDS + 1), service(return_value=reply(73)):
            self.assertEqual(weather.current()['weather'], 'snow')

    def test_the_last_known_weather_survives_an_outage(self):
        with service(return_value=reply(45)):
            weather.current()
        cache.delete(weather.RETRY_KEY)
        with later(weather.FRESH_SECONDS + 1), service(side_effect=requests.Timeout):
            self.assertEqual(weather.current(), {'weather': 'fog', 'live': True})

    def test_reading_never_goes_to_the_network(self):
        with service() as get:
            self.assertEqual(weather.known(), 'clear')
        get.assert_not_called()


class WeatherPageTest(TestCase):
    fixtures = ['language_all.json']

    def setUp(self):
        cache.clear()

    def test_the_open_page_asks_the_site(self):
        with service(return_value=reply(3)):
            response = self.client.get(reverse('home_weather'))
        self.assertEqual(response.json(), {'weather': 'cloudy', 'live': True})

    def test_the_home_page_shows_what_is_known_without_waiting(self):
        with service() as get:
            response = self.client.get(reverse('home'))
        self.assertContains(response, 'data-weather="clear"')
        self.assertContains(response, reverse('home_weather'))
        get.assert_not_called()
