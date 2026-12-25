"""The nightly clean-up removes only what piles up and nobody needs, and keeps everything else."""
import os
import time

from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from judge.models import AICheckUsage, AIUsage, GameSession, Notification, Quiz, QuizPlayer
from judge.models.tests.util import create_user
from judge.utils import site_cleanup
from judge.views import problem_import


class SiteCleanupTest(TestCase):
    def setUp(self):
        self.profile = create_user(username='cleanup').profile
        self.now = timezone.now()

    def age(self, model, ids, days, field='created'):
        model.objects.filter(id__in=ids).update(**{field: self.now - timezone.timedelta(days=days)})

    def test_old_things_go_and_the_rest_stays(self):
        # Sign-ins: one expired, one alive.
        old, live = SessionStore(), SessionStore()
        old.create()
        live.create()
        Session.objects.filter(session_key=old.session_key).update(expire_date=self.now - timezone.timedelta(days=1))
        # Notifications: old read goes; old unread and recent read stay.
        make = lambda read: Notification.objects.create(recipient=self.profile, kind=Notification.COURSE, is_read=read)
        gone, unread, recent = make(True), make(False), make(True)
        self.age(Notification, [gone.id, unread.id], site_cleanup.NOTIFICATION_DAYS + 1)
        # AI day counters.
        today = self.now.date()
        AIUsage.objects.create(profile=self.profile, day=today, count=1)
        AIUsage.objects.create(profile=self.profile, day=today - timezone.timedelta(days=site_cleanup.AI_DAYS + 1))
        AICheckUsage.objects.create(profile=self.profile, day=today - timezone.timedelta(days=site_cleanup.AI_DAYS + 1))
        # Games: an empty old lobby goes; a lobby with a player, a finished game and a fresh lobby stay.
        quiz = Quiz.objects.create(author=self.profile, title='Q', key='cleanupquiz')
        empty = GameSession.objects.create(quiz=quiz, pin='100001')
        joined = GameSession.objects.create(quiz=quiz, pin='100002')
        QuizPlayer.objects.create(game=joined, nickname='n')
        done = GameSession.objects.create(quiz=quiz, pin='100003', status=GameSession.FINISHED)
        fresh = GameSession.objects.create(quiz=quiz, pin='100004')
        self.age(GameSession, [empty.id, joined.id, done.id], site_cleanup.LOBBY_DAYS + 1)
        # Tests of an import left at its second step.
        os.makedirs(problem_import.TMP_DIR, exist_ok=True)
        stale = os.path.join(problem_import.TMP_DIR, 'a' * 32)
        kept = os.path.join(problem_import.TMP_DIR, 'b' * 32)
        for path in (stale, kept):
            with open(path, 'wb') as f:
                f.write(b'zip')
        past = time.time() - (problem_import.TMP_HOURS + 1) * 3600
        os.utime(stale, (past, past))

        result = site_cleanup.cleanup(self.now)

        self.assertEqual(result, {'sessions': 1, 'notifications': 1, 'ai_days': 2, 'lobbies': 1,
                                  'imports': result['imports']})
        self.assertGreaterEqual(result['imports'], 1)
        self.assertTrue(Session.objects.filter(session_key=live.session_key).exists())
        self.assertEqual(set(Notification.objects.values_list('id', flat=True)), {unread.id, recent.id})
        self.assertEqual(list(AIUsage.objects.values_list('day', flat=True)), [today])
        self.assertFalse(AICheckUsage.objects.exists())
        self.assertEqual(set(GameSession.objects.values_list('id', flat=True)), {joined.id, done.id, fresh.id})
        self.assertFalse(os.path.exists(stale))
        self.assertTrue(os.path.exists(kept))
        os.remove(kept)

    def test_command_runs(self):
        call_command('site_cleanup', stdout=open(os.devnull, 'w'))
