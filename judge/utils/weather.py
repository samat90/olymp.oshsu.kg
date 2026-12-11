"""The weather in Osh for the sky of the home page.

Two free services without keys: the report (METAR) of Osh airport, which is what is really seen there (rain, snow,
mist, thunder), and the forecast model of open-meteo.com for the share of cloud, which the airport does not report
when the clouds are high. Only the server asks them, and rarely: the answer is shared by everybody through the cache.
Pages read what is already there; the one request that refreshes it is the small /home-weather/ one, never the page
itself. When the services cannot be reached the last known weather stays for a few hours, after that the sky is clear.
requests takes an outgoing proxy from the usual HTTPS_PROXY variable.
"""
import logging
import time

import requests
from django.core.cache import cache

URL = 'https://api.open-meteo.com/v1/forecast'
PARAMS = {'latitude': 40.5283, 'longitude': 72.7985, 'current': 'weather_code,cloud_cover'}
METAR_URL = 'https://aviationweather.gov/api/data/metar'
METAR_PARAMS = {'ids': 'UCFO', 'format': 'json'}
METAR_MAX_AGE = 2 * 3600
SKIES = ('clear', 'partly', 'cloudy', 'fog', 'rain', 'snow', 'thunder')
TIMEOUT = 3
KEY = 'hm:weather'
RETRY_KEY = 'hm:weather:asked'
FRESH_SECONDS = 15 * 60
RETRY_SECONDS = 5 * 60
KEEP_SECONDS = 3 * 3600

logger = logging.getLogger(__name__)


def _of_model(code, cover):
    """A WMO weather code and the share of cloud as one of SKIES."""
    if code >= 95:
        return 'thunder'
    if code in (45, 48):
        return 'fog'
    if 71 <= code <= 77 or code in (85, 86):
        return 'snow'
    if code >= 51:
        return 'rain'
    if code == 3 or cover >= 70:
        return 'cloudy'
    if code == 2 or cover >= 30:
        return 'partly'
    return 'clear'


def _of_report(report):
    """What the airport sees. VC means "in the vicinity": thunder counts from there, mist does not."""
    words = (report.get('wxString') or '').split()
    here = ' '.join(word for word in words if not word.startswith('VC'))
    if any('TS' in word for word in words):
        return 'thunder'
    for sky, signs in (('snow', ('SN', 'SG', 'PL')), ('rain', ('RA', 'DZ')), ('fog', ('FG', 'BR', 'HZ'))):
        if any(sign in here for sign in signs):
            return sky
    covers = {layer.get('cover') for layer in report.get('clouds') or []}
    if covers & {'BKN', 'OVC', 'OVX'}:
        return 'cloudy'
    return 'partly' if 'SCT' in covers else 'clear'


def _combine(seen, model):
    clouds = ('clear', 'partly', 'cloudy')
    if seen is None:
        return model
    if seen not in clouds or model is None:
        return seen
    # The airport is dry and clear of mist: of the model only the clouds are believed.
    return max(seen, model if model in clouds else 'cloudy', key=clouds.index)


def _get(url, params):
    response = requests.get(url, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def _ask():
    """What both services say now, or None when neither answers."""
    errors = (requests.RequestException, KeyError, IndexError, TypeError, ValueError, AttributeError)
    model = seen = code = cover = report = None
    try:
        now = _get(URL, PARAMS)['current']
        code, cover = int(now['weather_code']), int(now.get('cloud_cover') or 0)
        model = _of_model(code, cover)
    except errors as error:
        logger.warning('No weather from %s: %r', URL, error)
    try:
        latest = _get(METAR_URL, METAR_PARAMS)[0]
        if time.time() - latest['obsTime'] < METAR_MAX_AGE:
            seen, report = _of_report(latest), latest.get('rawOb')
    except errors as error:
        logger.warning('No report from %s: %r', METAR_URL, error)
    sky = _combine(seen, model)
    return sky and {'weather': sky, 'code': code, 'cloud_cover': cover, 'report': report}


def current():
    """{'weather': ..., 'live': whether a service has answered lately, and what it said}, refreshed when old."""
    last = cache.get(KEY)
    # cache.add: one request goes to the services, the others go on with what they have.
    if (last is None or time.time() - last['at'] >= FRESH_SECONDS) and cache.add(RETRY_KEY, True, RETRY_SECONDS):
        answer = _ask()
        if answer:
            last = dict(answer, at=time.time())
            cache.set(KEY, last, KEEP_SECONDS)
    if not last:
        return {'weather': 'clear', 'live': False}
    return {'weather': last['weather'], 'live': True, 'code': last.get('code'),
            'cloud_cover': last.get('cloud_cover'), 'report': last.get('report')}


def known():
    """The weather already in the cache, for the page itself: it never waits for the services."""
    last = cache.get(KEY)
    return last['weather'] if last else 'clear'
