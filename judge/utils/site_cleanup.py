"""The nightly clean-up of what only piles up: expired sign-ins, old read notifications, day counters of AI use
nobody looks at any more, quiz lobbies nobody joined, tests of problem imports left halfway."""
from importlib import import_module

from django.conf import settings
from django.db.models import Count
from django.utils import timezone

from judge.models import AICheckUsage, AIUsage, GameSession, Notification

NOTIFICATION_DAYS = 180     # read notifications; unread ones stay until read
AI_DAYS = 400               # AI day counters: a year back is enough for the admin lists
LOBBY_DAYS = 2              # a game opened and never joined


def cleanup(now=None):
    now = now or timezone.now()
    engine = import_module(settings.SESSION_ENGINE)
    before = _sessions()
    engine.SessionStore.clear_expired()
    sessions = max(0, before - _sessions())
    notes = Notification.objects.filter(is_read=True,
                                        created__lt=now - timezone.timedelta(days=NOTIFICATION_DAYS)).delete()[0]
    day = (now - timezone.timedelta(days=AI_DAYS)).date()
    ai = AIUsage.objects.filter(day__lt=day).delete()[0] + AICheckUsage.objects.filter(day__lt=day).delete()[0]
    lobbies = (GameSession.objects.filter(status=GameSession.LOBBY,
                                          created__lt=now - timezone.timedelta(days=LOBBY_DAYS))
               .annotate(n=Count('players')).filter(n=0))
    lobbies = GameSession.objects.filter(id__in=list(lobbies.values_list('id', flat=True))).delete()[0]
    from judge.views import problem_import
    imports = problem_import._purge_old(now.timestamp())
    return {'sessions': sessions, 'notifications': notes, 'ai_days': ai, 'lobbies': lobbies, 'imports': imports}


def _sessions():
    from django.contrib.sessions.models import Session
    return Session.objects.count()
