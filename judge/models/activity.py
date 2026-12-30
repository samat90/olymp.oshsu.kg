"""What teachers, superusers and developers did: created, changed, deleted, whose private things they opened and
under whose account they signed in.

Nobody may change or delete a row, developers included: the model refuses, and on PostgreSQL a trigger of
migration 0260 refuses too. The user is kept without a database link, so deleting a user leaves the rows as they are.
"""
from django.conf import settings
from django.db import models
from django.db.models import DO_NOTHING
from django.utils.translation import gettext_lazy as _


class LogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionError('the activity log is read only')

    def delete(self):
        raise PermissionError('the activity log is read only')


class ActivityLog(models.Model):
    CREATE, UPDATE, DELETE, VIEW, ENTER, ADMIN = 'create', 'update', 'delete', 'view', 'enter', 'admin'
    ACTIONS = ((CREATE, _('Создал')), (UPDATE, _('Изменил')), (DELETE, _('Удалил')), (VIEW, _('Открыл')),
               (ENTER, _('Вошёл под')), (ADMIN, _('Вошёл в админку')))
    LEVELS = (('teacher', _('Преподаватель')), ('superuser', _('Суперпользователь')),
              ('developer', _('Разработчик')))

    user = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name=_('Пользователь'), null=True, on_delete=DO_NOTHING,
                             db_constraint=False, related_name='activity')
    username = models.CharField(verbose_name=_('Логин'), max_length=150)
    level = models.CharField(verbose_name=_('Уровень'), max_length=10, choices=LEVELS)
    action = models.CharField(verbose_name=_('Действие'), max_length=6, choices=ACTIONS)
    model = models.CharField(verbose_name=_('Что'), max_length=60)
    object_id = models.CharField(verbose_name=_('Номер'), max_length=40, blank=True)
    object_repr = models.CharField(verbose_name=_('Объект'), max_length=200, blank=True)
    fields = models.CharField(verbose_name=_('Поля'), max_length=400, blank=True)
    path = models.CharField(verbose_name=_('Страница'), max_length=200, blank=True)
    ip = models.GenericIPAddressField(verbose_name=_('IP'), null=True, blank=True)
    time = models.DateTimeField(verbose_name=_('Время'), auto_now_add=True, db_index=True)

    objects = LogQuerySet.as_manager()

    class Meta:
        verbose_name = _('Действие')
        verbose_name_plural = _('Журнал действий')
        ordering = ['-time', '-id']
        indexes = [models.Index(fields=['username', '-time'], name='activity_user_time')]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionError('the activity log is read only')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError('the activity log is read only')

    def __str__(self):
        return '%s %s %s' % (self.username, self.get_action_display(), self.object_repr or self.model)
