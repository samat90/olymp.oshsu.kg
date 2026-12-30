"""The activity log: who among teachers, superusers and developers created, changed or deleted what, and when.

ActivityMiddleware remembers the request; the model signals below write a row for the tracked models when the
person acting is above an ordinary user. Background work (threads, commands) has no request and writes nothing.
Developers opening another person's private messages or files are written as «view», the first opening of the
admin in a session as «admin».
"""
import contextvars
import logging

from django.apps import apps
from django.conf import settings
from django.db.models.signals import post_delete, post_save, pre_save

from judge.utils import roles

logger = logging.getLogger('judge.activity')

_request = contextvars.ContextVar('activity_request', default=None)

TRACKED = (
    'auth.User', 'auth.Group', 'flatpages.FlatPage',
    'judge.Profile', 'judge.Organization', 'judge.Class', 'judge.TeacherRequest',
    'judge.Contest', 'judge.ContestTag', 'judge.Problem', 'judge.ProblemGroup', 'judge.ProblemType', 'judge.Solution',
    'judge.Language', 'judge.Judge', 'judge.License',
    'judge.Course', 'judge.CourseLesson', 'judge.CourseBlock', 'judge.CourseMaterial', 'judge.CourseQuestion',
    'judge.CourseEnrollment', 'judge.CourseWork', 'judge.CourseMark',
    'judge.Exam', 'judge.ExamTemplate', 'judge.ExamAnswer', 'judge.ExamDecision', 'judge.ExamAppeal',
    'judge.Quiz', 'judge.DailyProblem', 'judge.StudyGroup', 'judge.Homework', 'judge.TeacherProblem',
    'judge.BlogPost', 'judge.Comment', 'judge.NavigationBar', 'judge.SiteTheme', 'judge.MiscConfig',
    'judge.AIKey', 'judge.AICheckAllowance',
)
# Counters and marks of visits change on their own; a save that changes nothing else is not an action.
NOISE = {'last_access', 'ip', 'points', 'performance_points', 'problem_count', 'rating', 'last_login', 'updated',
         'modified', 'date_modified', 'heartbeat', 'current_contest', 'user_count', 'ac_rate', 'used_today', 'day',
         'last_error', 'blocked_until', 'tour_version'}
SECRET = {'key', 'password', 'api_token', 'auth_key', 'totp_key', 'scratch_codes'}


class ActivityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _request.set(request)
        try:
            log_admin_entry(request)
            return self.get_response(request)
        finally:
            _request.reset(token)


ADMIN_SESSION_KEY = 'activity_admin_entered'


def log_admin_entry(request):
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated or not (user.is_staff or user.is_superuser):
        return
    if not request.path.startswith('/%s/' % settings.ADMIN_URL_PREFIX.strip('/')):
        return
    session = getattr(request, 'session', None)
    if session is None or session.get(ADMIN_SESSION_KEY) == user.pk:
        return
    session[ADMIN_SESSION_KEY] = user.pk
    write(request, roles.level(user), 'admin', 'Admin', '', request.path)


def current_request():
    return _request.get()


def actor():
    request = _request.get()
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return None, None
    level = roles.level(user)
    if level == roles.USER:
        return None, None
    return request, level


def write(request, level, action, model, object_id='', text='', fields=()):
    from judge.models import ActivityLog
    user = request.user
    try:
        ActivityLog.objects.create(
            user=user, username=user.username, level=level, action=action, model=model[:60],
            object_id=str(object_id or '')[:40], object_repr=str(text or '')[:200],
            fields=', '.join(fields)[:400], path=request.path[:200], ip=request.META.get('REMOTE_ADDR') or None)
    except Exception:
        logger.exception('activity log not written')


def log_enter(sender=None, impersonator=None, impersonating=None, request=None, **kwargs):
    """A developer signed in as somebody else (django-impersonate's session_begin)."""
    if request is not None and impersonator is not None and impersonating is not None:
        write(request, roles.level(impersonator), 'enter', 'User', impersonating.pk, impersonating.username)


def log_view(request, model, object_id='', text=''):
    """A developer opened somebody's private messages or files."""
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated:
        write(request, roles.level(user), 'view', model, object_id, text)


def concrete_fields(instance):
    return [f for f in instance._meta.concrete_fields if not f.primary_key]


def snapshot(sender, instance, raw=False, update_fields=None, **kwargs):
    if raw or instance.pk is None or actor()[0] is None:
        return
    try:
        old = sender._default_manager.filter(pk=instance.pk).first()
    except Exception:
        old = None
    if old is None:
        return
    instance._activity_before = {f.attname: getattr(old, f.attname) for f in concrete_fields(old)}


def saved(sender, instance, created, raw=False, update_fields=None, **kwargs):
    request, level = actor()
    if raw or request is None:
        return
    if created:
        write(request, level, 'create', sender.__name__, instance.pk, instance)
        return
    before = getattr(instance, '_activity_before', None)
    instance.__dict__.pop('_activity_before', None)
    changed = []
    if before is not None:
        for field in concrete_fields(instance):
            if field.attname in before and before[field.attname] != getattr(instance, field.attname):
                changed.append(field.name)
    meaningful = [name for name in changed if name not in NOISE]
    if before is not None and not meaningful:
        return
    write(request, level, 'update', sender.__name__, instance.pk, instance,
          [name if name not in SECRET else name + ' (***)' for name in meaningful])


def deleted(sender, instance, **kwargs):
    request, level = actor()
    if request is None:
        return
    write(request, level, 'delete', sender.__name__, instance.pk, instance)


def connect():
    from impersonate.signals import session_begin
    session_begin.connect(log_enter, dispatch_uid='activity:impersonate')
    for name in TRACKED:
        try:
            model = apps.get_model(name)
        except LookupError:
            continue
        uid = 'activity:%s' % name
        pre_save.connect(snapshot, sender=model, dispatch_uid=uid)
        post_save.connect(saved, sender=model, dispatch_uid=uid)
        post_delete.connect(deleted, sender=model, dispatch_uid=uid)
