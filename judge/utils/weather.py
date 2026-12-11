"""The weather in Osh for the sky of the home page (open-meteo.com, free and without a key).

Only the server asks the service, and rarely: the answer is shared by everybody through the cache. Pages read what is
already there; the one request that refreshes it is the small /home-weather/ one, never the page itself. When the
service cannot be reached the last known weather stays for a few hours, after that the sky is clear.
requests takes an outgoing proxy from the usual HTTPS_PROXY variable.
"""
import logging
import time

import requests
from django.core.cache import cache

URL = 'https://api.open-meteo.com/v1/forecast'
PARAMS = {'latitude': 40.5283, 'longitude': 72.7985, 'current': 'weather_code'}
TIMEOUT = 3
KEY = 'hm:weather'
RETRY_KEY = 'hm:weather:asked'
FRESH_SECONDS = 20 * 60
RETRY_SECONDS = 5 * 60
KEEP_SECONDS = 3 * 3600

logger = logging.getLogger(__name__)


def sky_of(code):
    """A WMO weather code as one of: clear, partly, cloudy, fog, rain, snow."""
    if code <= 1:
        return 'clear'
    if code == 2:
        return 'partly'
    if code == 3:
        return 'cloudy'
    if code in (45, 48):
        return 'fog'
    if 71 <= code <= 77 or code in (85, 86):
        return 'snow'
    return 'rain'


def _ask():
    try:
        response = requests.get(URL, params=PARAMS, timeout=TIMEOUT)
        response.raise_for_status()
        return sky_of(int(response.json()['current']['weather_code']))
    except (requests.RequestException, KeyError, TypeError, ValueError) as error:
        logger.warning('No weather from %s: %s', URL, error)
        return None


def current():
    """{'weather': ..., 'live': whether the service has answered lately}, refreshing it when it is old."""
    last = cache.get(KEY)
    # cache.add: one request goes to the service, the others go on with what they have.
    if (last is None or time.time() - last['at'] >= FRESH_SECONDS) and cache.add(RETRY_KEY, True, RETRY_SECONDS):
        sky = _ask()
        if sky:
            last = {'weather': sky, 'at': time.time()}
            cache.set(KEY, last, KEEP_SECONDS)
    return {'weather': last['weather'] if last else 'clear', 'live': last is not None}


def known():
    """The weather already in the cache, for the page itself: it never waits for the service."""
    last = cache.get(KEY)
    return last['weather'] if last else 'clear'
