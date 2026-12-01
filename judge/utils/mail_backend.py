"""Sends through the mail server filled in on the administrator's page; otherwise through the old backend."""
from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.base import BaseEmailBackend

from judge.utils import site_secrets

TIMEOUT = 20
DEFAULT_PORTS = {'ssl': 465, 'starttls': 587, 'none': 25}


def smtp_connection(conf, fail_silently=False):
    security = conf.get('email_security') or 'ssl'
    return get_connection(
        site_secrets.SMTP_BACKEND, fail_silently=fail_silently,
        host=conf['email_host'], port=int(conf.get('email_port') or DEFAULT_PORTS[security]),
        username=conf.get('email_user', ''), password=conf.get('email_password', ''),
        use_ssl=security == 'ssl', use_tls=security == 'starttls', timeout=TIMEOUT,
    )


def sender(conf):
    address = conf.get('email_from') or conf.get('email_user') or 'noreply@oshsu.kg'
    return '%s <%s>' % (settings.SITE_NAME, address)


class SiteEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        conf = site_secrets.mail_settings()
        if conf is None:
            connection = get_connection(settings.OLYMP_FALLBACK_EMAIL_BACKEND, fail_silently=self.fail_silently)
            return connection.send_messages(email_messages)
        for message in email_messages:
            # A university mail server accepts a letter only from the signed-in mailbox.
            message.from_email = sender(conf)
            if not message.reply_to and settings.SITE_ADMIN_EMAIL:
                message.reply_to = [settings.SITE_ADMIN_EMAIL]
        return smtp_connection(conf, self.fail_silently).send_messages(email_messages)
