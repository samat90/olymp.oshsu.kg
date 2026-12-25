"""Requests to join a course that enrols by request, and learners taken off a course.

A learner of a course that enrols by request (a paid one too) sends a request; the course team hears of it and
approves or rejects it, the learner hears of the decision. A rejected learner may send the request again. A learner
the team expelled comes back only by an approved request, whatever the enrolment of the course.
"""
from django.db import transaction
from django.db.models import F
from django.urls import reverse

from judge.models import Course, CourseEnrollment, CourseJoinRequest, GroupMember, Notification
from judge.utils.notifications import notify

TEXT_MAX = 500
REPLY_MAX = 300


def team(course):
    return [course.author_id] + list(course.coauthors.values_list('id', flat=True))


def of(course, profile):
    return CourseJoinRequest.objects.filter(course=course, profile=profile).first()


def is_expelled(course, profile):
    return CourseJoinRequest.objects.filter(course=course, profile=profile, status=CourseJoinRequest.EXPELLED).exists()


def send(course, profile, text=''):
    """The learner's request, new or sent again after a rejection; the team hears of it."""
    row = of(course, profile)
    expelled = row is not None and (row.was_expelled or row.status == CourseJoinRequest.EXPELLED)
    CourseJoinRequest.objects.update_or_create(
        course=course, profile=profile,
        defaults={'text': ' '.join(str(text or '').split())[:TEXT_MAX], 'status': CourseJoinRequest.PENDING,
                  'reply': '', 'was_expelled': expelled})
    notify(team(course), Notification.COURSE,
           {'what': 'request', 'course': course.title, 'user': profile.user.username},
           url=reverse('course_students', args=[course.key]) + '#requests', group='course-request:%d' % course.id)


def withdraw(course, profile):
    """A pending request taken back; an expelled learner stays expelled."""
    row = CourseJoinRequest.objects.filter(course=course, profile=profile, status=CourseJoinRequest.PENDING).first()
    if row is None:
        return
    if row.was_expelled:
        CourseJoinRequest.objects.filter(id=row.id).update(status=CourseJoinRequest.EXPELLED, text='')
    else:
        row.delete()


def pending(course):
    return CourseJoinRequest.objects.filter(course=course, status=CourseJoinRequest.PENDING)


def joined(course, profile):
    """The learner is on the course now: a request of theirs has nothing left to decide."""
    CourseJoinRequest.objects.filter(course=course, profile=profile).delete()


def enrol(course, profile):
    with transaction.atomic():
        enrollment, created = CourseEnrollment.objects.get_or_create(course=course, profile=profile)
        if created:
            Course.objects.filter(id=course.id).update(enrollments_count=F('enrollments_count') + 1)
        joined(course, profile)
    return enrollment


def approve(row):
    enrol(row.course, row.profile)
    notify([row.profile_id], Notification.COURSE, {'what': 'approved', 'course': row.course.title},
           url=reverse('course_detail', args=[row.course.key]))


def reject(row, reply=''):
    row.reply = ' '.join(str(reply or '').split())[:REPLY_MAX]
    row.status = CourseJoinRequest.EXPELLED if row.was_expelled else CourseJoinRequest.REJECTED
    row.save(update_fields=['status', 'reply'])
    notify([row.profile_id], Notification.COURSE,
           {'what': 'rejected', 'course': row.course.title, 'reason': row.reply},
           url=reverse('course_detail', args=[row.course.key]))


def expel(enrollment):
    """Takes the learner off the course: the enrolment goes with the works, marks and progress, the learner leaves
    the course's classes and may come back only by a request the team approves."""
    course, profile = enrollment.course, enrollment.profile
    with transaction.atomic():
        GroupMember.objects.filter(group__course=course, profile=profile).update(is_removed=True)
        if enrollment.delete()[0]:
            Course.objects.filter(id=course.id, enrollments_count__gt=0) \
                .update(enrollments_count=F('enrollments_count') - 1)
        CourseJoinRequest.objects.update_or_create(
            course=course, profile=profile,
            defaults={'status': CourseJoinRequest.EXPELLED, 'text': '', 'reply': '', 'was_expelled': True})
    notify([profile.id], Notification.COURSE, {'what': 'expelled', 'course': course.title},
           url=reverse('course_detail', args=[course.key]))
