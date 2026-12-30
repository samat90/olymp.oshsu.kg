"""Course rules in one place: what is open, what counts as done, test grading, the course score, certificates."""
import datetime
import hmac
import re
from collections import defaultdict
from dataclasses import dataclass, field

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Case, Exists, F, IntegerField, Max, OuterRef, Q, Value, When
from django.utils import timezone

from judge.models import CourseAttempt, CourseBlock, CourseEnrollment, CourseGradeChange, CourseLesson, \
    CourseProgress, CourseQuestion, CourseWork, Submission
from judge.utils import achievements, course_rules, give_back, work_checks

CERT_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'


def ordered_lessons(course, drafts=False):
    """Lessons in reading order: those outside modules first, then module by module."""
    lessons = list(CourseLesson.objects.filter(course=course).select_related('module'))
    if not drafts:
        lessons = [lesson for lesson in lessons if not lesson.is_draft]
    lessons.sort(key=lambda x: (x.module.order if x.module_id else -1, x.module_id or 0, x.order, x.id))
    return lessons


def blocks_by_lesson(course):
    result = defaultdict(list)
    for block in CourseBlock.objects.filter(lesson__course=course).select_related('exam').prefetch_related('questions'):
        result[block.lesson_id].append(block)
    for blocks in result.values():
        blocks.sort(key=lambda b: (b.order, b.id))
    return result


def block_max(block):
    if block.type == CourseBlock.TEST:
        return float(sum(q.points for q in block.questions.all()))
    return float(block.points) if block.graded else 0.0


def block_setting(block, key, default):
    value = block.data.get(key, default) if isinstance(block.data, dict) else default
    return default if value in (None, '') else value


def problem_ratio(profile, problem_id):
    """The best share (0..1) of test points among the user's judged submissions of a problem."""
    if not problem_id:
        return 0.0
    return problem_ratios([profile.id], [problem_id]).get((profile.id, problem_id), 0.0)


def problem_ratios(profile_ids, problem_ids, honest=True, solved=None, restored=True, lifted=None):
    """problem_ratio for many users and problems with one query: {(profile id, problem id): share}.

    With `honest`, solutions held by judge/utils/solution_checks.py count only up to the cap of their level
    (work_checks caps: copied code counts nothing, code typed by hand that looks suspicious counts half), unless a
    teacher cleared them. `solved`, when given, gets the share of the tests passed whatever the checks say: a problem
    solved with retyped code is still solved. With `restored`, a held old solution counts the share given back to it
    (judge/utils/give_back.py); `lifted`, when given, gets the keys that count more because of it."""
    if not profile_ids or not problem_ids:
        return {}
    rows = Submission.objects.filter(user_id__in=profile_ids, problem_id__in=problem_ids, status='D',
                                     case_total__gt=0)
    if not honest:
        rows = rows.annotate(ratio=F('case_points') / F('case_total')) \
            .values('user_id', 'problem_id').annotate(m=Max('ratio')).order_by()
        return {(row['user_id'], row['problem_id']): float(row['m'] or 0) for row in rows}
    rows = rows.annotate(ratio=F('case_points') / F('case_total'), held=Case(
        When(Q(cheat_check__isnull=True) | Q(cheat_check__cleared=True), then=Value(0)),
        default=F('cheat_check__level'), output_field=IntegerField()), back=Case(
        When(Q(cheat_check__isnull=True) | Q(cheat_check__cleared=True), then=Value(0)),
        default=F('cheat_check__restored'), output_field=IntegerField())) \
        .values('user_id', 'problem_id', 'held', 'back').annotate(m=Max('ratio')).order_by()
    ratios, caps, plain = {}, None, {}
    for row in rows:
        key, share, level = (row['user_id'], row['problem_id']), float(row['m'] or 0), row['held'] or 0
        if level:
            if caps is None:
                caps = work_checks.config()['caps']
            counted = min(share, caps.get(level, 0) / 100)
        else:
            counted = share
        plain[key] = max(plain.get(key, 0.0), counted)
        if level and restored and row['back']:
            counted = max(counted, share * row['back'] / 100)
        ratios[key] = max(ratios.get(key, 0.0), counted)
        if solved is not None and level < work_checks.CERTAIN:
            solved[key] = max(solved.get(key, 0.0), share)
    if lifted is not None:
        lifted.update(key for key, value in ratios.items() if value > plain.get(key, 0.0) + 1e-9)
    return ratios


@dataclass
class Activity:
    """What learners did in a course: lesson marks, test attempts, assignments and problem results."""
    marks: dict = field(default_factory=lambda: defaultdict(list))
    attempts: dict = field(default_factory=lambda: defaultdict(list))
    works: dict = field(default_factory=lambda: defaultdict(list))
    ratios: dict = field(default_factory=dict)
    solved: dict = field(default_factory=dict)
    lifted: set = field(default_factory=set)   # (profile, problem) counting more by points given back
    restored: bool = True
    exams: dict = field(default_factory=dict)  # {(profile, exam): course_exams.ExamResult}


def load_activity(enrollments, blocks, honest=True, restored=True):
    """Four queries for any number of learners and practice problems: a page with a list of learners
    or a course with hundreds of problems must not ask the database about each of them separately."""
    enrollments = list(enrollments)
    ids = [e.id for e in enrollments]
    activity = Activity(restored=restored)
    for mark in CourseProgress.objects.filter(enrollment_id__in=ids):
        activity.marks[mark.enrollment_id].append(mark)
    for attempt in CourseAttempt.objects.filter(enrollment_id__in=ids):
        activity.attempts[attempt.enrollment_id].append(attempt)
    for work in CourseWork.objects.filter(enrollment_id__in=ids).order_by('submitted', 'id'):
        activity.works[work.enrollment_id].append(work)
    problem_ids = {block.problem_id for items in blocks.values() for block in items
                   if block.type == CourseBlock.PROBLEM and block.problem_id}
    activity.ratios = problem_ratios([e.profile_id for e in enrollments], problem_ids, honest, activity.solved,
                                     restored, activity.lifted)
    exam_ids = {block.exam_id for items in blocks.values() for block in items
                if block.type == CourseBlock.EXAM and block.exam_id}
    if exam_ids:
        from judge.utils import course_exams
        activity.exams = course_exams.results([e.profile_id for e in enrollments], exam_ids)
    return activity


@dataclass
class BlockState:
    done: bool = False
    score: float = 0.0
    maximum: float = 0.0
    attempts: int = 0
    work: CourseWork = None
    pending: bool = False   # a test from «Тесты» handed in, its result not shown yet


@dataclass
class Progress:
    """Everything known about one learner in one course, loaded with a handful of queries."""
    enrollment: CourseEnrollment
    lessons: list
    blocks: dict
    states: dict = field(default_factory=dict)
    progress: dict = field(default_factory=dict)
    complete: dict = field(default_factory=dict)
    available: dict = field(default_factory=dict)
    percent: int = 0
    score_percent: int = None
    finished: bool = False
    counted: list = field(default_factory=list)
    restored: bool = False   # some points come from judge/utils/give_back.py


def lesson_is_open(lesson, now=None):
    return not lesson.is_draft and (lesson.open_at is None or lesson.open_at <= (now or timezone.now()))


def lesson_is_closed(course, lesson, now=None):
    """After the deadline tests and assignments stop accepting new work, unless late work is allowed."""
    if lesson.deadline is None or lesson.deadline >= (now or timezone.now()):
        return False
    return not course_rules.of_lesson(course, lesson)['late']


def enough_lessons(course, complete, counted):
    """The share of required lessons a certificate asks for: all of them unless the course says less."""
    grading = course.grading if isinstance(course.grading, dict) else {}
    need = grading.get('need_lessons')
    need = need if isinstance(need, int) and 1 <= need <= 100 else 100
    return 100 * sum(1 for lesson in counted if complete[lesson.id]) >= need * len(counted)


def build_progress(enrollment, lessons=None, blocks=None, activity=None, restored=True):
    course = enrollment.course
    if lessons is None:
        lessons = ordered_lessons(course)
    if blocks is None:
        blocks = blocks_by_lesson(course)
    if activity is None:
        activity = load_activity([enrollment], blocks, restored=restored)
    data = Progress(enrollment=enrollment, lessons=lessons, blocks=blocks)
    marks = {p.lesson_id: p for p in activity.marks.get(enrollment.id, ())}
    data.progress = marks
    best = {}
    counts = defaultdict(int)
    for attempt in activity.attempts.get(enrollment.id, ()):
        counts[attempt.block_id] += 1
        if attempt.block_id not in best or attempt.score > best[attempt.block_id].score:
            best[attempt.block_id] = attempt
    works, best_works = {}, {}
    for work in activity.works.get(enrollment.id, ()):
        works[work.block_id] = work
        if work.status == CourseWork.GRADED and (work.block_id not in best_works or
                                                 (work.grade or 0) >= (best_works[work.block_id].grade or 0)):
            best_works[work.block_id] = work
    for lesson in lessons:
        for block in blocks.get(lesson.id, ()):
            if not block.graded:
                continue
            state = BlockState(maximum=block_max(block))
            if block.type == CourseBlock.TEST:
                attempt = best.get(block.id)
                state.attempts = counts[block.id]
                if attempt:
                    state.score = attempt.score
                    state.done = attempt.percent >= course_rules.of_block(course, lesson, block)['pass_percent']
            elif block.type == CourseBlock.ASSIGNMENT:
                work = works.get(block.id)
                if (block.data or {}).get('mode') == 'code' and work is not None and \
                        work.status != CourseWork.PENDING and block.id in best_works:
                    work = best_works[block.id]   # code checked by tests: the best try counts
                state.work = work
                if work and work.status == CourseWork.GRADED:
                    grade = work.grade
                    if (work.signals or {}).get('restored_from') is not None:
                        if activity.restored:
                            data.restored = True
                        else:
                            grade = give_back.earned(work)
                    state.score = min(grade or 0, state.maximum)
                    need = int(block_setting(block, 'pass_percent', 0))
                    state.done = state.maximum == 0 or 100 * state.score >= need * state.maximum - 1e-6
            elif block.type == CourseBlock.EXAM:
                from judge.utils import course_exams
                result = activity.exams.get((enrollment.profile_id, block.exam_id)) if block.exam_id else None
                state.attempts = result.attempts if result else 0
                state.score, state.pending = course_exams.score_of(result, state.maximum)
                need = int(block_setting(block, 'pass_percent', 0))
                if result is not None and result.attempt is not None:
                    state.done = state.pending and need == 0 or not state.pending and (
                        state.maximum == 0 or 100 * state.score >= need * state.maximum - 1e-6)
            else:
                key = (enrollment.profile_id, block.problem_id)
                ratio = activity.ratios.get(key, 0.0)
                data.restored = data.restored or key in activity.lifted
                state.score = round(ratio * state.maximum, 2)
                need = int(block_setting(block, 'pass_percent', 100))
                state.done = block.problem_id is not None and max(ratio, activity.solved.get(key, 0.0)) * 100 >= need
            data.states[block.id] = state
    for lesson in lessons:
        mark = marks.get(lesson.id)
        done = mark is not None
        if done and lesson.mark_required and not mark.marked_at:
            done = False
        if done:
            for block in blocks.get(lesson.id, ()):
                if block.graded and block.is_required and not data.states[block.id].done:
                    done = False
                    break
        data.complete[lesson.id] = done
    counted = [lesson for lesson in lessons if lesson.is_required] or list(lessons)
    data.counted = counted
    if counted:
        data.percent = round(100 * sum(1 for lesson in counted if data.complete[lesson.id]) / len(counted))
    earned = total = 0.0
    for lesson in counted:
        for block in blocks.get(lesson.id, ()):
            if block.graded and block.is_required:
                earned += data.states[block.id].score
                total += data.states[block.id].maximum
    data.score_percent = round(100 * earned / total) if total else None
    data.finished = bool(counted) and enough_lessons(course, data.complete, counted) and \
        (data.score_percent is None or data.score_percent >= course.pass_percent)
    # Availability: the date opens a lesson, and in a sequential course the earlier required lessons come first.
    now = timezone.now()
    blocked = False
    for lesson in lessons:
        data.available[lesson.id] = lesson_is_open(lesson, now) and not (course.sequential and blocked)
        if lesson.is_required and not data.complete[lesson.id]:
            blocked = True
    return data


def latest_works():
    """The newest version of every handed-in work."""
    newer = CourseWork.objects.filter(enrollment=OuterRef('enrollment'), block=OuterRef('block'), id__gt=OuterRef('id'))
    return CourseWork.objects.filter(~Exists(newer))


def pending_works():
    """The works that wait for a check: an older version replaced by a new one no longer waits."""
    return latest_works().filter(status=CourseWork.PENDING)


def autograde(work, block=None, cfg=None):
    """Automatic mode: an assignment counts as soon as it is handed in (no teacher in the loop): full points, unless
    judge/utils/work_checks.py finds it copied."""
    from judge.utils import course_grader, work_checks
    block = block or work.block
    work.block = block
    maximum = block_max(block)
    grade, original, level, signals = work_checks.judge(work, None, course_grader.answer_text(work), maximum,
                                                        maximum, cfg)
    old_status = work.status
    work.status, work.grade, work.graded_at = work.GRADED, grade, timezone.now()
    work.ai_original_grade, work.ai_level, work.signals = original, level, signals
    work.save(update_fields=['status', 'grade', 'graded_at', 'ai_original_grade', 'ai_level', 'signals'])
    from judge.utils import grade_history
    grade_history.work_changed(work, old_status, None, CourseGradeChange.AUTO)


def autograde_pending(course):
    """Counts the works that were waiting for a teacher when a course went automatic; returns how many."""
    from judge.utils import work_checks
    works = [work for work in pending_works().filter(block__lesson__course=course).select_related('block', 'enrollment')
             if (work.block.data or {}).get('mode') not in ('code', 'project', 'hosting')]   # not counted blindly
    cfg = work_checks.config()
    for work in works:
        autograde(work, cfg=cfg)
    for enrollment in {w.enrollment_id: w.enrollment for w in works}.values():
        refresh(enrollment)
    return len(works)


def full_name(user):
    """The name printed on certificates: surname, name, patronymic ('' when not filled in)."""
    return ' '.join(part for part in (user.last_name.strip(), user.first_name.strip()) if part)


def student_name(user):
    """How a learner is shown to the teacher: surname and name, else the login."""
    surname, name, _patronymic = split_name(user)
    return ' '.join(part for part in (surname, name) if part) or user.username


def split_name(user):
    """(surname, name, patronymic) for the form; the patronymic is kept after the name in first_name."""
    name, _sep, patronymic = user.first_name.strip().partition(' ')
    return user.last_name.strip(), name, patronymic.strip()


def save_name(user, surname, name, patronymic):
    user.last_name = surname
    user.first_name = ' '.join(part for part in (name, patronymic) if part)
    user.save(update_fields=['first_name', 'last_name'])


CERT_RE = re.compile(r'^OL(\d{2})-(\d{6})-([A-Z0-9]{2})$')


def cert_check(year, number):
    """Two check characters (no look-alike symbols) from the year and the number, keyed with SECRET_KEY."""
    digest = hmac.new(settings.SECRET_KEY.encode(), ('%02d%06d' % (year, number)).encode(), 'sha256').digest()
    return CERT_ALPHABET[digest[0] % len(CERT_ALPHABET)] + CERT_ALPHABET[digest[1] % len(CERT_ALPHABET)]


def certificate_code(year, number):
    """OL26-000123-K7: OL, the year of issue, a running six-digit number, two check characters."""
    return 'OL%02d-%06d-%s' % (year % 100, number, cert_check(year % 100, number))


def is_valid_certificate_code(code):
    """True for a well-formed code in the new format with a correct check part (old random codes are not checked)."""
    match = CERT_RE.match(code.upper())
    return bool(match) and cert_check(int(match.group(1)), int(match.group(2))) == match.group(3)


def last_certificate_number():
    # Numbers of certificates taken back (judge.utils.attempt_reset) are not given out again.
    from judge.models import MiscConfig
    stored = MiscConfig.objects.filter(key='course_certificate_top').values_list('value', flat=True).first()
    top = int(stored) if stored and stored.isdigit() else 0
    codes = CourseEnrollment.objects.filter(certificate_code__startswith='OL')
    for code in codes.values_list('certificate_code', flat=True):
        match = CERT_RE.match(code)
        if match:
            top = max(top, int(match.group(2)))
    return top


def new_certificate_code(date=None, skip=0):
    """The next number in the running sequence; `skip` moves past numbers taken by a concurrent issue."""
    date = date or timezone.localdate()
    return certificate_code(date.year, last_certificate_number() + 1 + skip)


def short_name(name):
    """'Карабаев Самат Эшполотович' -> 'Карабаев С. Э.' (a name that is already short stays as it is)."""
    parts = name.split()
    if len(parts) < 2:
        return name.strip()
    return ' '.join([parts[0]] + ['%s.' % part[0].upper() for part in parts[1:]])


def instructor_name(course):
    """Who is named as the teacher on the certificate: the course field, else the author's name, else the login."""
    return course.instructor_name.strip() or full_name(course.author.user) or course.author.user.username


def has_full_name(user):
    """Surname and name both filled in the profile: only then they go on a certificate."""
    surname, name, _patronymic = split_name(user)
    return bool(surname and name)


def holder_name(enrollment):
    """The name on the certificate: the fixed one, or the profile's until it is fixed ('' while the profile has
    no surname and name: the owner fills them in before the certificate is shown)."""
    if enrollment.certificate_name:
        return enrollment.certificate_name
    user = enrollment.profile.user
    return full_name(user) if has_full_name(user) else ''


def certificate_date(enrollment):
    """The day the certificate was issued, or last gained a quarter."""
    if enrollment.completed_at is not None:
        return timezone.localtime(enrollment.completed_at).date()
    stored = (enrollment.certificate_result or {}).get('date')
    return datetime.date.fromisoformat(stored) if stored else timezone.localdate()


def issue_certificate(enrollment, date=None):
    """Stores the number; the unique column makes a clash with a parallel issue retry with a later number."""
    enrollment.certificate_name = holder_name(enrollment)[:200]
    from judge.utils import gradebook
    enrollment.certificate_result = gradebook.result_snapshot(enrollment)
    for attempt in range(20):
        enrollment.certificate_code = new_certificate_code(date, attempt)
        try:
            with transaction.atomic():
                enrollment.save(update_fields=['completed_at', 'certificate_code', 'certificate_name',
                                               'certificate_result'])
            return
        except IntegrityError:
            continue
    raise IntegrityError('no free certificate number')


def refresh(enrollment, progress=None):
    """Stores finished lessons and the course result (and the certificate number) after any change."""
    progress = progress or build_progress(enrollment)
    now = timezone.now()
    # Points given back for old work (judge/utils/give_back.py) count in the score, not toward finishing the course
    # and its certificate: those are judged by the points earned.
    judged = progress
    if progress.restored and enrollment.completed_at is None:
        judged = build_progress(enrollment, progress.lessons, progress.blocks, restored=False)
        progress.finished = progress.finished and judged.finished
    if enrollment.certificate_withheld and enrollment.completed_at is None:
        progress.finished = False
    if progress.finished and enrollment.completed_at is None and enrollment.course.kind:
        # A subject with marks is not finished while the final mark is below the one the teacher set.
        from judge.utils import gradebook
        year = gradebook.for_enrollment(enrollment, judged).year
        progress.finished = year is None or year.mark >= gradebook.config(enrollment.course)['min_mark']
        # Nor while a work still waits for its mark: the certificate would be printed without it.
        progress.finished = progress.finished and not pending_works().filter(enrollment=enrollment).exists()
    for lesson in progress.lessons:
        mark = progress.progress.get(lesson.id)
        if mark is None:
            continue
        done_now = progress.complete[lesson.id]
        if done_now and mark.completed_at is None:
            CourseProgress.objects.filter(id=mark.id).update(completed_at=now)
        elif not done_now and mark.completed_at is not None:
            CourseProgress.objects.filter(id=mark.id).update(completed_at=None)
    done = []
    if enrollment.completed_at is None and enrollment.course.kind and not enrollment.certificate_withheld:
        from judge.utils import gradebook
        cfg = gradebook.config(enrollment.course)
        if cfg['by_period']:
            done = gradebook.passed_periods(enrollment, judged)
            # Every quarter passed (some perhaps by the teacher's mark) finishes the course as well.
            if done and done == gradebook.taught_periods(progress.lessons, cfg):
                year = gradebook.for_enrollment(enrollment, judged).year
                progress.finished = year is None or year.mark >= cfg['min_mark']
    if progress.finished and enrollment.completed_at is None:
        enrollment.completed_at = now
        achievements.forget(enrollment.profile_id)
        if enrollment.course.certificate and not enrollment.certificate_code:
            issue_certificate(enrollment, timezone.localtime(now).date())
        else:
            enrollment.save(update_fields=['completed_at', 'certificate_code'])
            if enrollment.certificate_code and enrollment.certificate_result is not None:
                update_quarters(enrollment, progress, now, full=True)
    elif done and enrollment.completed_at is None and enrollment.course.certificate:
        if not enrollment.certificate_code:
            issue_certificate(enrollment, timezone.localtime(now).date())
        update_quarters(enrollment, progress, now, done=done)
    return progress


def update_quarters(enrollment, progress, now, done=(), full=False):
    """Adds newly passed quarters to an issued certificate. Marks already printed stay as they were."""
    from judge.utils import gradebook
    stored = dict(enrollment.certificate_result or {})
    had = set(stored.get('done', []))
    if not full and had >= set(done):
        return
    fresh = gradebook.result_snapshot(enrollment, progress)
    periods = dict(fresh['periods'])
    periods.update({k: v for k, v in stored.get('periods', {}).items() if int(k) in had})
    stored.update(periods=periods, year=fresh['year'] if full else None, done=sorted(had | set(done)),
                  date=timezone.localtime(now).date().isoformat())
    enrollment.certificate_result = stored
    CourseEnrollment.objects.filter(id=enrollment.id).update(certificate_result=stored)


def touch_lesson(enrollment, lesson, mark=False):
    obj, _created = CourseProgress.objects.get_or_create(enrollment=enrollment, lesson=lesson)
    if mark and obj.marked_at is None:
        obj.marked_at = timezone.now()
        obj.save(update_fields=['marked_at'])
    return obj


# ---------------------------------------------------------------- tests

def normalize(text):
    return re.sub(r'\s+', ' ', (text or '').strip().lower())


def to_number(text):
    try:
        return float(str(text).strip().replace(',', '.').replace(' ', ''))
    except ValueError:
        return None


def check_answer(question, answer, options):
    """True when the answer is right. `options` are the question's options (already loaded)."""
    if question.type == CourseQuestion.SINGLE:
        right = [o.id for o in options if o.is_correct]
        return answer in right[:1] if not isinstance(answer, list) else answer == right[:1]
    if question.type == CourseQuestion.MULTI:
        right = sorted(o.id for o in options if o.is_correct)
        return isinstance(answer, list) and sorted(answer) == right
    if question.type == CourseQuestion.NUMBER:
        given = to_number(answer)
        if given is None:
            return False
        for option in options:
            wanted = to_number(option.text)
            if wanted is not None and abs(wanted - given) <= 1e-9 * max(1.0, abs(wanted)):
                return True
        return False
    given = normalize(answer)
    return bool(given) and any(normalize(o.text) == given for o in options)


def read_answers(questions, post):
    """The learner's answers from a form post: {question id: option id | [option ids] | text}."""
    answers = {}
    for question in questions:
        key = 'q%d' % question.id
        if question.type == CourseQuestion.MULTI:
            answers[str(question.id)] = [int(x) for x in post.getlist(key) if x.isdigit()]
        elif question.type == CourseQuestion.SINGLE:
            value = post.get(key, '')
            answers[str(question.id)] = int(value) if value.isdigit() else None
        else:
            answers[str(question.id)] = post.get(key, '').strip()[:300]
    return answers


def grade_test(block, answers):
    """(score, total, per-question results) for a test block."""
    score = total = 0.0
    results = {}
    for question in block.questions.all().prefetch_related('options'):
        total += question.points
        ok = check_answer(question, answers.get(str(question.id)), list(question.options.all()))
        if ok:
            score += question.points
        results[question.id] = ok
    return score, total, results


def test_questions(block, shuffle=False, seed=0):
    """The questions of a test; `shown_options` is the order of a question's options on the page. With the
    shuffle rule the questions and the options go in an order of their own for every learner (`seed`), the same on
    every visit; the answers keep pointing at option ids."""
    from judge.utils.option_order import shuffled
    questions = list(block.questions.all().prefetch_related('options'))
    for question in questions:
        question.shown_options = list(question.options.all())
        if shuffle:
            question.shown_options = shuffled(question.shown_options, '%s:%d' % (seed, question.id))
    if shuffle:
        questions = shuffled(questions, '%s:%d' % (seed, block.id))
    return questions
