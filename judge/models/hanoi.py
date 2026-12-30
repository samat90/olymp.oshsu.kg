"""The game «Ханойская башня»: passed levels with the best result."""
from django.db import models
from django.db.models import CASCADE
from django.utils.translation import gettext_lazy as _

from judge.models.profile import Profile


class HanoiProgress(models.Model):
    """A level a user has passed: the best stars, the fewest moves and the program, if solved with code."""
    # The game for the achievements (judge/utils/game_catalog.py): played by hand or with code, so a solution with
    # code earns an achievement of its own; its tables are not read while an olympiad runs.
    achievement_game = {'key': 'hanoi', 'prefix': 'hn', 'title': _('Ханойская башня'), 'order': 3,
                        'levels': 'judge.utils.hanoi.BY_ID', 'by_hand': True, 'busy': True}

    profile = models.ForeignKey(Profile, verbose_name=_('user'), on_delete=CASCADE, related_name='hanoi_progress')
    level = models.CharField(verbose_name=_('уровень'), max_length=16)
    stars = models.PositiveSmallIntegerField(verbose_name=_('звёзды'), default=1)
    moves = models.PositiveIntegerField(verbose_name=_('ходы'), default=0)
    code = models.TextField(verbose_name=_('решение'), blank=True, default='')
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True)

    class Meta:
        verbose_name = _('пройденный уровень Ханойской башни')
        verbose_name_plural = _('Ханойская башня: пройденные уровни')
        ordering = ['-updated', '-id']
        constraints = [models.UniqueConstraint(fields=['profile', 'level'], name='hanoi_progress_unique')]

    def __str__(self):
        return '%s %s: %d' % (self.profile_id, self.level, self.stars)
