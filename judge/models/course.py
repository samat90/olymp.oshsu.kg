"""Courses: a teacher builds lessons out of free-form blocks, learners enrol, work through them and get graded."""
import os
import re
import secrets
import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import CASCADE, SET_NULL
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils.translation import gettext_lazy as _

from judge.models.profile import Profile

YOUTUBE_ID = re.compile(r'^[A-Za-z0-9_-]{11}$')
YOUTUBE_URL = re.compile(r'(?:youtu\.be/|youtube(?:-nocookie)?\.com/(?:watch\?(?:[^#\s]*&)?v=|embed/|shorts/|live/|v/))'
                         r'([A-Za-z0-9_-]{11})')


def youtube_id(value):
    """The 11-character video id from any YouTube link (or the id itself); '' when there is none."""
    value = (value or '').strip()
    if YOUTUBE_ID.match(value):
        return value
    found = YOUTUBE_URL.search(value)
    return found.group(1) if found else ''


def _upload(folder, filename):
    return 'courses/%s/%s%s' % (folder, uuid.uuid4().hex, os.path.splitext(filename)[1].lower()[:10])


def cover_path(instance, filename):
    return _upload('covers', filename)


def image_path(instance, filename):
    return _upload('images', filename)


def file_path(instance, filename):
    return _upload('files', filename)


def work_path(instance, filename):
    return _upload('work', filename)


def new_key():
    alphabet = 'abcdefghjkmnpqrstuvwxyz23456789'
    while True:
        key = ''.join(secrets.choice(alphabet) for _unused in range(8))
        if not Course.objects.filter(key=key).exists():
            return key


class Course(models.Model):
    PUBLIC = 'public'
    LINK = 'link'
    ORG = 'org'
    INVITE = 'invite'
    ACCESS = ((PUBLIC, _('Открытый')), (LINK, _('По ссылке')), (ORG, _('Для организации')),
              (INVITE, _('Только по приглашению')))
    SCHOOL = 'school'
    UNIVERSITY = 'uni'
    KINDS = (('', _('Свободный курс')), (SCHOOL, _('Школьный предмет')), (UNIVERSITY, _('Дисциплина')))
    DRAFT = 'draft'
    PUBLISHED = 'published'
    STATUS = ((DRAFT, _('Черновик')), (PUBLISHED, _('Опубликован')))
    LANGUAGES = (('ru', 'Русский'), ('ky', 'Кыргызча'), ('en', 'English'))

    author = models.ForeignKey(Profile, verbose_name=_('author'), related_name='courses', on_delete=CASCADE)
    coauthors = models.ManyToManyField(Profile, verbose_name=_('coauthors'), related_name='coauthored_courses',
                                       blank=True)
    # Lead their own classes of the course: see and mark only them, never edit the course.
    teachers = models.ManyToManyField(Profile, verbose_name=_('teachers'), related_name='taught_courses', blank=True)
    title = models.CharField(verbose_name=_('title'), max_length=120)
    instructor_name = models.CharField(verbose_name=_('instructor (printed on the certificate)'), max_length=200,
                                       blank=True)
    description = models.TextField(verbose_name=_('description'), blank=True, max_length=10000)
    cover = models.ImageField(verbose_name=_('cover'), upload_to=cover_path, blank=True)
    subject = models.CharField(verbose_name=_('subject'), max_length=60, blank=True, db_index=True)
    language = models.CharField(verbose_name=_('language'), max_length=2, choices=LANGUAGES, default='ru')
    key = models.CharField(verbose_name=_('link key'), max_length=12, unique=True)
    access = models.CharField(verbose_name=_('access'), max_length=6, choices=ACCESS, default=PUBLIC)
    organization = models.ForeignKey('Organization', verbose_name=_('organization'), null=True, blank=True,
                                     on_delete=SET_NULL, related_name='courses')
    status = models.CharField(verbose_name=_('status'), max_length=9, choices=STATUS, default=DRAFT, db_index=True)
    is_hidden = models.BooleanField(verbose_name=_('hidden by admin'), default=False)
    is_deleted = models.BooleanField(verbose_name=_('deleted by the author'), default=False)
    sequential = models.BooleanField(verbose_name=_('lessons open one after another'), default=False)
    pass_percent = models.PositiveSmallIntegerField(verbose_name=_('pass mark, %'), default=60,
                                                    validators=[MaxValueValidator(100)])
    certificate = models.BooleanField(verbose_name=_('certificate'), default=True)
    reviews_on = models.BooleanField(verbose_name=_('reviews'), default=True)
    auto_mode = models.BooleanField(verbose_name=_('automatic mode'), default=True)
    kind = models.CharField(verbose_name=_('course kind'), max_length=6, choices=KINDS, blank=True, default='')
    grading = models.JSONField(verbose_name=_('grading system'), default=dict, blank=True)
    ai_check = models.BooleanField(verbose_name=_('AI checks written work'), default=True)
    # Enrolment, comments and the test rules of the whole course (judge/utils/course_rules.py).
    options = models.JSONField(verbose_name=_('settings'), default=dict, blank=True)
    invite_code = models.CharField(verbose_name=_('invitation code'), max_length=12, unique=True, null=True,
                                   blank=True)
    enrollments_count = models.PositiveIntegerField(verbose_name=_('learners'), default=0)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True, db_index=True)

    class Meta:
        verbose_name = _('course')
        verbose_name_plural = _('courses')
        ordering = ['-updated']

    def __str__(self):
        return self.title

    @staticmethod
    def is_admin(user):
        """Site admins manage every course: superusers and staff allowed to change courses."""
        return user.is_authenticated and (user.is_superuser or (user.is_staff and user.has_perm('judge.change_course')))

    def is_owner(self, user):
        return user.is_authenticated and self.author_id == user.profile.id

    def is_team(self, user):
        """Author or coauthor."""
        if not user.is_authenticated:
            return False
        pid = user.profile.id
        return self.author_id == pid or self.coauthors.filter(id=pid).exists()

    def can_edit(self, user):
        if not user.is_authenticated or self.is_deleted:
            return False
        return self.is_admin(user) or self.is_team(user)

    def is_teacher(self, user):
        return user.is_authenticated and self.teachers.filter(id=user.profile.id).exists()

    def can_lead(self, user):
        """The team and the course's teachers: the journal and the review of works of their classes."""
        if not user.is_authenticated or self.is_deleted:
            return False
        return self.can_edit(user) or self.is_teacher(user)

    def sees_all_classes(self, user):
        """The author and site admins see every learner; coauthors and teachers only their own classes."""
        return user.is_authenticated and (self.is_admin(user) or self.is_owner(user))

    def can_delete(self, user):
        return user.is_authenticated and not self.is_deleted and (self.is_admin(user) or self.is_owner(user))

    def can_view(self, user):
        if self.is_deleted:
            return False
        if self.can_edit(user):
            return True
        if self.is_hidden or self.status != self.PUBLISHED:
            return False
        if self.is_teacher(user):
            return True
        # Whoever has joined (by invitation, for example) keeps seeing the course.
        joined = self.access in (self.ORG, self.INVITE) and user.is_authenticated
        if joined and self.enrollments.filter(profile_id=user.profile.id).exists():
            return True
        if self.access == self.INVITE:
            return False
        if self.access == self.ORG:
            return user.is_authenticated and self.organization_id is not None and \
                user.profile.organizations.filter(id=self.organization_id).exists()
        return True

    @property
    def in_catalog(self):
        return self.access == self.PUBLIC and self.status == self.PUBLISHED and not self.is_hidden \
            and not self.is_deleted


class CourseModule(models.Model):
    course = models.ForeignKey(Course, verbose_name=_('course'), related_name='modules', on_delete=CASCADE)
    title = models.CharField(verbose_name=_('title'), max_length=120)
    order = models.PositiveSmallIntegerField(verbose_name=_('order'), default=0)
    rules = models.JSONField(verbose_name=_('test rules'), default=dict, blank=True)

    class Meta:
        verbose_name = _('module')
        verbose_name_plural = _('modules')
        ordering = ['course', 'order', 'id']

    def __str__(self):
        return self.title


class CourseLesson(models.Model):
    course = models.ForeignKey(Course, verbose_name=_('course'), related_name='lessons', on_delete=CASCADE)
    module = models.ForeignKey(CourseModule, verbose_name=_('module'), null=True, blank=True, related_name='lessons',
                               on_delete=SET_NULL)
    order = models.PositiveSmallIntegerField(verbose_name=_('order'), default=0)
    title = models.CharField(verbose_name=_('title'), max_length=160)
    is_draft = models.BooleanField(verbose_name=_('draft'), default=False)
    is_required = models.BooleanField(verbose_name=_('required'), default=True)
    mark_required = models.BooleanField(verbose_name=_('needs the "Learned" mark'), default=True)
    period = models.PositiveSmallIntegerField(verbose_name=_('quarter or semester'), default=0)
    work = models.CharField(verbose_name=_('kind of work'), max_length=8, blank=True)
    open_at = models.DateTimeField(verbose_name=_('opens at'), null=True, blank=True)
    deadline = models.DateTimeField(verbose_name=_('deadline'), null=True, blank=True)
    rules = models.JSONField(verbose_name=_('test rules'), default=dict, blank=True)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)

    class Meta:
        verbose_name = _('lesson')
        verbose_name_plural = _('lessons')
        ordering = ['course', 'module__order', 'order', 'id']

    def __str__(self):
        return self.title


class CourseBlock(models.Model):
    TEXT = 'text'
    VIDEO = 'video'
    IMAGE = 'image'
    FILE = 'file'
    TEST = 'test'
    ASSIGNMENT = 'assignment'
    PROBLEM = 'problem'
    EXAM = 'exam'
    TYPES = (
        (TEXT, _('Текст')), (VIDEO, _('Видео')), (IMAGE, _('Картинка')), (FILE, _('Файл')),
        (TEST, _('Тест')), (ASSIGNMENT, _('Задание')), (PROBLEM, _('Задача сайта')), (EXAM, _('Тест сайта')),
    )
    GRADED = (TEST, ASSIGNMENT, PROBLEM, EXAM)
    # The standard kinds of work; a course may add its own (Course.grading['kinds']).
    WORKS = (('class', _('Классная работа')), ('practice', _('Практическая работа')),
             ('home', _('Домашняя работа')), ('test', _('Тест')), ('check', _('Контрольная работа')),
             ('lecture', _('Лекция')), ('lab', _('Лабораторная работа')), ('srsp', _('СРСП')), ('srs', _('СРС')),
             ('project', _('Проект')), ('exam', _('Экзамен')))

    lesson = models.ForeignKey(CourseLesson, verbose_name=_('lesson'), related_name='blocks', on_delete=CASCADE)
    order = models.PositiveSmallIntegerField(verbose_name=_('order'), default=0)
    type = models.CharField(verbose_name=_('type'), max_length=10, choices=TYPES, default=TEXT)
    title = models.CharField(verbose_name=_('title'), max_length=200, blank=True)
    text = models.TextField(verbose_name=_('text'), blank=True, max_length=30000)
    youtube_id = models.CharField(verbose_name=_('YouTube'), max_length=11, blank=True)
    image = models.ImageField(verbose_name=_('image'), upload_to=image_path, blank=True)
    file = models.FileField(verbose_name=_('file'), upload_to=file_path, blank=True)
    problem = models.ForeignKey('Problem', verbose_name=_('problem'), null=True, blank=True, on_delete=SET_NULL,
                                related_name='+')
    exam = models.ForeignKey('Exam', verbose_name=_('test'), null=True, blank=True, on_delete=SET_NULL,
                             related_name='course_blocks')
    points = models.PositiveSmallIntegerField(verbose_name=_('points'), default=10)
    is_required = models.BooleanField(verbose_name=_('required'), default=True)
    work = models.CharField(verbose_name=_('kind of work'), max_length=8, blank=True)
    data = models.JSONField(verbose_name=_('parameters'), default=dict, blank=True)

    class Meta:
        verbose_name = _('lesson block')
        verbose_name_plural = _('lesson blocks')
        ordering = ['lesson', 'order', 'id']

    def __str__(self):
        return '%s: %s' % (self.get_type_display(), self.title or self.lesson.title)

    @property
    def graded(self):
        return self.type in self.GRADED

    @property
    def work_kind(self):
        """The chosen kind of work, or the usual one for this type of block."""
        return self.work or ('test' if self.type in (self.TEST, self.EXAM) else 'practice')

    def kind_in(self, lesson):
        """The kind of work counting the lesson's own kind: step, then lesson, then the usual one."""
        if self.work:
            return self.work
        if lesson is not None and lesson.work:
            return lesson.work
        return self.work_kind


class CourseQuestion(models.Model):
    SINGLE = 'single'
    MULTI = 'multi'
    NUMBER = 'number'
    TEXT = 'text'
    TYPES = ((SINGLE, _('Один вариант')), (MULTI, _('Несколько верных')), (NUMBER, _('Число')),
             (TEXT, _('Короткий ответ')))

    block = models.ForeignKey(CourseBlock, verbose_name=_('block'), related_name='questions', on_delete=CASCADE)
    order = models.PositiveSmallIntegerField(verbose_name=_('order'), default=0)
    type = models.CharField(verbose_name=_('type'), max_length=8, choices=TYPES, default=SINGLE)
    text = models.TextField(verbose_name=_('text'), max_length=3000)
    explanation = models.TextField(verbose_name=_('explanation'), blank=True, max_length=2000)
    points = models.PositiveSmallIntegerField(verbose_name=_('points'), default=1)

    class Meta:
        verbose_name = _('test question')
        verbose_name_plural = _('test questions')
        ordering = ['block', 'order', 'id']

    def __str__(self):
        return self.text[:60]


class CourseOption(models.Model):
    """A choice for single/multi questions; for number/text questions every row is an accepted answer."""
    question = models.ForeignKey(CourseQuestion, verbose_name=_('question'), related_name='options', on_delete=CASCADE)
    order = models.PositiveSmallIntegerField(verbose_name=_('order'), default=0)
    text = models.CharField(verbose_name=_('text'), max_length=300)
    is_correct = models.BooleanField(verbose_name=_('correct'), default=False)

    class Meta:
        verbose_name = _('answer option')
        verbose_name_plural = _('answer options')
        ordering = ['question', 'order', 'id']

    def __str__(self):
        return self.text


class CourseEnrollment(models.Model):
    course = models.ForeignKey(Course, verbose_name=_('course'), related_name='enrollments', on_delete=CASCADE)
    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='course_enrollments', on_delete=CASCADE)
    joined = models.DateTimeField(verbose_name=_('joined'), auto_now_add=True)
    completed_at = models.DateTimeField(verbose_name=_('completed'), null=True, blank=True)
    group = models.CharField(verbose_name=_('class or group'), max_length=30, blank=True)
    # Fixed when the certificate gets its name: later changes of the profile do not rename it.
    certificate_name = models.CharField(verbose_name=_('name on the certificate'), max_length=200, blank=True)
    certificate_code = models.CharField(verbose_name=_('certificate'), max_length=16, unique=True, null=True,
                                        blank=True)
    certificate_result = models.JSONField(verbose_name=_('marks on the certificate'), null=True, blank=True)
    # Certificates taken back after the grades of copied work were lowered (judge/utils/course_revoke.py).
    revoked_certificates = models.JSONField(verbose_name=_('revoked certificates'), default=list, blank=True)
    # Points of old work were given back after the recount of 18.12.2026 (judge/utils/course_restore.py), the
    # certificate taken back that day is not: the course is not finished and no certificate is issued while set.
    certificate_withheld = models.BooleanField(verbose_name=_('certificate withheld'), default=False)
    last_lesson = models.ForeignKey(CourseLesson, verbose_name=_('last lesson'), null=True, blank=True,
                                    on_delete=SET_NULL, related_name='+')

    class Meta:
        verbose_name = _('course enrollment')
        verbose_name_plural = _('course enrollments')
        ordering = ['-joined']
        constraints = [models.UniqueConstraint(fields=['course', 'profile'], name='course_enrollment_unique')]

    def __str__(self):
        return '%s — %s' % (self.profile, self.course)


class CourseProgress(models.Model):
    enrollment = models.ForeignKey(CourseEnrollment, verbose_name=_('enrollment'), related_name='progress',
                                   on_delete=CASCADE)
    lesson = models.ForeignKey(CourseLesson, verbose_name=_('lesson'), related_name='progress', on_delete=CASCADE)
    opened = models.DateTimeField(verbose_name=_('opened'), auto_now_add=True)
    marked_at = models.DateTimeField(verbose_name=_('marked as learned'), null=True, blank=True)
    completed_at = models.DateTimeField(verbose_name=_('completed'), null=True, blank=True)

    class Meta:
        verbose_name = _('lesson progress')
        verbose_name_plural = _('lesson progress')
        constraints = [models.UniqueConstraint(fields=['enrollment', 'lesson'], name='course_progress_unique')]


class CourseAttempt(models.Model):
    enrollment = models.ForeignKey(CourseEnrollment, verbose_name=_('enrollment'), related_name='attempts',
                                   on_delete=CASCADE)
    block = models.ForeignKey(CourseBlock, verbose_name=_('block'), related_name='attempts', on_delete=CASCADE)
    answers = models.JSONField(verbose_name=_('answers'), default=dict, blank=True)
    score = models.FloatField(verbose_name=_('score'), default=0)
    total = models.FloatField(verbose_name=_('total'), default=0)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)

    class Meta:
        verbose_name = _('test attempt')
        verbose_name_plural = _('test attempts')
        ordering = ['-created']

    @property
    def percent(self):
        return round(100 * self.score / self.total) if self.total else 0


class CourseWork(models.Model):
    PENDING = 'pending'
    GRADED = 'graded'
    RETURNED = 'returned'
    STATUS = ((PENDING, _('Ждёт проверки')), (GRADED, _('Оценено')), (RETURNED, _('На доработку')))

    enrollment = models.ForeignKey(CourseEnrollment, verbose_name=_('enrollment'), related_name='submissions',
                                   on_delete=CASCADE)
    block = models.ForeignKey(CourseBlock, verbose_name=_('block'), related_name='submissions', on_delete=CASCADE)
    text = models.TextField(verbose_name=_('answer'), blank=True, max_length=20000)
    file = models.FileField(verbose_name=_('file'), upload_to=work_path, blank=True)
    file_name = models.CharField(verbose_name=_('file name'), max_length=120, blank=True)
    submitted = models.DateTimeField(verbose_name=_('submitted'), auto_now_add=True, db_index=True)
    status = models.CharField(verbose_name=_('status'), max_length=8, choices=STATUS, default=PENDING, db_index=True)
    grade = models.FloatField(verbose_name=_('grade'), null=True, blank=True)
    comment = models.TextField(verbose_name=_('comment'), blank=True, max_length=5000)
    graded_by = models.ForeignKey(Profile, verbose_name=_('graded by'), null=True, blank=True, on_delete=SET_NULL,
                                  related_name='+')
    graded_at = models.DateTimeField(verbose_name=_('graded at'), null=True, blank=True)
    checked_by_ai = models.BooleanField(verbose_name=_('checked by AI'), default=False)
    ai_probability = models.PositiveSmallIntegerField(verbose_name=_('looks AI-written, %'), null=True, blank=True)
    # Set while the grade is reduced for an AI-like answer: the grade the work had before.
    ai_original_grade = models.FloatField(verbose_name=_('grade before the AI penalty'), null=True, blank=True)
    # judge/utils/work_checks.py: 0 none, 1 slight, 2 strong, 3 almost certain.
    ai_level = models.PositiveSmallIntegerField(verbose_name=_('AI suspicion level'), default=0)
    # How the answer was entered on the page (pasted and typed characters, typing time, leaving the page) and why
    # it looks copied (judge/utils/work_checks.py).
    signals = models.JSONField(verbose_name=_('input signals'), default=dict, blank=True)

    class Meta:
        verbose_name = _('assignment submission')
        verbose_name_plural = _('assignment submissions')
        ordering = ['-submitted']


class ProblemOpen(models.Model):
    """When a learner first opened a problem: the time from here to an accepted solution is checked."""
    profile = models.ForeignKey(Profile, verbose_name=_('user'), on_delete=CASCADE, related_name='+')
    problem = models.ForeignKey('Problem', verbose_name=_('problem'), on_delete=CASCADE, related_name='+')
    opened = models.DateTimeField(verbose_name=_('opened'), auto_now_add=True)

    class Meta:
        unique_together = ('profile', 'problem')


class SolutionCheck(models.Model):
    """Why a solution of a course problem does not count toward the course (judge/utils/solution_checks.py).

    The solution keeps its result on the problem itself. `signals` is how the code was entered in the editor
    (None for solutions sent before the editor recorded it), `level` 0 counts, 1..3 does not count until
    a teacher clears it. `restored` is the share of the result given back anyway (judge/utils/give_back.py).
    """
    submission = models.OneToOneField('Submission', verbose_name=_('submission'), on_delete=CASCADE,
                                      related_name='cheat_check')
    signals = models.JSONField(verbose_name=_('input signals'), null=True, blank=True)
    level = models.PositiveSmallIntegerField(verbose_name=_('suspicion level'), default=0, db_index=True)
    why = models.JSONField(verbose_name=_('reasons'), default=dict, blank=True)
    cleared = models.BooleanField(verbose_name=_('cleared by a teacher'), default=False)
    cleared_by = models.ForeignKey(Profile, verbose_name=_('cleared by'), null=True, blank=True,
                                   on_delete=SET_NULL, related_name='+')
    restored = models.PositiveSmallIntegerField(verbose_name=_('points given back, percent'), default=0)


class CourseComment(models.Model):
    lesson = models.ForeignKey(CourseLesson, verbose_name=_('lesson'), related_name='comments', on_delete=CASCADE)
    author = models.ForeignKey(Profile, verbose_name=_('author'), related_name='course_comments', on_delete=CASCADE)
    parent = models.ForeignKey('self', verbose_name=_('reply to'), null=True, blank=True, related_name='replies',
                               on_delete=CASCADE)
    text = models.TextField(verbose_name=_('text'), max_length=3000)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)

    class Meta:
        verbose_name = _('lesson comment')
        verbose_name_plural = _('lesson comments')
        ordering = ['created', 'id']


class CourseReview(models.Model):
    course = models.ForeignKey(Course, verbose_name=_('course'), related_name='reviews', on_delete=CASCADE)
    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='course_reviews', on_delete=CASCADE)
    rating = models.PositiveSmallIntegerField(verbose_name=_('rating'), default=5)
    text = models.TextField(verbose_name=_('review'), blank=True, max_length=2000)
    created = models.DateTimeField(verbose_name=_('created'), auto_now=True)

    class Meta:
        verbose_name = _('course review')
        verbose_name_plural = _('course reviews')
        ordering = ['-created']
        constraints = [models.UniqueConstraint(fields=['course', 'profile'], name='course_review_unique')]


class CourseMark(models.Model):
    """A mark the teacher puts by hand: for a lesson (a kind of work in it, or the whole lesson), a quarter or
    the year (lesson empty)."""
    enrollment = models.ForeignKey(CourseEnrollment, verbose_name=_('enrollment'), related_name='marks',
                                   on_delete=CASCADE)
    lesson = models.ForeignKey(CourseLesson, verbose_name=_('lesson'), null=True, blank=True, related_name='marks',
                               on_delete=CASCADE)
    period = models.PositiveSmallIntegerField(verbose_name=_('quarter or semester'), default=0)
    work = models.CharField(verbose_name=_('kind of work'), max_length=8, blank=True)
    mark = models.PositiveSmallIntegerField(verbose_name=_('mark'), null=True, blank=True,
                                            validators=[MinValueValidator(2), MaxValueValidator(5)])
    percent = models.FloatField(verbose_name=_('percent'), null=True, blank=True,
                                validators=[MinValueValidator(0), MaxValueValidator(100)])
    note = models.CharField(verbose_name=_('comment'), max_length=300, blank=True)
    given_by = models.ForeignKey(Profile, verbose_name=_('graded by'), null=True, blank=True, on_delete=SET_NULL,
                                 related_name='+')
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True)

    class Meta:
        verbose_name = _('journal mark')
        verbose_name_plural = _('journal marks')
        constraints = [
            models.UniqueConstraint(fields=['enrollment', 'lesson', 'work'], name='course_mark_lesson_unique',
                                    condition=models.Q(lesson__isnull=False)),
            models.UniqueConstraint(fields=['enrollment', 'period', 'work'], name='course_mark_part_unique',
                                    condition=models.Q(lesson__isnull=True)),
        ]


class CourseTopicChoice(models.Model):
    """The topic of a project a learner took (an index in the step's list of topics)."""
    enrollment = models.ForeignKey(CourseEnrollment, verbose_name=_('enrollment'), related_name='topic_choices',
                                   on_delete=CASCADE)
    block = models.ForeignKey(CourseBlock, verbose_name=_('step'), related_name='topic_choices', on_delete=CASCADE)
    topic = models.PositiveSmallIntegerField(verbose_name=_('topic'))
    chosen = models.DateTimeField(verbose_name=_('chosen'), auto_now=True)

    class Meta:
        verbose_name = _('project topic')
        verbose_name_plural = _('project topics')
        constraints = [models.UniqueConstraint(fields=['enrollment', 'block'], name='course_topic_unique')]


class CourseJoinRequest(models.Model):
    """A request to join a course that enrols by request (or a paid one): the team approves or rejects it."""
    PENDING = 'pending'
    REJECTED = 'rejected'
    EXPELLED = 'expelled'   # taken off the course: comes back only by an approved request
    STATUS = ((PENDING, _('waiting')), (REJECTED, _('rejected')), (EXPELLED, _('expelled')))

    course = models.ForeignKey(Course, verbose_name=_('course'), related_name='join_requests', on_delete=CASCADE)
    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='course_requests', on_delete=CASCADE)
    text = models.CharField(verbose_name=_('message'), max_length=500, blank=True)
    status = models.CharField(verbose_name=_('status'), max_length=8, choices=STATUS, default=PENDING)
    reply = models.CharField(verbose_name=_('reason of the rejection'), max_length=300, blank=True)
    was_expelled = models.BooleanField(verbose_name=_('was expelled'), default=False)
    created = models.DateTimeField(verbose_name=_('sent'), auto_now=True)

    class Meta:
        verbose_name = _('request to join a course')
        verbose_name_plural = _('requests to join courses')
        constraints = [models.UniqueConstraint(fields=['course', 'profile'], name='course_request_unique')]


class CourseGradeChange(models.Model):
    """One change of a learner's result: who or what changed it, when, from which value to which."""
    TEACHER = 'teacher'
    AI = 'ai'
    TESTS = 'tests'
    AUTO = 'auto'
    SOURCES = ((TEACHER, _('Преподаватель')), (AI, _('ИИ')), (TESTS, _('Автотесты')), (AUTO, _('Автоматически')))

    course = models.ForeignKey(Course, verbose_name=_('course'), related_name='grade_changes', on_delete=CASCADE)
    enrollment = models.ForeignKey(CourseEnrollment, verbose_name=_('enrollment'), related_name='grade_changes',
                                   on_delete=CASCADE)
    work = models.ForeignKey('CourseWork', verbose_name=_('work'), null=True, blank=True, on_delete=SET_NULL,
                             related_name='+')
    what = models.CharField(verbose_name=_('what'), max_length=200)
    old = models.CharField(verbose_name=_('was'), max_length=24, blank=True)
    new = models.CharField(verbose_name=_('became'), max_length=24, blank=True)
    source = models.CharField(verbose_name=_('by'), max_length=8, choices=SOURCES, default=TEACHER)
    by = models.ForeignKey(Profile, verbose_name=_('teacher'), null=True, blank=True, on_delete=SET_NULL,
                           related_name='+')
    time = models.DateTimeField(verbose_name=_('time'), auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = _('grade change')
        verbose_name_plural = _('grade changes')
        ordering = ['-time', '-id']
        indexes = [models.Index(fields=['course', '-time'])]


def material_path(instance, filename):
    return _upload('%s/materials' % instance.course.key, filename)


class CourseMaterial(models.Model):
    """Extra material of a teacher: for the whole course, one module or one lesson."""
    FILE = 'file'
    LINK = 'link'
    VIDEO = 'video'
    NOTE = 'note'
    KINDS = ((FILE, _('Файл')), (LINK, _('Ссылка')), (VIDEO, _('Видео')), (NOTE, _('Заметка')))

    course = models.ForeignKey(Course, verbose_name=_('course'), related_name='materials', on_delete=CASCADE)
    module = models.ForeignKey(CourseModule, verbose_name=_('module'), null=True, blank=True,
                               related_name='materials', on_delete=CASCADE)
    lesson = models.ForeignKey(CourseLesson, verbose_name=_('lesson'), null=True, blank=True,
                               related_name='materials', on_delete=CASCADE)
    kind = models.CharField(verbose_name=_('type'), max_length=5, choices=KINDS, default=FILE)
    title = models.CharField(verbose_name=_('title'), max_length=200)
    description = models.TextField(verbose_name=_('description'), blank=True, max_length=2000)
    url = models.URLField(verbose_name=_('link'), max_length=500, blank=True)
    file = models.FileField(verbose_name=_('file'), upload_to=material_path, blank=True, max_length=200)
    file_name = models.CharField(verbose_name=_('file name'), max_length=120, blank=True)
    order = models.PositiveSmallIntegerField(verbose_name=_('order'), default=0)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)

    class Meta:
        verbose_name = _('course material')
        verbose_name_plural = _('course materials')
        ordering = ['order', 'id']

    def __str__(self):
        return self.title

    @property
    def youtube(self):
        return youtube_id(self.url) if self.kind == self.VIDEO else ''


@receiver(post_delete, sender=CourseMaterial, dispatch_uid='course_material_file_delete')
def material_file_delete(sender, instance, **kwargs):
    if instance.file:
        instance.file.delete(save=False)
