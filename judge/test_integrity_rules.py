"""Fair play rules before joining a watched contest: the window, the server check, the box and the plaque."""
from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import ContestParticipation
from judge.models.tests.util import create_contest, create_contest_participation, create_user

PASSWORD = 'rules-pass-123'


def login(client, username, **kwargs):
    user = create_user(username=username, **kwargs)
    user.set_password(PASSWORD)
    user.save()
    client.login(username=username, password=PASSWORD)
    return user


def running(key, **kwargs):
    now = timezone.now()
    kwargs.setdefault('is_visible', True)
    return create_contest(key=key, start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=2), **kwargs)


class JoinNeedsRulesTest(TestCase):
    def setUp(self):
        self.contest = running('fr_live')
        self.user = login(self.client, 'fr_user')

    def join(self, **data):
        return self.client.post(reverse('contest_join', args=(self.contest.key,)), data)

    def live(self):
        return ContestParticipation.objects.filter(contest=self.contest, user=self.user.profile,
                                                   virtual=ContestParticipation.LIVE)

    def test_join_without_the_tick_shows_the_rules_and_joins_nobody(self):
        response = self.join()
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'contest/rules.html')
        self.assertContains(response, 'name="rules_accepted"')
        self.assertContains(response, 'name="rules_form"')
        self.assertNotContains(response, 'class="cr-error"')
        self.assertFalse(self.live().exists())

    def test_rules_page_sent_without_the_tick_says_so(self):
        response = self.join(rules_form='1')
        self.assertContains(response, 'class="cr-error"')
        self.assertFalse(self.live().exists())

    def test_join_with_the_tick(self):
        response = self.join(rules_form='1', rules_accepted='1')
        self.assertRedirects(response, reverse('problem_list'), fetch_redirect_response=False)
        self.assertTrue(self.live().exists())
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.current_contest.contest_id, self.contest.id)

    def test_coming_back_to_own_participation_asks_nothing(self):
        create_contest_participation(contest=self.contest, user=self.user.profile,
                                     virtual=ContestParticipation.LIVE)
        response = self.join()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.live().count(), 1)

    def test_unwatched_contest_asks_nothing(self):
        self.contest.anticheat_enabled = False
        self.contest.save()
        self.assertEqual(self.join().status_code, 302)
        self.assertTrue(self.live().exists())

    def test_timer_line_only_for_a_personal_time_limit(self):
        self.assertNotContains(self.join(), 'class="cr-note"')
        self.contest.time_limit = timedelta(hours=3)
        self.contest.save()
        self.assertContains(self.join(), 'class="cr-note"')


class JoinRulesWithAccessCodeTest(TestCase):
    def test_access_code_then_rules_then_joined(self):
        contest = running('fr_code', access_code='open-sesame')
        user = login(self.client, 'fr_coder')
        url = reverse('contest_join', args=(contest.key,))

        response = self.client.post(url, {'access_code': 'open-sesame'})
        self.assertTemplateUsed(response, 'contest/rules.html')
        self.assertContains(response, 'name="access_code" value="open-sesame"')
        self.assertFalse(ContestParticipation.objects.filter(contest=contest, user=user.profile).exists())

        response = self.client.post(url, {'access_code': 'open-sesame', 'rules_form': '1', 'rules_accepted': '1'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(ContestParticipation.objects.filter(contest=contest, user=user.profile,
                                                            virtual=ContestParticipation.LIVE).exists())

    def test_wrong_code_never_reaches_the_rules(self):
        contest = running('fr_code2', access_code='open-sesame')
        login(self.client, 'fr_wrong')
        response = self.client.post(reverse('contest_join', args=(contest.key,)),
                                    {'access_code': 'nope', 'rules_form': '1', 'rules_accepted': '1'})
        self.assertTemplateUsed(response, 'contest/access_code.html')


class WhoIsAskedTest(TestCase):
    def test_organizer_who_can_edit_is_never_asked(self):
        contest = running('fr_admin')
        admin = login(self.client, 'fr_admin', is_superuser=True, is_staff=True)
        self.assertFalse(contest.asks_integrity_rules(admin))
        response = self.client.post(reverse('contest_join', args=(contest.key,)))
        self.assertEqual(response.status_code, 302)

    def test_ordinary_user_is_asked_only_while_the_contest_is_watched_and_not_over(self):
        user = create_user(username='fr_plain')
        self.assertTrue(running('fr_a').asks_integrity_rules(user))
        self.assertFalse(running('fr_b', anticheat_enabled=False).asks_integrity_rules(user))
        now = timezone.now()
        over = create_contest(key='fr_over', start_time=now - timedelta(hours=3), end_time=now - timedelta(hours=1))
        self.assertFalse(over.asks_integrity_rules(user))

    def test_virtual_join_after_the_end_asks_nothing(self):
        now = timezone.now()
        contest = create_contest(key='fr_virt', start_time=now - timedelta(hours=3), end_time=now - timedelta(hours=1),
                                 is_visible=True)
        login(self.client, 'fr_virtual')
        self.assertEqual(self.client.post(reverse('contest_join', args=(contest.key,))).status_code, 302)


class RulesOnPagesTest(TestCase):
    def test_contest_page_join_button_opens_the_window(self):
        contest = running('fr_page')
        login(self.client, 'fr_viewer')
        response = self.client.get(reverse('contest_view', args=(contest.key,)))
        self.assertContains(response, 'data-integrity-rules=""')
        self.assertContains(response, 'id="integrity-rules-template"')
        self.assertContains(response, 'contest-rules.js')
        self.assertContains(response, 'class="integrity-rules-box"')
        # The old "are you sure" question would come on top of the window.
        self.assertNotContains(response, 'contest-join first-join')

    def test_contest_page_after_joining_has_no_window(self):
        contest = running('fr_joined')
        user = login(self.client, 'fr_back')
        create_contest_participation(contest=contest, user=user.profile, virtual=ContestParticipation.LIVE)
        response = self.client.get(reverse('contest_view', args=(contest.key,)))
        self.assertNotContains(response, 'data-integrity-rules')
        self.assertNotContains(response, 'id="integrity-rules-template"')

    def test_unwatched_contest_page_has_neither_window_nor_rules(self):
        contest = running('fr_free', anticheat_enabled=False)
        login(self.client, 'fr_free_user')
        response = self.client.get(reverse('contest_view', args=(contest.key,)))
        self.assertNotContains(response, 'data-integrity-rules')
        self.assertNotContains(response, 'integrity-rules-box')
        self.assertContains(response, 'contest-join first-join')

    def test_guest_sees_the_rules_on_the_contest_page(self):
        contest = running('fr_guest')
        response = self.client.get(reverse('contest_view', args=(contest.key,)))
        self.assertContains(response, 'class="integrity-rules-box"')

    def test_contest_list_join_button_opens_the_window(self):
        running('fr_list')
        login(self.client, 'fr_lister')
        response = self.client.get(reverse('contest_list'))
        self.assertContains(response, 'data-integrity-rules=""')
        self.assertContains(response, 'id="integrity-rules-template"')
        self.assertNotContains(response, 'participate-button join-warning')

    def test_window_mentions_the_timer_for_a_personal_time_limit(self):
        running('fr_window', time_limit=timedelta(hours=3))
        login(self.client, 'fr_timer')
        response = self.client.get(reverse('contest_view', args=('fr_window',)))
        self.assertContains(response, 'data-integrity-rules="Your time starts when you join')


class PlaqueTest(TestCase):
    def in_contest(self, key, **kwargs):
        contest = running(key, **kwargs)
        user = login(self.client, key + '_user')
        participation = create_contest_participation(contest=contest, user=user.profile,
                                                     virtual=ContestParticipation.LIVE)
        user.profile.current_contest = participation
        user.profile.save()
        return self.client.get(reverse('problem_list'))

    def test_watched_contest_shows_the_plaque(self):
        response = self.in_contest('fr_watch')
        self.assertContains(response, 'class="contest-integrity-note"')

    def test_unwatched_contest_has_no_plaque(self):
        response = self.in_contest('fr_nowatch', anticheat_enabled=False)
        self.assertContains(response, 'id="contest-info"')
        self.assertNotContains(response, 'contest-integrity-note')


@override_settings(LANGUAGE_CODE='ru')
class RussianRulesTest(TestCase):
    def test_rules_page_in_russian(self):
        contest = running('fr_ru')
        login(self.client, 'fr_ru_user')
        response = self.client.post(reverse('contest_join', args=(contest.key,)), HTTP_ACCEPT_LANGUAGE='ru')
        for text in ('Перед началом: правила честной игры', 'на 30 секунд и дольше', 'Компилятор',
                     '40 и более символов', 'жюри может дисквалифицировать', 'Я прочитал(а) правила',
                     'Войти в соревнование', 'Не сейчас'):
            self.assertContains(response, text)

    def test_plaque_in_russian(self):
        contest = running('fr_ru2')
        user = login(self.client, 'fr_ru2_user')
        participation = create_contest_participation(contest=contest, user=user.profile,
                                                     virtual=ContestParticipation.LIVE)
        user.profile.current_contest = participation
        user.profile.save()
        response = self.client.get(reverse('problem_list'), HTTP_ACCEPT_LANGUAGE='ru')
        self.assertContains(response, 'Защита от списывания включена')


@override_settings(LANGUAGE_CODE='ky')
class KyrgyzRulesTest(TestCase):
    def test_rules_page_in_kyrgyz(self):
        contest = running('fr_ky')
        login(self.client, 'fr_ky_user')
        response = self.client.post(reverse('contest_join', args=(contest.key,)), HTTP_ACCEPT_LANGUAGE='ky')
        self.assertContains(response, 'чынчыл оюндун эрежелери')
        self.assertContains(response, 'Мелдешке кирүү')
