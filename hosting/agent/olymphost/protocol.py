"""The agent's copy of judge/utils/hosting/protocol.py (signing only); the docstring there is the spec."""
import hashlib
import hmac
import time

SKEW_MS = 5 * 60 * 1000
RESEND_SECONDS = 60
HEADER_AGENT = 'X-Agent'
HEADER_TIME = 'X-Time'
HEADER_SIGN = 'X-Sign'

PAIR_PATH = '/projects/agent/pair'
SYNC_PATH = '/projects/agent/sync'

COMMANDS = ('deploy', 'apply', 'start', 'stop', 'restart', 'delete', 'archive', 'unarchive', 'backup',
            'restore_db', 'rollback', 'cancel', 'config')
EVENTS = ('ack', 'build', 'state', 'logs', 'metrics', 'visit', 'abuse', 'backup')


def now_ms():
    return int(time.time() * 1000)


def fingerprint(key):
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def sign(key, stamp, path, body):
    """The signature of a request or an answer: `body` is bytes, `stamp` the milliseconds as an int or a str."""
    message = '%s\n%s\n%s' % (stamp, path, hashlib.sha256(body).hexdigest())
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()


def verify(key, stamp, path, body, signature):
    if not key or not signature:
        return False
    return hmac.compare_digest(sign(key, stamp, path, body), signature)


def fresh(stamp, last, now=None):
    """The time is near our clock and later than the last one taken."""
    try:
        stamp = int(stamp)
    except (TypeError, ValueError):
        return False
    now = now_ms() if now is None else now
    return abs(now - stamp) <= SKEW_MS and stamp > (last or 0)
