from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from judge.models import ContestParticipation
from judge.models.tests.util import create_contest, create_contest_participation, create_user
from judge.views.contests import big_timer


# The site speaks Russian; the test settings default to English.
@override_settings(LANGUAGE_CODE='ru')
class BigTimerRuleTest(TestCase):
    def setUp(self):
        self.now = timezone.now()
        translation.activate('ru')
        self.addCleanup(translation.deactivate)

    def contest(self, key, start, end):
        return create_contest(key=key, start_time=self.now + start, end_time=self.now + end, is_visible=True)

    def test_running_olympiad_shows_time_to_the_end(self):
        contest = self.contest('bt_run', -timedelta(hours=1), timedelta(hours=2))
        left, label = big_timer(contest, None, self.now)
        self.assertEqual(left, timedelta(hours=2))
        self.assertEqual(label, 'До конца соревнования')

    def test_nothing_before_the_start_or_after_the_end(self):
        self.assertIsNone(big_timer(self.contest('bt_soon', timedelta(hours=1), timedelta(hours=4)), None, self.now))
        self.assertIsNone(big_timer(self.contest('bt_over', -timedelta(hours=4), -timedelta(hours=1)), None, self.now))

    def test_a_long_training_shows_nothing_to_a_visitor(self):
        contest = self.contest('bt_train', -timedelta(days=10), timedelta(days=1800))
        self.assertIsNone(big_timer(contest, None, self.now))

    def test_participant_sees_own_time(self):
        contest = self.contest('bt_window', -timedelta(days=10), timedelta(days=1800))
        contest.time_limit = timedelta(hours=3)
        contest.save()
        part = create_contest_participation(contest=contest, user='bt_user', virtual=ContestParticipation.LIVE,
                                            real_start=self.now - timedelta(hours=1))
        part.contest = contest
        left, label = big_timer(contest, part, self.now)
        self.assertAlmostEqual(left.total_seconds(), timedelta(hours=2).total_seconds(), delta=2)
        self.assertEqual(label, 'Ваше время')

    def test_nothing_when_own_time_is_up(self):
        contest = self.contest('bt_up', -timedelta(hours=2), timedelta(hours=2))
        contest.time_limit = timedelta(hours=1)
        contest.save()
        part = create_contest_participation(contest=contest, user='bt_late', virtual=ContestParticipation.LIVE,
                                            real_start=self.now - timedelta(hours=1, minutes=30))
        self.assertIsNone(big_timer(contest, part, self.now))


@override_settings(LANGUAGE_CODE='ru')
class BigTimerPageTest(TestCase):
    def test_page_of_a_running_olympiad_has_the_timer(self):
        now = timezone.now()
        create_contest(key='bt_page', start_time=now - timedelta(minutes=30), end_time=now + timedelta(hours=2),
                       is_visible=True)
        response = self.client.get(reverse('contest_view', args=('bt_page',)), HTTP_ACCEPT_LANGUAGE='ru')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="big-timer"')
        self.assertContains(response, 'До конца соревнования')

    def test_page_of_a_finished_olympiad_has_no_timer(self):
        now = timezone.now()
        create_contest(key='bt_done', start_time=now - timedelta(hours=5), end_time=now - timedelta(hours=1),
                       is_visible=True)
        response = self.client.get(reverse('contest_view', args=('bt_done',)))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'class="big-timer"')

    def test_joined_user_sees_own_time(self):
        now = timezone.now()
        contest = create_contest(key='bt_mine', start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=3),
                                 is_visible=True)
        user = create_user(username='bt_me', password='pw')
        create_contest_participation(contest=contest, user=user.profile, virtual=ContestParticipation.LIVE,
                                     real_start=now - timedelta(minutes=10))
        self.client.force_login(user)
        response = self.client.get(reverse('contest_view', args=('bt_mine',)), HTTP_ACCEPT_LANGUAGE='ru')
        self.assertContains(response, 'Ваше время')

    def test_training_page_says_it_is_always_open(self):
        now = timezone.now()
        create_contest(key='bt_always', start_time=now - timedelta(days=3), end_time=now + timedelta(days=1800),
                       time_limit=timedelta(hours=2), is_visible=True)
        response = self.client.get(reverse('contest_view', args=('bt_always',)), HTTP_ACCEPT_LANGUAGE='ru')
        self.assertContains(response, 'Открыта всегда')
        self.assertNotContains(response, 'class="big-timer"')
        self.assertNotContains(response, 'Contest ends in')
        self.assertNotContains(response, 'id="time"')

    def test_short_olympiad_still_counts_down(self):
        now = timezone.now()
        create_contest(key='bt_short', start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=2),
                       is_visible=True)
        response = self.client.get(reverse('contest_view', args=('bt_short',)), HTTP_ACCEPT_LANGUAGE='ru')
        self.assertNotContains(response, 'Открыта всегда')
