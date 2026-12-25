"""A course step that is a test from the section «Тесты» (judge/models/exam.py).

The test lives there with its own settings, variants and protection; the course only links to it and takes
the counted attempt (by the test's policy: best, last or first) into its points. A result the student may not
see yet (shown after checking, or after the test closes) waits and counts once it is shown.
"""
import logging
from dataclasses import dataclass

from django.db import transaction
from django.utils.translation import gettext as _

from judge.models import CourseBlock, CourseEnrollment, Exam, ExamAttempt, Quiz
from judge.utils import exams

logger = logging.getLogger('judge.courses')

LEAVE_LIMIT = 3   # the third time the student leaves the page of a module test, the attempt ends
COURSE_KINDS = {'exam': 'final', 'check': 'control', 'test': 'control', 'home': 'homework'}


@dataclass
class ExamResult:
    attempts: int = 0          # handed in or annulled
    attempt: ExamAttempt = None  # the one that counts; None when nothing is handed in
    graded: bool = True        # False for a survey: handing in is enough
    visible: bool = True       # the student may see the result now


def owner_attempts(attempts, policy):
    """The attempt that counts among one student's attempts of one test, as exams.counted_attempts does."""
    current = None
    for attempt in attempts:
        if attempt.status not in ExamAttempt.DONE:
            continue
        if current is None or policy == 'last' or policy == 'best' and attempt.percent > current.percent:
            current = attempt
    return current


def results(profile_ids, exam_ids):
    """{(profile id, exam id): ExamResult} in two queries for any number of students and tests."""
    profile_ids, exam_ids = list(set(profile_ids)), list(set(exam_ids))
    if not profile_ids or not exam_ids:
        return {}
    configs = {exam.id: (exam, exams.settings_of(exam)) for exam in Exam.objects.filter(id__in=exam_ids)}
    grouped = {}
    for attempt in ExamAttempt.objects.filter(exam_id__in=list(configs), profile_id__in=profile_ids,
                                              status__in=ExamAttempt.DONE + (ExamAttempt.ANNULLED,)) \
            .order_by('started', 'id'):
        grouped.setdefault((attempt.profile_id, attempt.exam_id), []).append(attempt)
    found = {}
    for key, attempts in grouped.items():
        exam, cfg = configs[key[1]]
        counted = owner_attempts(attempts, cfg['policy'])
        result = ExamResult(attempts=len(attempts), attempt=counted, graded=cfg['graded'])
        if counted is not None:
            counted.exam = exam
            result.visible = not cfg['graded'] or exams.result_visible(counted, cfg) != 'none'
        found[key] = result
    return found


def score_of(result, maximum):
    """The points of the step and whether the result waits to be shown."""
    if result is None or result.attempt is None:
        return 0.0, False
    if not result.graded:
        return maximum, False
    if not result.visible:
        return 0.0, True
    return round(result.attempt.percent * maximum / 100, 2), False


def available_exams(profile):
    """The teacher's own tests to link to a step, newest first."""
    return Exam.objects.filter(author=profile, is_deleted=False).order_by('-created')


def create_for(block, profile):
    """A new test in «Тесты» for this step, owned by the teacher; questions are added there."""
    kind = COURSE_KINDS.get(block.kind_in(block.lesson), 'control')
    title = (block.title or block.lesson.title)[:160] or str(exams.KIND_NAMES[kind])
    from judge.models.exam import new_exam_code, new_exam_key
    from judge.views.quiz_editor import new_key
    with transaction.atomic():
        pool = Quiz.objects.create(author=profile, title=title[:120], key=new_key(), purpose=Quiz.EXAM,
                                   access=Quiz.LINK)
        cfg = exams.preset(kind)
        cfg.update(guests=False, require_name=True, leave_limit=LEAVE_LIMIT if cfg['track_leave'] else 0)
        exam = Exam.objects.create(author=profile, title=title, key=new_exam_key(), code=new_exam_code(),
                                   pool=pool, kind=kind, settings=exams.clean_settings(cfg, kind, base=cfg))
        block.exam = exam
        block.save(update_fields=['exam'])
    return exam


def attempt_changed(attempt):
    """A student's test result changed: their courses with this test recount lessons and certificates."""
    if not attempt.profile_id:
        return
    try:
        from judge.utils import course_logic
        course_ids = CourseBlock.objects.filter(exam_id=attempt.exam_id, type=CourseBlock.EXAM) \
            .values_list('lesson__course_id', flat=True).distinct()
        for enrollment in CourseEnrollment.objects.filter(course_id__in=list(course_ids),
                                                          profile_id=attempt.profile_id).select_related('course'):
            course_logic.refresh(enrollment)
    except Exception:
        logger.exception('courses of test attempt %s were not refreshed', attempt.id)


def missing_text(block):
    return _('Тест не выбран.') if block.exam_id is None or block.exam.is_deleted else ''


# ---------------------------------------------------------------- ready-made courses (load_courses)

LOADER_TYPES = {'single': 'single', 'multi': 'multi', 'number': 'number', 'text': 'text'}
LEVELS = {'easy', 'medium', 'hard'}


def loader_settings(spec):
    """The test's settings from a course file: kind, minutes, attempts; the rest is the kind's preset."""
    kind = spec.get('kind') or ('final' if spec.get('work') == 'exam' else 'control')
    kind = kind if kind in exams.KIND_NAMES else 'control'
    cfg = exams.preset(kind)
    cfg.update(guests=False, access='link', require_name=True, leave_limit=spec.get('leave_limit', LEAVE_LIMIT))
    if spec.get('minutes') is not None:
        cfg['duration'] = int(spec['minutes'])
    if spec.get('attempts') is not None:
        cfg['attempts'] = int(spec['attempts'])
    return kind, exams.clean_settings(cfg, kind, base=exams.preset(kind))


def loader_rules(spec):
    """[(topic, level, count)] picking the questions of a variant; [] puts every question in every variant."""
    rules = [(r.get('topic', ''), r.get('level', ''), int(r['count'])) for r in spec.get('rules', ())]
    if not rules and spec.get('count') and spec['count'] < len(spec['questions']):
        rules = [('', '', int(spec['count']))]
    return rules


def fill_pool(exam, questions, lang):
    """Questions of a course file go into the test's own question list (replacing what was there)."""
    from judge.models import QuizOption as Option, QuizQuestion as Question
    exam.pool.questions.all().delete()
    for order, q in enumerate(questions):
        kind = LOADER_TYPES[q.get('type', 'single')]
        data = {}
        if kind == 'number':
            data = {'answer': q['options'][0]}
        elif kind == 'text':
            data = {'answers': [str(a) for a in q['options']]}
        question = Question.objects.create(
            quiz=exam.pool, order=order, type=kind, text=q['text'][:2000], code=(q.get('code') or '')[:4000],
            code_language=lang if q.get('code') else '', explanation=q.get('expl', '')[:2000],
            topic=(q.get('topic') or '')[:60], difficulty=q.get('level') if q.get('level') in LEVELS else '',
            points=q.get('points', 1), data=data)
        if kind in ('single', 'multi'):
            answers = q['answer'] if isinstance(q['answer'], list) else [q['answer']]
            Option.objects.bulk_create([Option(question=question, order=i, text=str(text)[:300],
                                               is_correct=i in answers) for i, text in enumerate(q['options'])])


def set_rules(exam, rules):
    from judge.models import ExamBlock
    exam.blocks.all().delete()
    ExamBlock.objects.bulk_create([ExamBlock(exam=exam, order=i, source=ExamBlock.POOL, topic=topic[:60],
                                             difficulty=level, count=count)
                                   for i, (topic, level, count) in enumerate(rules)])


def load_exam(block, spec, author, lang):
    """A test of a ready-made course: made once for the step, refreshed later only while nobody has taken it."""
    from judge.models.exam import new_exam_code, new_exam_key
    from judge.views.quiz_editor import new_key
    kind, cfg = loader_settings(spec)
    title = (spec.get('title') or block.lesson.title)[:160]
    exam = block.exam if block.exam_id and not block.exam.is_deleted else None
    if exam is None:
        pool = Quiz.objects.create(author=author, title=title[:120], key=new_key(), purpose=Quiz.EXAM,
                                   access=Quiz.LINK)
        exam = Exam.objects.create(author=author, title=title, key=new_exam_key(), code=new_exam_code(),
                                   pool=pool, kind=kind, settings=cfg)
        block.exam = exam
        block.save(update_fields=['exam'])
    elif exam.attempts.exists():
        return 0   # people have taken it: their variants point at these questions
    else:
        exam.title, exam.kind, exam.settings = title, kind, cfg
        exam.save(update_fields=['title', 'kind', 'settings'])
    fill_pool(exam, spec['questions'], lang)
    set_rules(exam, loader_rules(spec))
    return 1
