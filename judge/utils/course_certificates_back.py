"""Certificates taken back in the recount of 18.12.2026 given back.

After the old results came back (judge/utils/course_restore.py) the enrollments whose certificate was taken that
day stayed `certificate_withheld`. Here the mark is lifted and the old certificate comes back with its own number,
name, marks and date, so a printed copy is valid again. An enrollment that has a certificate again, or whose old
number is held by someone else, only loses the mark; the usual rules decide the rest.
"""
import datetime

from django.db import transaction
from django.utils import timezone

from judge.utils import course_restore

# Certificates taken back from this moment were taken in the recount.
TAKEN_FROM = course_restore.CHANGED_FROM.replace(hour=0, minute=0)


def _when(value):
    if not value:
        return None
    try:
        moment = datetime.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return moment if timezone.is_aware(moment) else timezone.make_aware(moment, datetime.timezone.utc)


def taken_in_recount(enrollment):
    """The newest certificate of the enrollment taken back in the recount, or None."""
    for item in reversed(enrollment.revoked_certificates or []):
        taken = _when(item.get('revoked'))
        if item.get('code') and taken is not None and taken >= TAKEN_FROM:
            return item
    return None


def give_back_one(enrollment):
    """True when the old certificate came back."""
    from judge.models import CourseEnrollment
    from judge.utils import course_logic, gradebook

    with transaction.atomic():
        enrollment = CourseEnrollment.objects.select_for_update().select_related('course', 'profile').get(
            id=enrollment.id)
        item = None if enrollment.certificate_code else taken_in_recount(enrollment)
        if item is not None and CourseEnrollment.objects.filter(certificate_code=item['code']).exists():
            item = None
        enrollment.certificate_withheld = False
        fields = ['certificate_withheld']
        if item is not None:
            enrollment.revoked_certificates = [x for x in enrollment.revoked_certificates if x is not item]
            enrollment.certificate_code = item['code']
            enrollment.certificate_name = item.get('name') or course_logic.holder_name(enrollment)[:200]
            enrollment.completed_at = enrollment.completed_at or _when(item.get('completed')) or timezone.now()
            enrollment.certificate_result = item.get('result') or gradebook.result_snapshot(enrollment)
            fields += ['revoked_certificates', 'certificate_code', 'certificate_name', 'completed_at',
                       'certificate_result']
        enrollment.save(update_fields=fields)
        course_logic.refresh(enrollment)
    return item is not None


def give_back():
    from judge.models import CourseEnrollment
    from judge.utils import achievements

    returned, unmarked, courses, profiles = 0, 0, {}, set()
    for enrollment in CourseEnrollment.objects.filter(certificate_withheld=True).select_related('course'):
        profiles.add(enrollment.profile_id)
        if give_back_one(enrollment):
            returned += 1
            title = enrollment.course.title[:60]
            courses[title] = courses.get(title, 0) + 1
        else:
            unmarked += 1
    for profile_id in profiles:
        achievements.forget(profile_id)
    return {'returned': returned, 'unmarked': unmarked, 'courses': dict(sorted(courses.items()))}
