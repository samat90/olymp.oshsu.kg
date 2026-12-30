"""The PyLand game: passed levels and the projects of the workshop."""
from django.db import models
from django.db.models import CASCADE
from django.utils.crypto import get_random_string
from django.utils.translation import gettext_lazy as _

from judge.models.profile import Profile


def new_project_key():
    return get_random_string(10, 'abcdefghijkmnpqrstuvwxyz23456789')


class PyLandProgress(models.Model):
    """A level a user has passed, with the best number of stars; the levels live in judge.utils.pyland."""
    # A model with `achievement_game` is a game for the achievements (judge/utils/game_catalog.py): its tiers appear
    # by themselves. levels: the dotted path of the levels that exist (a dict or a list of ids).
    achievement_game = {'key': 'pyland', 'prefix': 'pl', 'title': _('ПитонЛенд'), 'order': 1,
                        'levels': 'judge.utils.pyland.BY_ID', 'projects': 'PyLandProject'}

    profile = models.ForeignKey(Profile, verbose_name=_('user'), on_delete=CASCADE, related_name='pyland_progress')
    level = models.CharField(verbose_name=_('уровень'), max_length=8)
    stars = models.PositiveSmallIntegerField(verbose_name=_('звёзды'), default=1)
    code = models.TextField(verbose_name=_('решение'), blank=True, default='')
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True)

    class Meta:
        verbose_name = _('пройденный уровень ПитонЛенда')
        verbose_name_plural = _('ПитонЛенд: пройденные уровни')
        ordering = ['-updated', '-id']
        constraints = [models.UniqueConstraint(fields=['profile', 'level'], name='pyland_progress_unique')]

    def __str__(self):
        return '%s %s: %d' % (self.profile_id, self.level, self.stars)


class PyLandProject(models.Model):
    """A program from the workshop. Anyone with the link may open it; public ones are listed in the gallery."""

    key = models.CharField(verbose_name=_('ключ ссылки'), max_length=12, unique=True, default=new_project_key)
    author = models.ForeignKey(Profile, verbose_name=_('author'), on_delete=CASCADE, related_name='pyland_projects')
    title = models.CharField(verbose_name=_('название'), max_length=60)
    code = models.TextField(verbose_name=_('программа'), blank=True, default='')
    hero = models.CharField(verbose_name=_('герой'), max_length=8, default='cat')
    background = models.CharField(verbose_name=_('фон'), max_length=12, default='meadow')
    is_public = models.BooleanField(verbose_name=_('в галерее'), default=False)
    is_hidden = models.BooleanField(verbose_name=_('скрыт модератором'), default=False)
    is_deleted = models.BooleanField(verbose_name=_('deleted by the author'), default=False)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True)

    class Meta:
        verbose_name = _('проект ПитонЛенда')
        verbose_name_plural = _('ПитонЛенд: проекты')
        ordering = ['-updated', '-id']
        indexes = [models.Index(fields=['is_public', 'is_deleted', '-updated'], name='pyland_gallery_idx')]

    def __str__(self):
        return self.title
