"""Tests whose right answers all stood first (see judge.utils.option_order): their old attempts do not count.

A learner could pass such a test by always picking the first option, so the attempts are deleted and what was
built on them is counted again: finished lessons, the finished course and its certificate, the achievements and
the experience they gave. The learners take the tests again.

The options of a question were created in the order of its source and only their `order` changed later, so the
first option by id is the one that used to stand first.
"""
from collections import defaultdict

# A test counts as one with the right answers first when most of its choice questions had it so. Three
# questions at least, so that chance does not decide; the ready-made courses (all of them were made so)
# count with fewer.
SHARE = 0.8
MIN_QUESTIONS = 3
READY_MADE = ('cpp', 'csharp', 'go', 'java', 'javascript', 'olymp', 'olymp-cpp', 'python')

CERTIFICATE_TOP = 'course_certificate_top'   # MiscConfig: the highest certificate number ever issued


def first_right_blocks(block_model, option_model):
    """Ids of the test blocks whose right answers stood first. Works with the models of a migration too."""
    firsts = {}
    rights = defaultdict(list)
    options = option_model.objects.filter(question__block__type='test', question__type='single') \
        .values_list('question_id', 'id', 'is_correct').order_by('question_id', 'id')
    for question_id, option_id, correct in options:
        firsts.setdefault(question_id, option_id)
        if correct:
            rights[question_id].append(option_id)
    counts = defaultdict(lambda: [0, 0])   # block -> [questions, right first]
    questions = option_model._meta.get_field('question').related_model.objects \
        .filter(id__in=list(rights)).values_list('id', 'block_id')
    for question_id, block_id in questions:
        right = rights[question_id]
        if len(right) != 1:
            continue
        counts[block_id][0] += 1
        counts[block_id][1] += right[0] == firsts[question_id]
    ready = set(block_model.objects.filter(id__in=list(counts), lesson__course__key__in=READY_MADE)
                .values_list('id', flat=True))
    return sorted(block for block, (total, first) in counts.items()
                  if total and first >= SHARE * total and (total >= MIN_QUESTIONS or block in ready))


def remember_certificate_top():
    """Stores the highest certificate number before certificates are taken back: a new one never repeats it."""
    from judge.models import MiscConfig
    from judge.utils import course_logic
    top = course_logic.last_certificate_number()
    row = MiscConfig.objects.filter(key=CERTIFICATE_TOP).first()
    if row is None:
        MiscConfig.objects.create(key=CERTIFICATE_TOP, value=str(top))
    elif int(row.value or 0) < top:
        MiscConfig.objects.filter(id=row.id).update(value=str(top))


def take_back(enrollment):
    from judge.models import CourseEnrollment
    CourseEnrollment.objects.filter(id=enrollment.id).update(
        completed_at=None, certificate_code=None, certificate_result=None, certificate_name='')
    enrollment.completed_at = enrollment.certificate_code = enrollment.certificate_result = None
    enrollment.certificate_name = ''


def recount(enrollment_ids):
    """Counts the progress of these enrollments again after their attempts went. Returns what changed."""
    from judge.models import CourseEnrollment, UserAchievement
    from judge.utils import achievements, course_logic, gradebook
    remember_certificate_top()
    result = {'courses_unfinished': 0, 'certificates': 0, 'achievements': 0}
    profiles = set()
    for enrollment in CourseEnrollment.objects.filter(id__in=enrollment_ids).select_related('course', 'profile'):
        profiles.add(enrollment.profile_id)
        progress = course_logic.build_progress(enrollment)
        still = progress.finished
        if enrollment.course.kind:
            cfg = gradebook.config(enrollment.course)
            year = gradebook.for_enrollment(enrollment, progress).year
            still = still and (year is None or year.mark >= cfg['min_mark'])
        had_code = bool(enrollment.certificate_code)
        if enrollment.completed_at is not None and not still:
            result['courses_unfinished'] += 1
            result['certificates'] += had_code
            take_back(enrollment)
        elif enrollment.completed_at is None and had_code:
            # A certificate for some quarters only: it stays for the quarters that are still passed.
            stored = set((enrollment.certificate_result or {}).get('done', []))
            if stored - set(gradebook.passed_periods(enrollment, progress)):
                result['certificates'] += 1
                take_back(enrollment)
        course_logic.refresh(enrollment, progress)
        if enrollment.course.kind and enrollment.certificate_code:
            gradebook.keep_certificate_marks(enrollment)   # the marks printed on it follow the new results
    for profile_id in profiles:
        profile = CourseEnrollment.objects.filter(profile_id=profile_id).first().profile
        values = achievements.metrics(profile)
        lost = [item.key for item in achievements.ACHIEVEMENTS
                if item.metric == 'courses' and values.get('courses', 0) < item.threshold]
        result['achievements'] += UserAchievement.objects.filter(profile=profile, key__in=lost).delete()[0]
        achievements.evaluate(profile, notify=False)
        achievements.forget(profile_id)
    result['learners'] = len(profiles)
    return result
