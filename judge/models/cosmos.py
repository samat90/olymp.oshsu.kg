"""The game «Код Вселенной»: passed missions, projects of the laboratory and the explored objects."""
from django.db import models
from django.db.models import CASCADE
from django.utils.translation import gettext_lazy as _

from judge.models.games import new_project_key
from judge.models.profile import Profile


class CosmosProgress(models.Model):
    """A mission a user has passed, with the best number of stars; the missions live in judge.utils.cosmos."""
    # The game for the achievements (judge/utils/game_catalog.py); its tables are not read while an olympiad runs.
    achievement_game = {'key': 'cosmos', 'prefix': 'cs', 'title': _('Код Вселенной'), 'order': 2,
                        'levels': 'judge.utils.cosmos.BY_ID', 'level_field': 'mission', 'projects': 'CosmosProject',
                        'busy': True}

    profile = models.ForeignKey(Profile, verbose_name=_('user'), on_delete=CASCADE, related_name='cosmos_progress')
    mission = models.CharField(verbose_name=_('миссия'), max_length=8)
    stars = models.PositiveSmallIntegerField(verbose_name=_('звёзды'), default=1)
    code = models.TextField(verbose_name=_('решение'), blank=True, default='')
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True)

    class Meta:
        verbose_name = _('пройденная миссия Кода Вселенной')
        verbose_name_plural = _('Код Вселенной: пройденные миссии')
        ordering = ['-updated', '-id']
        constraints = [models.UniqueConstraint(fields=['profile', 'mission'], name='cosmos_progress_unique')]

    def __str__(self):
        return '%s %s: %d' % (self.profile_id, self.mission, self.stars)


class CosmosProject(models.Model):
    """A program from the laboratory. Anyone with the link may open it; public ones are listed in the gallery."""

    key = models.CharField(verbose_name=_('ключ ссылки'), max_length=12, unique=True, default=new_project_key)
    author = models.ForeignKey(Profile, verbose_name=_('author'), on_delete=CASCADE, related_name='cosmos_projects')
    title = models.CharField(verbose_name=_('название'), max_length=60)
    code = models.TextField(verbose_name=_('программа'), blank=True, default='')
    level = models.PositiveSmallIntegerField(verbose_name=_('уровень'), default=1)
    is_public = models.BooleanField(verbose_name=_('в галерее'), default=False)
    is_hidden = models.BooleanField(verbose_name=_('скрыт модератором'), default=False)
    is_deleted = models.BooleanField(verbose_name=_('deleted by the author'), default=False)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True)

    class Meta:
        verbose_name = _('проект Кода Вселенной')
        verbose_name_plural = _('Код Вселенной: проекты')
        ordering = ['-updated', '-id']
        indexes = [models.Index(fields=['is_public', 'is_deleted', '-updated'], name='cosmos_gallery_idx')]

    def __str__(self):
        return self.title


class CosmosExplored(models.Model):
    """Names of the objects a user has looked at, and the last place of the camera."""

    profile = models.OneToOneField(Profile, verbose_name=_('user'), on_delete=CASCADE, related_name='cosmos_explored')
    names = models.JSONField(verbose_name=_('объекты'), default=list, blank=True)
    view = models.JSONField(verbose_name=_('вид'), default=dict, blank=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True)

    class Meta:
        verbose_name = _('исследованное в Коде Вселенной')
        verbose_name_plural = _('Код Вселенной: исследованное')

    def __str__(self):
        return '%s: %d' % (self.profile_id, len(self.names or []))
