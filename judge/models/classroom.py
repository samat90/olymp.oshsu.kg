"""The teacher's room: classes joined by a code, homework with due dates, marks."""
import secrets

from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import CASCADE, Q, SET_NULL
from django.utils.translation import gettext_lazy as _

from judge.models.cards import Deck
from judge.models.course import Course, CourseLesson
from judge.models.problem import Problem
from judge.models.profile import Profile

# No look-alike characters: the code is read from a board and typed on a phone.
CODE_ALPHABET = '0123456789'  # digits are what children type easily; older letter codes still work
CODE_LENGTH = 6


def new_join_code():
    while True:
        code = ''.join(secrets.choice(CODE_ALPHABET) for _unused in range(CODE_LENGTH))
        if not StudyGroup.objects.filter(code=code).exists():
            return code


class StudyGroup(models.Model):
    teacher = models.ForeignKey(Profile, verbose_name=_('teacher'), related_name='study_groups', on_delete=CASCADE)
    title = models.CharField(verbose_name=_('title'), max_length=120)
    subject = models.CharField(verbose_name=_('subject'), max_length=60, blank=True)
    code = models.CharField(verbose_name=_('join code'), max_length=CODE_LENGTH, unique=True)
    joining_open = models.BooleanField(verbose_name=_('new members may join'), default=True)
    is_archived = models.BooleanField(verbose_name=_('archived'), default=False)
    # Joining the class enrols on this course; the course journal shows its classes apart.
    course = models.ForeignKey(Course, verbose_name=_('course'), null=True, blank=True, related_name='study_groups',
                               on_delete=SET_NULL)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)

    class Meta:
        verbose_name = _('study class')
        verbose_name_plural = _('study classes')
        ordering = ['is_archived', '-created']

    def __str__(self):
        return self.title

    @staticmethod
    def is_admin(user):
        return user.is_authenticated and \
            (user.is_superuser or (user.is_staff and user.has_perm('judge.change_studygroup')))

    def can_manage(self, user):
        """The teacher of the class (while still a teacher) and site administrators."""
        if not user.is_authenticated:
            return False
        if self.is_admin(user):
            return True
        return self.teacher_id == user.profile.id and may_lead_classes(user.profile)


def led_courses(profile):
    """Courses whose journal the user keeps: as author, coauthor or teacher."""
    return Course.objects.filter(Q(author=profile) | Q(coauthors=profile) | Q(teachers=profile),
                                 is_deleted=False).distinct()


def may_lead_classes(profile):
    """Teachers with the "classes" right, and everyone who keeps the journal of a course."""
    return profile.has_teacher_right('classes') or led_courses(profile).exists()


class GroupMember(models.Model):
    group = models.ForeignKey(StudyGroup, verbose_name=_('study class'), related_name='members', on_delete=CASCADE)
    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='group_memberships', on_delete=CASCADE)
    joined = models.DateTimeField(verbose_name=_('joined'), auto_now_add=True)
    is_removed = models.BooleanField(verbose_name=_('removed'), default=False)

    class Meta:
        verbose_name = _('class member')
        verbose_name_plural = _('class members')
        constraints = [models.UniqueConstraint(fields=['group', 'profile'], name='group_member_unique')]


class Homework(models.Model):
    group = models.ForeignKey(StudyGroup, verbose_name=_('study class'), related_name='homework', on_delete=CASCADE)
    title = models.CharField(verbose_name=_('title'), max_length=160)
    description = models.TextField(verbose_name=_('description'), blank=True, max_length=3000)
    due = models.DateTimeField(verbose_name=_('due date'), null=True, blank=True)
    is_deleted = models.BooleanField(verbose_name=_('deleted by the author'), default=False)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)

    class Meta:
        verbose_name = _('homework')
        verbose_name_plural = _('homework')
        ordering = ['-created', '-id']

    def __str__(self):
        return self.title


class HomeworkItem(models.Model):
    PROBLEM = 'problem'
    DECK = 'deck'
    LESSON = 'lesson'
    EXAM = 'exam'
    KINDS = ((PROBLEM, _('Задача сайта')), (DECK, _('Тест по карточкам')), (LESSON, _('Урок курса')), (EXAM, _('Тест')))

    homework = models.ForeignKey(Homework, verbose_name=_('homework'), related_name='items', on_delete=CASCADE)
    kind = models.CharField(verbose_name=_('type'), max_length=8, choices=KINDS)
    order = models.PositiveSmallIntegerField(verbose_name=_('order'), default=0)
    problem = models.ForeignKey(Problem, verbose_name=_('problem'), null=True, blank=True, related_name='+',
                                on_delete=SET_NULL)
    deck = models.ForeignKey(Deck, verbose_name=_('card deck'), null=True, blank=True, related_name='+',
                             on_delete=SET_NULL)
    lesson = models.ForeignKey(CourseLesson, verbose_name=_('lesson'), null=True, blank=True, related_name='+',
                               on_delete=SET_NULL)
    exam = models.ForeignKey('Exam', verbose_name=_('test'), null=True, blank=True, related_name='+',
                             on_delete=SET_NULL)
    first_only = models.BooleanField(verbose_name=_('only the first attempt counts'), default=False)
    # Cards of a whole test when the task was set: later changes of the deck do not undo finished tests.
    min_questions = models.PositiveSmallIntegerField(verbose_name=_('questions in a whole test'), default=0)
    target = models.PositiveSmallIntegerField(verbose_name=_('pass mark, %'), default=100,
                                              validators=[MaxValueValidator(100)])

    class Meta:
        verbose_name = _('homework task')
        verbose_name_plural = _('homework tasks')
        ordering = ['homework', 'order', 'id']


class HomeworkMark(models.Model):
    """The teacher's own mark; without one the journal shows the mark counted automatically."""

    homework = models.ForeignKey(Homework, verbose_name=_('homework'), related_name='marks', on_delete=CASCADE)
    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='homework_marks', on_delete=CASCADE)
    grade = models.PositiveSmallIntegerField(verbose_name=_('grade'), null=True, blank=True,
                                             validators=[MaxValueValidator(100)])
    comment = models.CharField(verbose_name=_('comment'), max_length=500, blank=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True)

    class Meta:
        verbose_name = _('homework mark')
        verbose_name_plural = _('homework marks')
        constraints = [models.UniqueConstraint(fields=['homework', 'profile'], name='homework_mark_unique')]
