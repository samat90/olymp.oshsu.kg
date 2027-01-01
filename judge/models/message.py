"""Private messages between users: text only, like a chat on the phone.

Status for the sender, as on a phone: sent, delivered (the recipient opened any page of the site or the open page
asked for news), read (the recipient opened the dialog).

Like in a messenger, a message can answer another one (reply_to), come forwarded, be edited for a while, be
deleted for everyone (deleted_at: both see «Сообщение удалено», the text stays for the administrators) or only for
one side (hidden_by_*). `changed` is the time of the last edit or deletion: the open dialog asks for these.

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
    reply_to = models.ForeignKey('self', verbose_name=_('Ответ на'), related_name='+', null=True, blank=True,
                                 on_delete=models.SET_NULL)
    forwarded = models.BooleanField(verbose_name=_('Пересланное'), default=False)
    edited_at = models.DateTimeField(verbose_name=_('Изменено'), null=True, blank=True)
    deleted_at = models.DateTimeField(verbose_name=_('Удалено у всех'), null=True, blank=True)
    hidden_by_sender = models.BooleanField(verbose_name=_('Удалено у отправителя'), default=False)
    hidden_by_recipient = models.BooleanField(verbose_name=_('Удалено у получателя'), default=False)
    changed = models.DateTimeField(verbose_name=_('Последнее изменение'), null=True, blank=True)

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
