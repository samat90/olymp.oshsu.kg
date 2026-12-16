"""Classes of a course: who sees which learners in the journal and the review of works, and enrolment by a class."""
from django.db import transaction
from django.db.models import F

from judge.models import Course, CourseEnrollment, GroupMember, StudyGroup

NO_CLASS = 'none'


def classes_of(course, user):
    """Active classes of the course the user may open in its journal: all of them for the author, own ones else."""
    groups = StudyGroup.objects.filter(course=course, is_archived=False).select_related('teacher__user')
    if not course.sees_all_classes(user):
        groups = groups.filter(teacher=user.profile)
    return groups.order_by('title', 'id')


def members_of(groups):
    return GroupMember.objects.filter(group__in=groups, is_removed=False).values('profile_id')


def visible_enrollments(course, user):
    """Learners the user may see and mark: everyone for the author, the members of own classes for the rest."""
    enrollments = CourseEnrollment.objects.filter(course=course)
    if course.sees_all_classes(user):
        return enrollments
    return enrollments.filter(profile_id__in=members_of(classes_of(course, user)))


def without_class(course):
    every = StudyGroup.objects.filter(course=course, is_archived=False)
    return CourseEnrollment.objects.filter(course=course).exclude(profile_id__in=members_of(every))


def chosen(course, user, value, groups):
    """(enrollments, choice) for the class picked in the journal: a class id, NO_CLASS or '' for all."""
    enrollments = visible_enrollments(course, user)
    if value == NO_CLASS and course.sees_all_classes(user):
        return enrollments.filter(id__in=without_class(course).values('id')), NO_CLASS
    if value.isdecimal() and len(value) < 10:
        group = next((g for g in groups if g.id == int(value)), None)
        if group is not None:
            return enrollments.filter(profile_id__in=members_of([group])), str(group.id)
    return enrollments, ''


def class_names(course, profile_ids):
    """{profile id: 'class, class'} over the course's active classes."""
    names = {}
    for profile_id, title in GroupMember.objects.filter(
            group__course=course, group__is_archived=False, is_removed=False, profile_id__in=profile_ids) \
            .order_by('group__title').values_list('profile_id', 'group__title'):
        names[profile_id] = '%s, %s' % (names[profile_id], title) if profile_id in names else title
    return names


def enrol(group, profile):
    """Joining a class of a course enrols on the course: the class code stands for its PIN."""
    course = group.course
    if course is None or course.is_deleted or course.status != Course.PUBLISHED:
        return None
    with transaction.atomic():
        enrollment, created = CourseEnrollment.objects.get_or_create(course=course, profile=profile)
        if created:
            Course.objects.filter(id=course.id).update(enrollments_count=F('enrollments_count') + 1)
    return enrollment


def enrol_members(group):
    for member in group.members.filter(is_removed=False).select_related('profile'):
        enrol(group, member.profile)
