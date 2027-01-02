"""Push notifications of the site (judge.utils.webpush): a browser or an installed site that agreed to receive them,
and the key the site signs them with.

The key is made on the server the first time it is needed and stays only in its database.
"""
from django.db import models
from django.db.models import CASCADE
from django.utils.translation import gettext_lazy as _

from judge.models.profile import Profile


class PushSubscription(models.Model):
    profile = models.ForeignKey(Profile, verbose_name=_('Кому'), related_name='push_subscriptions', on_delete=CASCADE)
    endpoint = models.CharField(verbose_name=_('Адрес'), max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=64)
    # The language of the site in that browser: the texts of the notifications are written in it.
    language = models.CharField(verbose_name=_('Язык'), max_length=8, default='ru')
    user_agent = models.CharField(verbose_name=_('Браузер'), max_length=255, blank=True, default='')
    created = models.DateTimeField(verbose_name=_('Создано'), auto_now_add=True)
    last_sent = models.DateTimeField(verbose_name=_('Последняя отправка'), null=True, blank=True)

    class Meta:
        verbose_name = _('Подписка на push-уведомления')
        verbose_name_plural = _('Подписки на push-уведомления')

    def __str__(self):
        return '%s: %s' % (self.profile_id, self.endpoint[:60])


class PushKey(models.Model):
    """The VAPID key pair of the site: one row."""
    private_pem = models.TextField()
    public_key = models.CharField(max_length=120)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _('Ключ push-уведомлений')
        verbose_name_plural = _('Ключи push-уведомлений')
