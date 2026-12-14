"""Limits on wrong passwords and wrong two-factor codes.

nginx counts requests per address; here the failures themselves are counted, so a password cannot be guessed
from many addresses at once, and a guessed password does not let anyone try all the codes of the second step.
The counters live in the cache and expire on their own: a locked account opens again after the window.
"""
import hashlib

from django.core.cache import cache

WINDOW = 15 * 60

# (counter, how many failures are allowed in the window)
LOGIN_PER_USER_AND_ADDRESS = 10   # the owner who forgot the password, from their own address
LOGIN_PER_USER = 50               # guessing one account from many addresses
LOGIN_PER_ADDRESS = 200           # one address trying many accounts; a whole class may sit behind it
SECOND_STEP_PER_USER = 10         # one-time codes after a correct password


def _key(*parts):
    raw = ':'.join(str(part) for part in parts)
    return 'lg:' + hashlib.sha256(raw.encode()).hexdigest()[:32]


def _count(key):
    return cache.get(key) or 0


def _add(key):
    if cache.add(key, 1, WINDOW):
        return
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, WINDOW)


def _login_keys(username, address):
    name = (username or '').strip().lower()
    return ((_key('u+a', name, address), LOGIN_PER_USER_AND_ADDRESS),
            (_key('u', name), LOGIN_PER_USER),
            (_key('a', address), LOGIN_PER_ADDRESS))


def login_blocked(username, address):
    return any(_count(key) >= limit for key, limit in _login_keys(username, address))


def login_failed(username, address):
    for key, limit in _login_keys(username, address):
        _add(key)


def login_passed(username, address):
    cache.delete(_login_keys(username, address)[0][0])


def second_step_blocked(profile_id):
    return _count(_key('2fa', profile_id)) >= SECOND_STEP_PER_USER


def second_step_failed(profile_id):
    _add(_key('2fa', profile_id))


def second_step_passed(profile_id):
    cache.delete(_key('2fa', profile_id))
