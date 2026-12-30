"""Hints and a walkthrough of a problem that open after unsuccessful attempts."""
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import CASCADE
from django.utils.translation import gettext_lazy as _

from judge.models.problem import Problem
from judge.models.profile import Profile


class ProblemHint(models.Model):
    HINT = 'hint'
    ANALYSIS = 'analysis'
    KINDS = ((HINT, _('Подсказка')), (ANALYSIS, _('Разбор')))

    problem = models.ForeignKey(Problem, verbose_name=_('problem'), related_name='hints', on_delete=CASCADE)
    kind = models.CharField(verbose_name=_('type'), max_length=8, choices=KINDS, default=HINT)
    order = models.PositiveSmallIntegerField(verbose_name=_('order'), default=0)
    text = models.TextField(verbose_name=_('text'), max_length=20000)
    after_fails = models.PositiveSmallIntegerField(
        verbose_name=_('opens after unsuccessful submissions'), default=3,
        validators=[MinValueValidator(0), MaxValueValidator(100)])
    after_minutes = models.PositiveIntegerField(
        verbose_name=_('or this many minutes after the first submission'), null=True, blank=True,
        validators=[MaxValueValidator(60 * 24 * 30)])

    class Meta:
        verbose_name = _('problem hint')
        verbose_name_plural = _('problem hints')
        ordering = ['problem', 'kind', 'order', 'id']

    def __str__(self):
        return '%s: %s' % (self.problem_id, self.text[:60])


class HintView(models.Model):
    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='hint_views', on_delete=CASCADE)
    hint = models.ForeignKey(ProblemHint, verbose_name=_('problem hint'), related_name='views', on_delete=CASCADE)
    opened = models.DateTimeField(verbose_name=_('opened'), auto_now_add=True)

    class Meta:
        verbose_name = _('opened hint')
        verbose_name_plural = _('opened hints')
        constraints = [models.UniqueConstraint(fields=['profile', 'hint'], name='hint_view_unique')]
