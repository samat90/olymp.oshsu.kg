"""Who changed a learner's result in a course, when, and from which value to which (CourseGradeChange)."""
import logging

from django.utils.translation import gettext as _

from judge.models import CourseGradeChange, CourseWork

logger = logging.getLogger('judge.courses')

LIMIT = 500


def number(value):
    if value is None:
        return ''
    text = ('%.1f' % float(value)).rstrip('0').rstrip('.')
    return text if text != '-0' else '0'


def work_value(status, grade):
    """How a work's result reads in the history."""
    if status == CourseWork.RETURNED:
        return str(_('на доработку'))
    if status != CourseWork.GRADED:
        return ''
    return number(grade)


def work_title(work):
    block = work.block
    return (block.title or block.lesson.title)[:200]


def record(enrollment, what, old, new, source, by=None, work=None):
    """Stores one change; nothing when the value stays the same. Never breaks the grading that calls it."""
    old, new = str(old or '')[:24], str(new or '')[:24]
    if old == new:
        return None
    try:
        return CourseGradeChange.objects.create(course_id=enrollment.course_id, enrollment=enrollment, work=work,
                                                what=str(what)[:200], old=old, new=new, source=source, by=by)
    except Exception:
        logger.exception('grade change of enrollment %s was not stored', enrollment.id)
        return None


def work_changed(work, old_status, old_grade, source, by=None):
    """A work got a new result: from the last value of this step (the earlier try counts as the old value)."""
    if old_status not in (CourseWork.GRADED, CourseWork.RETURNED):
        earlier = CourseWork.objects.filter(enrollment_id=work.enrollment_id, block_id=work.block_id,
                                            id__lt=work.id).exclude(status=CourseWork.PENDING).order_by('-id').first()
        if earlier is not None:
            old_status, old_grade = earlier.status, earlier.grade
    return record(work.enrollment, work_title(work), work_value(old_status, old_grade),
                  work_value(work.status, work.grade), source, by, work)


def changes(course, enrollment_ids=None):
    rows = CourseGradeChange.objects.filter(course=course).select_related('enrollment__profile__user', 'by__user')
    if enrollment_ids is not None:
        rows = rows.filter(enrollment_id__in=enrollment_ids)
    return rows[:LIMIT]
