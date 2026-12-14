"""Requests for the teacher status: who may ask, the decision and the news for the applicant."""
import logging
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone, translation

from judge.models import IMPLICIT_RIGHTS, Profile, TEACHER_RIGHTS, TeacherRequest
from judge.utils.mail import send_mail

logger = logging.getLogger('judge.teacher_request')

RIGHT_KEYS = tuple(key for key, label in TEACHER_RIGHTS)
FIELDS = ('last_name', 'first_name', 'middle_name', 'phone', 'workplace', 'position', 'comment')
REQUIRED = ('last_name', 'first_name', 'phone', 'workplace', 'position')
NEWS_KEY = 'teacher-request-news:%d'
SHOW_APPROVED_FOR = timedelta(days=14)
NEWS_TTL = 29 * 24 * 3600  # memcached reads more than 30 days as a date


class RequestError(Exception):
    pass


def pending_request(profile):
    return TeacherRequest.objects.filter(user=profile, status=TeacherRequest.PENDING).first()


def latest_request(profile):
    return TeacherRequest.objects.filter(user=profile).first()


def request_to_show(profile):
    """The request whose state the profile shows: waiting, rejected, or approved in the last two weeks."""
    row = latest_request(profile)
    if row is None or row.status != TeacherRequest.APPROVED or row.decided is None:
        return row
    return row if timezone.now() - row.decided <= SHOW_APPROVED_FOR else None


def can_ask(profile):
    """Not a teacher yet and nothing waiting for a decision."""
    return not profile.is_teacher and not profile.mute and pending_request(profile) is None


def initial_values(profile):
    """The form starts from the last request, or from the account and questionnaire."""
    last = latest_request(profile)
    if last is not None:
        values = {name: getattr(last, name) for name in FIELDS}
        values['comment'] = ''
        return values
    user = profile.user
    return {'last_name': user.last_name, 'first_name': user.first_name, 'middle_name': '',
            'phone': profile.phone or profile.whatsapp, 'workplace': profile.institution,
            'position': '', 'comment': ''}


def clean(data):
    values = {}
    for name in FIELDS:
        raw = str(data.get(name, ''))
        value = raw.strip() if name == 'comment' else ' '.join(raw.split())
        values[name] = value[:TeacherRequest._meta.get_field(name).max_length]
    missing = [name for name in REQUIRED if not values[name]]
    if missing:
        raise RequestError(missing)
    return values


def submit(profile, data):
    values = clean(data)
    with transaction.atomic():
        Profile.objects.select_for_update().filter(id=profile.id).first()
        if not can_ask(Profile.objects.get(id=profile.id)):
            raise RequestError(['state'])
        row = TeacherRequest.objects.create(user=profile, **values)
        transaction.on_commit(lambda: tell_admins(row))
        return row


def tell_admins(row):
    """Administrators who decide on teacher requests see the new one under the bell."""
    from django.urls import reverse
    from judge.models import Notification
    from judge.utils.notifications import admins_with, notify
    notify(admins_with('judge.change_teacherrequest'), Notification.TEACHER_REQUEST,
           {'name': row.full_name, 'user': row.user.user.username},
           url=reverse('admin:judge_teacherrequest_change', args=[row.id]))


def approve(request_row, admin_profile, rights, link=''):
    rights = [key for key in RIGHT_KEYS if key in rights]
    with transaction.atomic():
        row = TeacherRequest.objects.select_for_update().get(id=request_row.id)
        if row.status != TeacherRequest.PENDING:
            raise RequestError(['state'])
        row.status, row.rights, row.reason = TeacherRequest.APPROVED, rights, ''
        row.decided, row.decided_by = timezone.now(), admin_profile
        row.save()
        # Every ordinary right is stored as None, so rights added to the site later reach this teacher too.
        Profile.objects.filter(id=row.user_id).update(
            is_teacher=True, teacher_rights=None if rights == list(IMPLICIT_RIGHTS) else rights)
    notify(row, link)
    return row


def reject(request_row, admin_profile, reason, link=''):
    with transaction.atomic():
        row = TeacherRequest.objects.select_for_update().get(id=request_row.id)
        if row.status != TeacherRequest.PENDING:
            raise RequestError(['state'])
        row.status, row.rights = TeacherRequest.REJECTED, []
        row.reason = ' '.join(str(reason or '').split())[:500]
        row.decided, row.decided_by = timezone.now(), admin_profile
        row.save()
    notify(row, link)
    return row


def news(profile):
    """The decision the applicant has not looked at yet, for the banner on every page."""
    if profile is None:
        return None
    return cache.get(NEWS_KEY % profile.id)


def clear_news(profile):
    cache.delete(NEWS_KEY % profile.id)


def notify(row, link=''):
    """`link` is the full address of the applicant's profile for the letter."""
    cache.set(NEWS_KEY % row.user_id, row.status, NEWS_TTL)
    from django.urls import reverse
    from judge.models import Notification
    from judge.utils.notifications import notify as send_notification
    send_notification([row.user_id], Notification.TEACHER_DECISION, {'status': row.status, 'reason': row.reason},
                      url=reverse('user_page', args=[row.user.user.username]))
    user = row.user.user
    if not user.email:
        return
    try:
        with translation.override(settings.LANGUAGE_CODE):
            send_mail({'row': row, 'user': user, 'site_name': settings.SITE_NAME,
                       'url': link,
                       'rights': [label for key, label in TEACHER_RIGHTS if key in row.rights]},
                      to_email=user.email, subject_template_name='teacher_request/mail_subject.txt',
                      email_template_name='teacher_request/mail.txt')
    except Exception:  # the decision stands; the applicant still sees it on the site
        logger.exception('Could not mail the teacher request decision %d', row.id)
