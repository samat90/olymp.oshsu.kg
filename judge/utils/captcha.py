"""«Я не робот» on the registration form, with no outside service.

The page gets a signed task: find a number that, added to a random salt, gives a SHA-256 starting with a set
number of zero bits. A browser finds it in about a second (resources/captcha.js); a script that registers
thousands of accounts must pay that second for every one of them. On top of that the form must not come back
sooner than a person could fill it in, a field hidden from people must stay empty, and every solved task is
taken once.
"""
import hashlib
import secrets
import time

from django.conf import settings
from django.core import signing
from django.core.cache import cache

SIGN_SALT = 'olymp.captcha'
MAX_AGE = 30 * 60      # the form may stay open this long
MIN_AGE = 3            # nobody fills the form in faster
MAX_NONCE = 10 ** 12


def bits():
    return getattr(settings, 'OLYMP_CAPTCHA_BITS', 16)


def min_age():
    return getattr(settings, 'OLYMP_CAPTCHA_MIN_AGE', MIN_AGE)


def issue():
    """A new task: the signed text the page gets in data-challenge."""
    salt = secrets.token_hex(8)
    return signing.dumps([salt, bits(), int(time.time())], salt=SIGN_SALT, compress=False)


def solved(salt, nonce, need):
    digest = hashlib.sha256(('%s:%s' % (salt, nonce)).encode()).digest()
    return int.from_bytes(digest, 'big') >> (256 - need) == 0


def check(value):
    """The task and its answer from the form ("<task>|<number>"): the salt if all is right, otherwise None."""
    task, sep, nonce = (value or '').rpartition('|')
    if not sep or not nonce.isdigit() or len(nonce) > len(str(MAX_NONCE)):
        return None
    try:
        salt, need, issued = signing.loads(task, salt=SIGN_SALT, max_age=MAX_AGE)
    except (signing.BadSignature, ValueError, TypeError):
        return None
    if not isinstance(salt, str) or not isinstance(need, int) or need < bits():
        return None
    if time.time() - issued < min_age():
        return None
    if not solved(salt, nonce, need):
        return None
    return salt


def use(salt):
    """Take a solved task; False if it was already used."""
    return cache.add('captcha:used:' + salt, 1, MAX_AGE + 60)


def answer(task):
    """What the page puts into the form for a task (used by the tests and by nothing on the server)."""
    salt, need, issued = signing.loads(task, salt=SIGN_SALT)
    nonce = 0
    while not solved(salt, nonce, need):
        nonce += 1
    return '%s|%d' % (task, nonce)
