"""Training olympiads: the rules are shown and reminded, but nothing is recorded, the jury is not alerted and private
messages stay open. Every other olympiad keeps the full protection."""
import json
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import ContestCheatEvent, ContestParticipation, ContestTag, Notification
from judge.models.tests.util import create_contest, create_contest_participation, create_user
from judge.utils import messages as message_logic
from judge.utils.notifications import is_watching_jury

PASSWORD = 'training-pass-123'


def login(client, username, **kwargs):
    user = create_user(username=username, **kwargs)
    user.set_password(PASSWORD)
    user.save()
    client.login(username=username, password=PASSWORD)
    return user


def training(key, **kwargs):
    now = timezone.now()
    kwargs.setdefault('is_visible', True)
    kwargs.setdefault('anticheat_enabled', False)
    contest = create_contest(key=key, start_time=now - timedelta(days=1), end_time=now + timedelta(days=365),
                             time_limit=timedelta(hours=2), **kwargs)
    tag, _ = ContestTag.objects.get_or_create(name='training', defaults={'color': '#1d8a5c'})
    contest.tags.add(tag)
    return contest


class TrainingModelTest(TestCase):
    def test_training_reminds_but_never_watches(self):
        user = create_user(username='tr_model_user')
        for enabled in (False, True):
            contest = training('tr_model_%d' % enabled, anticheat_enabled=enabled)
            self.assertTrue(contest.is_training)
            self.assertFalse(contest.watches_integrity)
            self.assertTrue(contest.shows_integrity_rules)
            self.assertTrue(contest.asks_integrity_rules(user))

    def test_ordinary_olympiad_is_not_a_training(self):
        now = timezone.now()
        contest = create_contest(key='tr_real', start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=1))
        self.assertFalse(contest.is_training)
        self.assertTrue(contest.watches_integrity)


class TrainingParticipantTest(TestCase):
    def setUp(self):
        cache.clear()
        self.contest = training('tr_run')
        self.jury = create_user(username='tr_jury')
        self.contest.authors.add(self.jury.profile)
        self.user = login(self.client, 'tr_player')
        self.participation = create_contest_participation(contest=self.contest, user=self.user.profile,
                                                          virtual=ContestParticipation.LIVE)
        self.user.profile.current_contest = self.participation
        self.user.profile.save()

    def test_page_reminds_and_sends_nothing(self):
        response = self.client.get(reverse('problem_list'))
        self.assertContains(response, 'window.OLYMP_ANTICHEAT')
        self.assertContains(response, 'remind: true')
        self.assertContains(response, 'Training: reminders only, nothing is recorded')
        self.assertNotContains(response, 'Anti-cheating protection is on')

    def test_report_records_nothing_and_tells_nobody(self):
        response = self.client.post(reverse('contest_anticheat_report', args=('tr_run',)),
                                    json.dumps({'kind': 'hidden'}), content_type='application/json').json()
        self.assertFalse(response['tracking'])
        self.assertFalse(ContestCheatEvent.objects.exists())
        self.assertFalse(Notification.objects.filter(kind=Notification.VIOLATION).exists())

    def test_messages_stay_open(self):
        self.assertFalse(message_logic.is_locked(self.user.profile))
        self.assertEqual(self.client.get(reverse('message_inbox')).status_code, 200)

    def test_jury_of_a_training_is_not_polled_often(self):
        self.assertFalse(is_watching_jury(self.jury))


class TrainingRulesTest(TestCase):
    def test_join_asks_the_training_rules(self):
        contest = training('tr_join')
        login(self.client, 'tr_joiner')
        response = self.client.post(reverse('contest_join', args=(contest.key,)))
        self.assertTemplateUsed(response, 'contest/rules.html')
        self.assertContains(response, 'This is a training: nothing is recorded')
        self.assertNotContains(response, 'it is recorded and shown to the jury')

    def test_contest_page_has_the_training_window_and_rules(self):
        contest = training('tr_page')
        login(self.client, 'tr_viewer')
        response = self.client.get(reverse('contest_view', args=(contest.key,)))
        self.assertContains(response, 'data-integrity-rules=')
        self.assertContains(response, 'id="integrity-rules-template"')
        self.assertContains(response, 'class="integrity-rules-box"')
        self.assertContains(response, 'This is a training: nothing is recorded')
        self.assertNotContains(response, 'it is recorded and shown to the jury')

    def test_contest_list_has_both_windows(self):
        training('tr_list')
        now = timezone.now()
        create_contest(key='tr_list_real', start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=1),
                       is_visible=True)
        login(self.client, 'tr_lister')
        response = self.client.get(reverse('contest_list'))
        self.assertContains(response, 'id="integrity-rules-template"')
        self.assertContains(response, 'id="integrity-rules-template-training"')
        self.assertContains(response, 'data-integrity-template="integrity-rules-template-training"', count=1)

    def test_real_olympiad_rules_say_messages_are_closed(self):
        now = timezone.now()
        contest = create_contest(key='tr_real_rules', start_time=now - timedelta(hours=1),
                                 end_time=now + timedelta(hours=1), is_visible=True)
        response = self.client.get(reverse('contest_view', args=(contest.key,)))
        self.assertContains(response, 'Private messages are closed until the end of your round.')


@override_settings(LANGUAGE_CODE='ru')
class TrainingRussianTest(TestCase):
    def test_training_rules_in_russian(self):
        contest = training('tr_ru')
        login(self.client, 'tr_ru_user')
        response = self.client.post(reverse('contest_join', args=(contest.key,)), HTTP_ACCEPT_LANGUAGE='ru')
        self.assertContains(response, 'Это тренировка')
        self.assertContains(response, 'напоминание')
