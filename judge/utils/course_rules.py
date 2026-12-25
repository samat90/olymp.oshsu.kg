"""Rules of tests and deadlines, inherited course -> module -> lesson -> step, and who may enrol.

A value that is not set on a level comes from the level above; nothing set anywhere means the default, and by
default attempts are not limited. Course values live in Course.options, module and lesson values in their
`rules`, step values in CourseBlock.data.
"""
import datetime
import hmac

from django.utils import timezone

DEFAULTS = {'attempts': 0, 'pause': 0, 'pass_percent': 0, 'shuffle': False, 'show_answers': True, 'late': False}
NUMBERS = {'attempts': (0, 100), 'pause': (0, 10080), 'pass_percent': (0, 100)}   # pause is in minutes
KEYS = tuple(DEFAULTS)
STEP_KEYS = tuple(key for key in KEYS if key != 'late')   # a step has no deadline of its own


def parse(key, value):
    """The value of a rule from a form or the database; None when it is not set or makes no sense."""
    if key in NUMBERS:
        low, high = NUMBERS[key]
        try:
            number = int(str(value).strip())
        except ValueError:
            return None
        return number if low <= number <= high else None
    if value in (True, '1'):
        return True
    if value in (False, '0'):
        return False
    return None


def own(source, keys=KEYS):
    """Only the rules set on this level."""
    source = source if isinstance(source, dict) else {}
    found = ((key, parse(key, source.get(key))) for key in keys if source.get(key) is not None)
    return {key: value for key, value in found if value is not None}


def replaced(source, values, keys=KEYS):
    """A copy of `source` with the rules `keys` set to `values`; the ones missing there are inherited again."""
    source = source if isinstance(source, dict) else {}
    kept = {key: value for key, value in source.items() if key not in keys}
    return {**kept, **own(values, keys)}


def resolve(*levels):
    """The rules in force: later (nearer) levels win."""
    merged = dict(DEFAULTS)
    for level in levels:
        merged.update(own(level))
    return merged


def _levels(course, lesson):
    return course.options, lesson.module.rules if lesson.module_id else None, lesson.rules


def of_lesson(course, lesson):
    return resolve(*_levels(course, lesson))


def of_block(course, lesson, block):
    return resolve(*_levels(course, lesson), own(block.data, STEP_KEYS))


def wait_seconds(rules, last_attempt_at, now=None):
    """How long until the next attempt is allowed; 0 when it is allowed now."""
    if not rules['pause'] or last_attempt_at is None:
        return 0
    left = last_attempt_at + datetime.timedelta(minutes=rules['pause']) - (now or timezone.now())
    return max(0, int(left.total_seconds()))


def read_date(value):
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        return None


def enrollment_open(course, today=None):
    """May somebody new join now? Those who joined earlier are not affected."""
    options = course.options if isinstance(course.options, dict) else {}
    if options.get('enroll_open') is False:
        return False
    today = today or timezone.localdate()
    start, end = read_date(options.get('enroll_from')), read_date(options.get('enroll_until'))
    return (start is None or start <= today) and (end is None or today <= end)


PIN_MAX = 20


def clean_pin(value):
    """A PIN as typed, without spaces; at most PIN_MAX characters."""
    return ''.join(str(value or '').split())[:PIN_MAX]


def enroll_pin(course):
    """The PIN a newcomer types to enrol; '' when the course has none."""
    pin = (course.options if isinstance(course.options, dict) else {}).get('enroll_pin')
    return pin if isinstance(pin, str) else ''


def pin_matches(course, value):
    pin = enroll_pin(course)
    return not pin or hmac.compare_digest(clean_pin(value).encode(), pin.encode())


def comments_on(course):
    return (course.options if isinstance(course.options, dict) else {}).get('comments') is not False


def _options(course):
    return course.options if isinstance(course.options, dict) else {}


def is_paid(course):
    return _options(course).get('paid') is True


def price(course):
    value = _options(course).get('price')
    return value if isinstance(value, str) and is_paid(course) else ''


def by_request(course):
    """Newcomers send a request and the team approves it; a paid course is always joined this way."""
    return _options(course).get('by_request') is True or is_paid(course)


def seats(course):
    """How many learners the course takes; 0 when there is no limit."""
    value = _options(course).get('seats')
    return value if isinstance(value, int) and value > 0 else 0


def is_full(course):
    limit = seats(course)
    return bool(limit) and course.enrollments_count >= limit


def may_leave(course):
    return _options(course).get('leave') is not False


def shows_count(course):
    return _options(course).get('show_count') is not False


def announcement(course):
    value = _options(course).get('announcement')
    return value if isinstance(value, str) else ''
