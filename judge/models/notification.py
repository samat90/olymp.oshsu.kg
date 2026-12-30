"""Notifications shown under the bell in the header: a teacher request for the administrators, a violation in an
olympiad for its jury, a decision for the applicant and so on.

The text is not stored: `kind` and `data` are, and the text is written in the reader's language when shown
(judge.utils.notifications.describe).
"""
from django.db import models
from django.db.models import CASCADE
from django.utils.translation import gettext_lazy as _

from judge.models.profile import Profile


class Notification(models.Model):
    TEACHER_REQUEST = 'teacher_request'
    TEACHER_DECISION = 'teacher_decision'
    VIOLATION = 'violation'
    CO_ORGANIZER = 'co_organizer'
    MESSAGE_REPORT = 'message_report'
    EXAM = 'exam'
    COURSE = 'course'
    HOSTING = 'hosting'
    KINDS = (
        (TEACHER_REQUEST, _('Заявка преподавателя')),
        (TEACHER_DECISION, _('Решение по заявке преподавателя')),
        (VIOLATION, _('Нарушение на соревновании')),
        (CO_ORGANIZER, _('Организатор соревнования')),
        (MESSAGE_REPORT, _('Жалоба на сообщение')),
        (EXAM, _('Тест')),
        (COURSE, _('Курс')),
        (HOSTING, _('Проекты')),
    )

    recipient = models.ForeignKey(Profile, verbose_name=_('Кому'), related_name='notifications', on_delete=CASCADE)
    kind = models.CharField(verbose_name=_('Вид'), max_length=24, choices=KINDS)
    data = models.JSONField(verbose_name=_('Данные'), default=dict, blank=True)
    url = models.CharField(verbose_name=_('Ссылка'), max_length=255, blank=True, default='')
    # Repeated news about the same thing (one participant leaving the page again and again) updates one row.
    group = models.CharField(max_length=64, blank=True, default='', db_index=True)
    created = models.DateTimeField(verbose_name=_('Время'), auto_now_add=True, db_index=True)
    is_read = models.BooleanField(verbose_name=_('Прочитано'), default=False)

    class Meta:
        verbose_name = _('Уведомление')
        verbose_name_plural = _('Уведомления')
        ordering = ['-id']
        indexes = [models.Index(fields=['recipient', 'is_read', '-id'], name='notification_unread')]

    def __str__(self):
        return '%s -> %s' % (self.kind, self.recipient_id)
