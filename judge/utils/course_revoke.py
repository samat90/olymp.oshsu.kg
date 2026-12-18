"""Taking back a course result when the grades of written work were lowered after the course was finished, or
solutions of its problems stopped counting (judge/utils/solution_checks.py).

A regular course needs its pass mark (60% unless the author set another): a learner below it loses the certificate
once the required lessons are done. Otherwise only these checks decide here: a learner keeps the certificate when
the course would not be finished even with full points for every assignment and every held-back solution counted
(lessons added later, a mark of the teacher and so on are not this module's business). A taken certificate is kept in
`revoked_certificates`, and its number shows as revoked.
"""
from django.db import transaction
from django.utils import timezone

from judge.models import CourseEnrollment, CourseWork
from judge.utils import achievements, attempt_reset, course_logic as logic, gradebook

KEPT, PARTIAL, REVOKED, UNFINISHED = 'kept', 'partial', 'revoked', 'unfinished'


def qualifies(enrollment, progress):
    """(finished, quarters passed) by the rules that finished the course in course_logic.refresh."""
    course = enrollment.course
    finished = progress.finished
    done = []
    if course.kind:
        cfg = gradebook.config(course)
        year = gradebook.for_enrollment(enrollment, progress).year
        year_ok = year is None or year.mark >= cfg['min_mark']
        finished = finished and year_ok
        if cfg['by_period']:
            done = gradebook.passed_periods(enrollment, progress)
            if not finished and done and done == gradebook.taught_periods(progress.lessons, cfg):
                finished = year_ok
    return finished, done


def below_pass(course, progress):
    """A regular course with all the lessons it asks for done, and a score below its pass mark."""
    return not course.kind and progress.score_percent is not None and \
        progress.score_percent < course.pass_percent and bool(progress.counted) and \
        logic.enough_lessons(course, progress.complete, progress.counted)


def progress_with_full_works(enrollment, lessons, blocks):
    activity = logic.load_activity([enrollment], blocks, honest=False)
    by_block = {b.id: b for items in blocks.values() for b in items}
    for work in activity.works.get(enrollment.id, ()):
        block = by_block.get(work.block_id)
        if block is not None:
            work.status, work.grade = CourseWork.GRADED, logic.block_max(block)
    return logic.build_progress(enrollment, lessons, blocks, activity)


@transaction.atomic
def recheck(enrollment):
    """Takes back what the learner no longer earns; returns what happened, or None when there was nothing to check."""
    enrollment = CourseEnrollment.objects.select_for_update().select_related('course', 'profile').filter(
        id=enrollment.id).first()
    if enrollment is None or (enrollment.completed_at is None and not enrollment.certificate_code):
        return None
    course = enrollment.course
    lessons, blocks = logic.ordered_lessons(course), logic.blocks_by_lesson(course)
    progress = logic.build_progress(enrollment, lessons, blocks)
    finished, done = qualifies(enrollment, progress)
    if finished:
        if enrollment.certificate_code:
            gradebook.keep_certificate_marks(enrollment)
        return KEPT
    full_finished, full_done = qualifies(enrollment, progress_with_full_works(enrollment, lessons, blocks))
    if not full_finished and set(full_done) <= set(done) and not below_pass(course, progress):
        return KEPT   # not the grades of the assignments: leave it to the teacher
    now = timezone.now()
    stored = dict(enrollment.certificate_result or {})
    action = UNFINISHED
    if enrollment.certificate_code and done and course.certificate:
        action = PARTIAL
        if set(stored.get('done', [])) - set(done) or enrollment.completed_at is not None:
            fresh = gradebook.result_snapshot(enrollment, progress)
            fresh.update(done=sorted(done), date=stored.get('date') or timezone.localtime(now).date().isoformat(),
                         year=None)
            enrollment.certificate_result = fresh
    elif enrollment.certificate_code:
        action = REVOKED
        attempt_reset.remember_certificate_top()   # the number is never given out again
        history = list(enrollment.revoked_certificates or [])
        history.append({
            'code': enrollment.certificate_code, 'name': enrollment.certificate_name, 'result': stored or None,
            'completed': enrollment.completed_at.isoformat() if enrollment.completed_at else None,
            'revoked': now.isoformat(),
        })
        enrollment.revoked_certificates = history
        enrollment.certificate_code, enrollment.certificate_result, enrollment.certificate_name = None, None, ''
    enrollment.completed_at = None
    enrollment.save(update_fields=['completed_at', 'certificate_code', 'certificate_result', 'certificate_name',
                                   'revoked_certificates'])
    logic.refresh(enrollment, progress)
    transaction.on_commit(lambda: achievements.recount(enrollment.profile))
    return action


def revoked_holder(code):
    """The enrollment whose certificate with this number was taken back; None if there is none."""
    code = (code or '').upper()
    for enrollment in CourseEnrollment.objects.filter(revoked_certificates__icontains=code).select_related('course'):
        if any(item.get('code') == code for item in enrollment.revoked_certificates or ()):
            return enrollment
    return None
