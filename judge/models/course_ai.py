"""A course being written by a language model: the plan and how far the writing has gone."""
from django.db import models
from django.db.models import CASCADE, SET_NULL
from django.utils.translation import gettext_lazy as _

from judge.models.course import Course
from judge.models.profile import Profile


class CourseAIJob(models.Model):
    RUNNING = 'running'
    DONE = 'done'
    PARTIAL = 'partial'
    FAILED = 'failed'
    STATUS = ((RUNNING, _('Создаётся')), (DONE, _('Готово')), (PARTIAL, _('Готово не всё')), (FAILED, _('Не удалось')))

    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='course_ai_jobs', on_delete=CASCADE)
    course = models.ForeignKey(Course, verbose_name=_('course'), null=True, blank=True, related_name='ai_jobs',
                               on_delete=SET_NULL)
    params = models.JSONField(verbose_name=_('parameters'), default=dict)
    # [{'module', 'title', 'about', 'status': 'wait' | 'done' | 'failed'}] in reading order
    plan = models.JSONField(verbose_name=_('course plan'), default=list, blank=True)
    status = models.CharField(verbose_name=_('status'), max_length=8, choices=STATUS, default=RUNNING, db_index=True)
    # Only the thread holding this token may write: a restarted job leaves an older thread without a say.
    token = models.CharField(verbose_name=_('run token'), max_length=24, blank=True)
    runs = models.PositiveSmallIntegerField(verbose_name=_('runs'), default=1)
    heartbeat = models.DateTimeField(verbose_name=_('last sign of life'), auto_now_add=True)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = _('AI course draft')
        verbose_name_plural = _('AI course drafts')
        ordering = ['-created', '-id']

    def __str__(self):
        return str(self.params.get('topic', ''))[:80]


class AIUsage(models.Model):
    """AI generations a user started on one day (quizzes and course drafts together)."""
    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='ai_usage', on_delete=CASCADE)
    day = models.DateField(verbose_name=_('day'))
    count = models.PositiveSmallIntegerField(verbose_name=_('generations'), default=0)

    class Meta:
        verbose_name = _('AI usage')
        verbose_name_plural = _('AI usage')
        ordering = ['-day', 'profile_id']
        constraints = [models.UniqueConstraint(fields=['profile', 'day'], name='ai_usage_unique')]
