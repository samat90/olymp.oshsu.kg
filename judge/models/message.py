"""Private messages between users: text only, like a chat on the phone.

Status for the sender, as on a phone: sent, delivered (the recipient opened any page of the site or the open page
asked for news), read (the recipient opened the dialog).

Closed for the participants of a running watched olympiad (judge.utils.messages.is_locked): they neither write
nor read new messages until their round ends; what others write to them waits.
"""
from django.db import models
from django.db.models import CASCADE
from django.utils.translation import gettext_lazy as _

from judge.models.profile import Profile

MESSAGE_MAX_LENGTH = 2000


class PrivateMessage(models.Model):
    sender = models.ForeignKey(Profile, verbose_name=_('От кого'), related_name='sent_messages', on_delete=CASCADE)
    recipient = models.ForeignKey(Profile, verbose_name=_('Кому'), related_name='received_messages',
                                  on_delete=CASCADE)
    text = models.TextField(verbose_name=_('Текст'), max_length=MESSAGE_MAX_LENGTH)
    created = models.DateTimeField(verbose_name=_('Время'), auto_now_add=True, db_index=True)
    delivered_at = models.DateTimeField(verbose_name=_('Доставлено'), null=True, blank=True)
    read_at = models.DateTimeField(verbose_name=_('Прочитано'), null=True, blank=True)
    reported = models.BooleanField(verbose_name=_('Есть жалоба'), default=False)

    class Meta:
        verbose_name = _('Личное сообщение')
        verbose_name_plural = _('Личные сообщения')
        ordering = ['-id']
        indexes = [
            models.Index(fields=['recipient', 'read_at'], name='message_unread'),
            models.Index(fields=['sender', 'recipient', '-id'], name='message_dialog'),
        ]

    def __str__(self):
        return '%s → %s' % (self.sender, self.recipient)


class UserBlock(models.Model):
    """`blocker` does not receive messages from `blocked`."""
    blocker = models.ForeignKey(Profile, verbose_name=_('Кто'), related_name='message_blocks', on_delete=CASCADE)
    blocked = models.ForeignKey(Profile, verbose_name=_('Кого'), related_name='+', on_delete=CASCADE)
    created = models.DateTimeField(verbose_name=_('Время'), auto_now_add=True)

    class Meta:
        verbose_name = _('Блокировка сообщений')
        verbose_name_plural = _('Блокировки сообщений')
        constraints = [models.UniqueConstraint(fields=['blocker', 'blocked'], name='message_block_once')]

    def __str__(self):
        return '%s ⊘ %s' % (self.blocker, self.blocked)
