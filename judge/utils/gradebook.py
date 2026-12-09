"""Marks of a course with a grading system: lesson, quarter (or semester) and year results.

Every graded work gives a percent and a mark (5, 4, 3, 2 by the thresholds). A lesson's mark is the weighted
average of its works; a quarter is the average of its lesson marks, as in a paper journal, a lesson weighing as
much as its heaviest work (a control work counts for more); the year is the average of the quarters. The
teacher's own mark (CourseMark) replaces the calculated one.

On the 100-point scale the quarter and the course are the weighted share of the works that have a result: a lesson
not done yet is not counted as a zero.
"""
import math
from dataclasses import dataclass, field

from django.utils import timezone

from judge.models import Course, CourseBlock, CourseEnrollment, CourseMark, CourseWork
from judge.utils import course_logic as logic

YEAR = 9  # CourseMark.period of the year mark
MARKS = (5, 4, 3, 2)
WEIGHTS = {'class': 1, 'practice': 2, 'home': 1, 'test': 1, 'check': 3}
THRESHOLDS = {'5': 85, '4': 70, '3': 50}
PERIODS = {Course.SCHOOL: 4, Course.UNIVERSITY: 2}
MAX_PERIODS = 4
MAX_WEIGHT = 10
SHOW = ('five', 'percent', 'none')          # 5-4-3-2, 100 points, or only passing the course
METHODS = ('marks', 'percent')
CERTIFICATE = ('mark', 'percent', 'none')   # what the certificate says about the result


def defaults(kind):
    return {'show': 'five', 'method': 'marks', 'round_from': 0.5, 'periods': PERIODS.get(kind, 0),
            'cert': 'mark' if kind else 'none', 'min_mark': 3 if kind else 0, 'hide': False, 'need_lessons': 100,
            'by_period': bool(kind),    # a certificate for each quarter passed, not only for the whole course
            'thresholds': dict(THRESHOLDS), 'weights': dict(WEIGHTS)}


def _number(value, low, high, default):
    try:
        value = float(str(value).replace(',', '.'))
    except (TypeError, ValueError):
        return default
    return value if low <= value <= high else default


def clean_config(raw, kind):
    """Settings from the database or a form; every broken value is replaced by the default."""
    cfg = defaults(kind)
    raw = raw if isinstance(raw, dict) else {}
    if raw.get('show') in SHOW:
        cfg['show'] = raw['show']
    if raw.get('method') in METHODS:
        cfg['method'] = raw['method']
    if raw.get('cert') in CERTIFICATE:
        cfg['cert'] = raw['cert']
    cfg['min_mark'] = int(_number(raw.get('min_mark'), 0, 5, cfg['min_mark']))
    cfg['hide'] = raw.get('hide') in (True, '1', 'on')
    cfg['need_lessons'] = int(_number(raw.get('need_lessons'), 1, 100, 100))
    if raw.get('by_period') in (True, 'yes'):
        cfg['by_period'] = True
    elif raw.get('by_period') in (False, 'no'):
        cfg['by_period'] = False
    if cfg['show'] == 'none':
        cfg['cert'], cfg['min_mark'] = 'none', 0
    cfg['round_from'] = _number(raw.get('round_from'), 0.1, 0.9, cfg['round_from'])
    cfg['periods'] = int(_number(raw.get('periods'), 0, MAX_PERIODS, cfg['periods']))
    cfg['by_period'] = cfg['by_period'] and cfg['periods'] > 0
    given = raw.get('thresholds') if isinstance(raw.get('thresholds'), dict) else {}
    steps = {key: int(_number(given.get(key), 1, 100, THRESHOLDS[key])) for key in THRESHOLDS}
    if steps['5'] > steps['4'] > steps['3']:
        cfg['thresholds'] = steps
    weights = raw.get('weights') if isinstance(raw.get('weights'), dict) else {}
    cfg['weights'] = {key: _number(weights.get(key), 0, MAX_WEIGHT, value) for key, value in WEIGHTS.items()}
    return cfg


def config(course):
    return clean_config(course.grading, course.kind)


def marks_hidden(course):
    cfg = config(course)
    return cfg['hide'] or cfg['show'] == 'none'


def learner_sees_marks(course):
    cfg = config(course)
    return bool(course.kind) and cfg['show'] != 'none' and not cfg['hide']


def mark_of(percent, cfg):
    for mark in MARKS[:-1]:
        if percent >= cfg['thresholds'][str(mark)] - 1e-9:
            return mark
    return 2


def round_mark(value, cfg):
    whole = math.floor(value + 1e-9)
    return int(min(5, max(2, whole + (value - whole >= cfg['round_from'] - 1e-9))))


def typical_percent(mark, cfg):
    """The percent standing for a mark put by hand: the middle of its range."""
    mark = min(5, max(2, mark))
    steps = [0, cfg['thresholds']['3'], cfg['thresholds']['4'], cfg['thresholds']['5'], 100]
    return (steps[mark - 2] + steps[mark - 1]) / 2 if mark > 2 else steps[1] / 2


def period_of(lesson, cfg):
    """The quarter a lesson counts in: one without a quarter (or beyond the last) belongs to the nearest."""
    if not cfg['periods']:
        return 0
    return min(max(lesson.period, 1), cfg['periods'])


@dataclass(frozen=True)
class Entry:
    work: str
    percent: float
    mark: int


@dataclass(frozen=True)
class Result:
    average: float   # weighted average of the marks, two decimals
    percent: int
    mark: int
    by_hand: bool = False


def entry(work, percent, cfg):
    percent = min(100.0, max(0.0, float(percent)))
    return Entry(work, percent, mark_of(percent, cfg))


def manual_entry(work, mark, percent, cfg):
    if mark:
        return Entry(work, typical_percent(mark, cfg), mark)
    return entry(work, percent or 0, cfg)


def _result(average, percent, cfg, by_hand=False):
    # On the 100-point scale the colour follows the percent that is printed, not an average of the works' marks.
    by_marks = cfg['method'] == 'marks' and cfg['show'] != 'percent'
    mark = round_mark(average, cfg) if by_marks else mark_of(percent, cfg)
    return Result(round(average, 2), int(percent + 0.5), mark, by_hand)


def average(entries, cfg):
    """The weighted result of works; None when there is nothing with a weight."""
    pairs = [(cfg['weights'].get(item.work, 1), item) for item in entries]
    total = sum(weight for weight, _item in pairs)
    if not total:
        return None
    return _result(sum(w * item.mark for w, item in pairs) / total,
                   sum(w * item.percent for w, item in pairs) / total, cfg)


def of_lessons(lessons, cfg):
    """The result of a quarter from [(lesson result, weight)]."""
    total = sum(weight for _result_, weight in lessons)
    if not total:
        return None
    return _result(sum(w * (r.mark if cfg['method'] == 'marks' else r.average) for r, w in lessons) / total,
                   sum(w * r.percent for r, w in lessons) / total, cfg)


def points_of(blocks, entries, own, result, cfg):
    """(earned, possible) weight of one lesson on the 100-point scale."""
    weights = cfg['weights']
    counts = {}
    for block in blocks:
        if block.graded:
            counts[block.work_kind] = counts.get(block.work_kind, 0) + 1
    if '' in own:   # the teacher's mark for the whole lesson
        possible = sum(weights.get(kind, 1) * n for kind, n in counts.items()) or 1
        return possible * result.percent, possible
    earned = possible = 0.0
    for kind in {item.work for item in entries}:   # a work without a result is not counted as a zero
        if kind in own:
            total = weights.get(kind, 1) * max(counts.get(kind, 0), 1)
            possible += total
            earned += total * next(item.percent for item in entries if item.work == kind)
        else:
            done = [item.percent for item in entries if item.work == kind]
            possible += weights.get(kind, 1) * len(done)
            earned += weights.get(kind, 1) * sum(done)
    return earned, possible


def gathered(pairs, cfg):
    """The result from [(earned, possible)] of lessons; None while nothing has been marked."""
    possible = sum(p for _earned, p in pairs)
    earned = sum(e for e, _possible in pairs)
    if not possible:
        return None
    percent = earned / possible
    return Result(float(mark_of(percent, cfg)), int(percent + 0.5), mark_of(percent, cfg))


def hand_result(mark, cfg):
    item = manual_entry('', mark.mark, mark.percent, cfg)
    return Result(float(item.mark), int(item.percent + 0.5), item.mark, True)


def block_entry(block, state, deadline_passed, cfg):
    """What one graded block says about the learner; None when there is no result yet."""
    done = False
    if block.type == CourseBlock.TEST:
        done = state.attempts > 0
    elif block.type == CourseBlock.ASSIGNMENT:
        if state.work is not None and state.work.status != CourseWork.RETURNED:
            if state.work.status != CourseWork.GRADED:
                return None   # waiting for the check
            done = True
    else:
        done = state.score > 0
    if done:
        return entry(block.work_kind, 100 * state.score / state.maximum, cfg) if state.maximum else None
    if deadline_passed and block.is_required:
        return entry(block.work_kind, 0, cfg)
    return None


@dataclass
class Book:
    """The marks of one learner."""
    entries: dict = field(default_factory=dict)   # {lesson id: [Entry]}
    lessons: dict = field(default_factory=dict)   # {lesson id: Result}
    periods: dict = field(default_factory=dict)   # {period: Result}
    year: Result = None


def taught_periods(lessons, cfg):
    """The quarters that have lessons."""
    return sorted({period_of(lesson, cfg) for lesson in lessons} - {0})


def build(progress, manual, cfg, now=None):
    """The marks from a learner's progress and the teacher's own marks (CourseMark rows)."""
    now = now or timezone.now()
    by_lesson, totals = {}, {}
    for mark in manual:
        if mark.lesson_id:
            by_lesson.setdefault(mark.lesson_id, {})[mark.work] = mark
        else:
            totals[mark.period] = mark
    book = Book()
    in_period, points, marked = {}, {}, set()
    for lesson in progress.lessons:
        # A deadline that passed before the learner joined is not missed work: they were not there.
        joined = progress.enrollment.joined
        # Nor is it missed while late work is still accepted.
        passed = logic.lesson_is_closed(progress.enrollment.course, lesson, now) and \
            (joined is None or lesson.deadline > joined)
        entries = []
        for block in progress.blocks.get(lesson.id, ()):
            if block.graded:
                item = block_entry(block, progress.states[block.id], passed, cfg)
                if item:
                    entries.append(item)
        own = by_lesson.get(lesson.id, {})
        entries = [item for item in entries if item.work not in own]
        entries += [manual_entry(work, m.mark, m.percent, cfg) for work, m in own.items() if work]
        result = average(entries, cfg)
        if '' in own:   # the teacher's mark for the whole lesson
            result = hand_result(own[''], cfg)
            entries = [Entry('class', float(result.percent), result.mark)]
        period = period_of(lesson, cfg)
        if result is None:
            continue
        # Only lessons with a result count: a lesson not done yet is not a zero while the course goes on.
        points.setdefault(period, []).append(
            points_of(progress.blocks.get(lesson.id, ()), entries, own, result, cfg))
        marked.add(period)
        book.entries[lesson.id] = entries
        book.lessons[lesson.id] = result
        weight = max((cfg['weights'].get(item.work, 1) for item in entries), default=1)
        if '' in own:
            # The teacher replaced the whole lesson: it keeps the weight of the lesson's own works.
            weight = max([cfg['weights'].get(b.work_kind, 1) for b in progress.blocks.get(lesson.id, ()) if b.graded],
                         default=1)
        in_period.setdefault(period, []).append((result, weight))
    periods = cfg['periods']
    on_points = cfg['show'] == 'percent'
    for period in range(1, periods + 1):
        if period in totals:
            result = hand_result(totals[period], cfg)
        elif on_points:
            result = gathered(points.get(period, []), cfg) if period in marked else None
        else:
            result = of_lessons(in_period.get(period, []), cfg)
        if result:
            book.periods[period] = result
    if YEAR in totals:
        book.year = hand_result(totals[YEAR], cfg)
    elif on_points:
        # Points are the weighted share of the works that have a result.
        book.year = gathered([pair for pairs in points.values() for pair in pairs], cfg) if marked else None
    elif cfg['by_period'] and set(taught_periods(progress.lessons, cfg)) - set(book.periods):
        book.year = None   # a quarter was not taken (yet): no year mark, and nothing counts as zero for it
    elif periods and book.periods:
        results = list(book.periods.values())
        book.year = _result(sum(r.mark for r in results) / len(results),
                            sum(r.percent for r in results) / len(results), cfg)
    elif not periods:
        book.year = of_lessons([item for items in in_period.values() for item in items], cfg)
    return book


def for_rows(course, rows):
    """{enrollment id: Book} for rows of {'enrollment', 'progress'}; one query for the teacher's marks."""
    cfg = config(course)
    manual = {}
    for mark in CourseMark.objects.filter(enrollment_id__in=[row['enrollment'].id for row in rows]):
        manual.setdefault(mark.enrollment_id, []).append(mark)
    return {row['enrollment'].id: build(row['progress'], manual.get(row['enrollment'].id, []), cfg) for row in rows}


def for_enrollment(enrollment, progress=None):
    progress = progress or logic.build_progress(enrollment)
    return build(progress, list(CourseMark.objects.filter(enrollment=enrollment)), config(enrollment.course))


def passed_periods(enrollment, progress, book=None):
    """The quarters a learner has passed: enough of their lessons done, nothing waiting for a check and the mark
    not below the threshold. A quarter mark given by the teacher counts by itself (studied elsewhere)."""
    cfg = config(enrollment.course)
    if not cfg['periods']:
        return []
    book = book or for_enrollment(enrollment, progress)
    done = []
    for period in taught_periods(progress.lessons, cfg):
        result = book.periods.get(period)
        if result is not None and result.mark < cfg['min_mark']:
            continue
        if result is not None and result.by_hand:
            done.append(period)
            continue
        lessons = [x for x in progress.counted if period_of(x, cfg) == period]
        if not lessons:
            continue
        waiting = any(state.work is not None and state.work.status == CourseWork.PENDING
                      for x in lessons for b in progress.blocks.get(x.id, ()) if b.graded
                      for state in [progress.states[b.id]])
        complete = sum(1 for x in lessons if progress.complete[x.id])
        if not waiting and 100 * complete >= cfg['need_lessons'] * len(lessons):
            done.append(period)
    return done


def result_snapshot(enrollment, progress=None):
    """The marks as stored with a certificate: {'year': [mark, percent] or None, 'periods': {'1': [...]}}."""
    book = for_enrollment(enrollment, progress)
    return {'year': [book.year.mark, book.year.percent] if book.year else None,
            'periods': {str(period): [r.mark, r.percent] for period, r in sorted(book.periods.items())}}


def keep_certificate_marks(enrollment):
    """After the teacher changes a mark: an issued certificate follows. Nothing else rewrites it."""
    row = CourseEnrollment.objects.filter(id=enrollment.id, certificate_code__isnull=False).first()
    if row is None:
        return
    snapshot = result_snapshot(enrollment)
    stored = row.certificate_result or {}
    for key in ('done', 'date'):
        if key in stored:
            snapshot[key] = stored[key]
    CourseEnrollment.objects.filter(id=row.id).update(certificate_result=snapshot)


def certificate_parts(enrollment):
    """The quarters named on a certificate that does not cover the whole course; [] for a full certificate."""
    if enrollment.completed_at is not None:
        return []
    return list((enrollment.certificate_result or {}).get('done', []))


def certificate_marks(enrollment):
    """(final value or None, {period: value}) to print on the certificate, as the course settings say; None for
    nothing. A certificate for some quarters names only those and no final mark."""
    cfg = config(enrollment.course)
    if cfg['cert'] == 'none':
        return None
    stored = enrollment.certificate_result or result_snapshot(enrollment)
    parts = certificate_parts(enrollment)
    year = None if parts else stored.get('year')

    def value(pair):
        return str(pair[0]) if cfg['cert'] == 'mark' else '%d/100' % pair[1]

    periods = {int(period): value(pair) for period, pair in stored.get('periods', {}).items()
               if not parts or int(period) in parts}
    if not periods and not year:
        return None
    return value(year) if year else None, dict(sorted(periods.items()))
