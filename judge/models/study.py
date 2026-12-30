"""Daily problem, day streaks, achievements and experience."""
from django.db import models
from django.db.models import CASCADE
from django.utils.translation import gettext_lazy as _

from judge.models.problem import Problem
from judge.models.profile import Profile


class DailyProblem(models.Model):
    date = models.DateField(verbose_name=_('date'), unique=True)
    problem = models.ForeignKey(Problem, verbose_name=_('problem'), on_delete=CASCADE, related_name='+')
    is_manual = models.BooleanField(verbose_name=_('chosen by an administrator'), default=True)

    class Meta:
        verbose_name = _('daily problem')
        verbose_name_plural = _('daily problems')
        ordering = ['-date']

    def __str__(self):
        return '%s: %s' % (self.date, self.problem_id)


class DailyActivity(models.Model):
    """A day that counts for the streak of a user."""

    PROBLEM = 'problem'
    QUESTION = 'question'
    SOURCES = ((PROBLEM, _('daily problem')), (QUESTION, _('daily question')))

    profile = models.ForeignKey(Profile, verbose_name=_('user'), on_delete=CASCADE, related_name='daily_activity')
    date = models.DateField(verbose_name=_('date'))
    source = models.CharField(verbose_name=_('source'), max_length=8, choices=SOURCES, default=PROBLEM)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)

    class Meta:
        verbose_name = _('day of a streak')
        verbose_name_plural = _('days of streaks')
        ordering = ['-date']
        constraints = [models.UniqueConstraint(fields=['profile', 'date'], name='daily_activity_unique')]

    def __str__(self):
        return '%s %s' % (self.profile_id, self.date)


class UserAchievement(models.Model):
    """An achievement a user has earned; the list of achievements lives in judge.utils.achievements."""

    profile = models.ForeignKey(Profile, verbose_name=_('user'), on_delete=CASCADE, related_name='achievements')
    key = models.CharField(verbose_name=_('achievement'), max_length=24)
    earned = models.DateTimeField(verbose_name=_('earned'), auto_now_add=True)
    seen = models.BooleanField(verbose_name=_('shown to the user'), default=False)

    class Meta:
        verbose_name = _('user achievement')
        verbose_name_plural = _('user achievements')
        ordering = ['-earned', '-id']
        constraints = [models.UniqueConstraint(fields=['profile', 'key'], name='user_achievement_unique')]

    def __str__(self):
        return '%s %s' % (self.profile_id, self.key)


class StudyStats(models.Model):
    """Experience and the numbers behind it, recounted from the facts (never added up step by step)."""

    profile = models.OneToOneField(Profile, verbose_name=_('user'), on_delete=CASCADE, related_name='study_stats')
    xp = models.PositiveIntegerField(verbose_name=_('experience'), default=0, db_index=True)
    data = models.JSONField(verbose_name=_('parameters'), default=dict, blank=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True)

    class Meta:
        verbose_name = _('study statistics')
        verbose_name_plural = _('study statistics')

    def __str__(self):
        return '%s: %d XP' % (self.profile_id, self.xp)
