"""The open monthly olympiad (on the 14th of every month) and the training olympiads that are always open.

Both are ordinary contests marked with a contest tag. The functions take the model classes as arguments, so the
data migration that creates the first olympiads (0217) can pass its historical models and the management
commands the real ones.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils.formats import date_format
from django.utils.translation import get_language, gettext

MONTHLY_TAG = 'monthly'
TRAINING_TAG = 'training'
TAG_COLORS = {MONTHLY_TAG: '#d9822b', TRAINING_TAG: '#1d8a5c'}
TAG_DESCRIPTIONS = {
    MONTHLY_TAG: 'Открытая олимпиада ОшГУ: каждый месяц 14 числа.',
    TRAINING_TAG: 'Тренировка: открыта всегда.',
}
# What the tag shows on the site: the tag names themselves are Latin slugs.
TAG_LABELS = {MONTHLY_TAG: 'ежемесячное', TRAINING_TAG: 'тренировка'}

OSH = ZoneInfo('Asia/Bishkek')
MONTHLY_DAY = 14
MONTHLY_START = time(18, 0)
MONTHLY_LENGTH = timedelta(hours=3)
# IOI before 2016: a problem scores its best submission's share of passed tests. The 2016 format scores an
# unbatched problem by its worst test, and the olympiad problems have no batches and 0-point samples.
MONTHLY_FORMAT = 'ioi'

MONTHS = ('январь', 'февраль', 'март', 'апрель', 'май', 'июнь',
          'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь')
MONTHS_GENITIVE = ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня',
                   'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря')

MONTHLY_DESCRIPTION = '''Открытая олимпиада ОшГУ по программированию: каждый месяц 14 числа, \
18:00–21:00 по времени Оша. Участвовать может любой.

- 7 задач, от простых до сложных.
- Баллы начисляются за каждый пройденный тест.
- Вопросы жюри — на вкладке «Вопросы».
- После окончания результаты открыты всем, соревнование можно пройти виртуально.
'''

TRAINING_DESCRIPTION = '''Тренировка: открыта всегда, время у каждого своё. В рейтинг не идёт.
'''

# Levels of the training olympiads: name, share of the archive sorted by difficulty, minutes per participant.
TRAINING_LEVELS = (
    ('novice', 'Новичок', (0.0, 0.25), 120),
    ('beginner', 'Начинающий', (0.25, 0.5), 150),
    ('middle', 'Средний', (0.5, 0.75), 180),
    ('advanced', 'Продвинутый', (0.75, 1.0), 180),
)
TRAINING_SETS_PER_LEVEL = 2
TRAINING_PROBLEMS = 5
TRAINING_YEARS = 5


def training_order(key):
    """Sort key of a training olympiad: from the easiest level to the hardest, then by variant."""
    for index, (code, _title, _share, _minutes) in enumerate(TRAINING_LEVELS):
        prefix = 'train' + code
        if key.startswith(prefix) and key[len(prefix):].isdigit():
            return index, int(key[len(prefix):]), key
    return len(TRAINING_LEVELS), 0, key


def monthly_start(year, month):
    return datetime.combine(datetime(year, month, MONTHLY_DAY).date(), MONTHLY_START, tzinfo=OSH)


def monthly_key(year, month):
    return 'monthly%d%02d' % (year, month)


def monthly_name(year, month):
    return 'Открытая олимпиада ОшГУ, %s %d' % (MONTHS[month - 1], year)


def monthly_dates(now, count):
    """(year, month) of the next `count` monthly olympiads that have not ended by `now`."""
    local = now.astimezone(OSH)
    year, month = local.year, local.month
    result = []
    while len(result) < count:
        if monthly_start(year, month) + MONTHLY_LENGTH > now:
            result.append((year, month))
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return result


def date_label(value):
    """'14 января, 18:00' in the time of Osh."""
    local = value.astimezone(OSH)
    return '%d %s, %s' % (local.day, MONTHS_GENITIVE[local.month - 1], local.strftime('%H:%M'))


def page_date_label(value):
    """date_label in the language of the page: '14 января, 18:00', '14-январь, 18:00', 'January 14, 18:00'."""
    if get_language() == 'ru':
        return date_label(value)
    text = date_format(value.astimezone(OSH), gettext('j E, H:i'))
    # Kyrgyz month names are lowercase inside a date: «14-январь».
    return text.lower() if get_language() == 'ky' else text


def ensure_tag(ContestTag, name):
    tag, _ = ContestTag.objects.get_or_create(
        name=name, defaults={'color': TAG_COLORS[name], 'description': TAG_DESCRIPTIONS[name]})
    return tag


def jury(Profile):
    """Authors of the new olympiads: the site administrators."""
    return list(Profile.objects.filter(user__is_superuser=True).order_by('id'))


def ensure_monthly(Contest, ContestTag, Profile, now, count=6):
    """Hidden blanks of the next `count` monthly olympiads; existing ones are not touched. Returns the new ones."""
    tag = ensure_tag(ContestTag, MONTHLY_TAG)
    authors = jury(Profile)
    created = []
    for year, month in monthly_dates(now, count):
        key = monthly_key(year, month)
        if Contest.objects.filter(key=key).exists():
            continue
        start = monthly_start(year, month)
        contest = Contest.objects.create(
            key=key, name=monthly_name(year, month), description=MONTHLY_DESCRIPTION,
            summary='Открытая олимпиада ОшГУ по программированию, %s.' % date_label(start),
            start_time=start, end_time=start + MONTHLY_LENGTH, format_name=MONTHLY_FORMAT,
            is_visible=False, is_rated=False, use_clarifications=True, publish_problems_after_end=True,
            results_public_after_end=True, scoreboard_visibility='V')
        contest.tags.add(tag)
        if authors:
            contest.authors.add(*authors)
        created.append(contest)
    return created


def archive_problems(Problem):
    """Public archive problems with a difficulty, easiest first."""
    return list(Problem.objects.filter(is_public=True, is_listed=True, is_organization_private=False,
                                       difficulty__isnull=False)
                .order_by('difficulty', 'id').values_list('id', flat=True))


def pick_sets(problem_ids, lo, hi, sets, size):
    """`sets` disjoint sets of `size` problems spread over the share [lo, hi) of the sorted list."""
    part = problem_ids[int(len(problem_ids) * lo):int(len(problem_ids) * hi)]
    need = sets * size
    if len(part) < need:
        return []
    step = len(part) / need
    chosen = [part[int(i * step)] for i in range(need)]
    # Set k gets every sets-th problem, so each set runs from easier to harder inside the level.
    return [chosen[k::sets] for k in range(sets)]


def ensure_training(Contest, ContestTag, ContestProblem, Problem, Profile, now):
    """Training olympiads from the archive; a level that already has its olympiads is skipped."""
    tag = ensure_tag(ContestTag, TRAINING_TAG)
    authors = jury(Profile)
    problems = archive_problems(Problem)
    created = []
    for code, title, (lo, hi), minutes in TRAINING_LEVELS:
        keys = ['train%s%d' % (code, n + 1) for n in range(TRAINING_SETS_PER_LEVEL)]
        if Contest.objects.filter(key__in=keys).exists():
            continue
        for key, ids in zip(keys, pick_sets(problems, lo, hi, TRAINING_SETS_PER_LEVEL, TRAINING_PROBLEMS)):
            number = keys.index(key) + 1
            contest = Contest.objects.create(
                key=key, name='Тренировка: %s, вариант %d' % (title, number), description=TRAINING_DESCRIPTION,
                summary='Тренировка, уровень «%s». Открыта всегда.' % title,
                start_time=now, end_time=now + timedelta(days=365 * TRAINING_YEARS),
                time_limit=timedelta(minutes=minutes), format_name=MONTHLY_FORMAT, is_visible=True,
                is_rated=False, use_clarifications=True, publish_problems_after_end=False,
                results_public_after_end=True, scoreboard_visibility='V', anticheat_enabled=False)
            contest.tags.add(tag)
            if authors:
                contest.authors.add(*authors)
            for order, problem_id in enumerate(ids, 1):
                ContestProblem.objects.create(contest=contest, problem_id=problem_id, points=100, partial=True,
                                              order=order)
            created.append(contest)
    return created
