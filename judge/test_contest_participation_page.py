"""The ranking's school column and the participation tab of an olympiad."""
from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import ContestParticipation, Organization
from judge.models.tests.util import create_contest, create_contest_participation, create_user

PASSWORD = 'participation-pass-1'


def login(client, username, **kwargs):
    user = create_user(username=username, **kwargs)
    user.set_password(PASSWORD)
    user.save()
    client.login(username=username, password=PASSWORD)
    return user


class SchoolColumnTest(TestCase):
    def setUp(self):
        now = timezone.now()
        self.contest = create_contest(key='pp_school', is_visible=True,
                                      start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=2))
        self.viewer = login(self.client, 'pp_viewer')

    def ranking(self):
        return self.client.get(reverse('contest_ranking', args=(self.contest.key,)))

    def test_picked_school_is_shown(self):
        school = Organization.objects.create(name='Школа-гимназия №5 г. Ош', slug='gim5', short_name='',
                                             kind='school', about='')
        group = Organization.objects.create(name='Кружок', slug='krujok', short_name='Кружок', about='')
        student = create_user(username='pp_student').profile
        student.organizations.add(group, school)
        create_contest_participation(contest=self.contest, user=student)
        response = self.ranking()
        self.assertContains(response, 'Школа-гимназия №5 г. Ош')
        self.assertNotContains(response, '>Кружок<')

    def test_typed_school_is_shown_when_education_is_public(self):
        student = create_user(username='pp_typed').profile
        student.institution = 'Лицей Келечек'
        student.save()
        create_contest_participation(contest=self.contest, user=student)
        self.assertContains(self.ranking(), 'Лицей Келечек')

        student.privacy = {'education': False}
        student.save()
        from django.core.cache import cache
        cache.clear()
        self.assertNotContains(self.ranking(), 'Лицей Келечек')

    def test_checkbox_names_schools(self):
        response = self.ranking()
        self.assertContains(response, 'Show schools and universities')
        self.assertNotContains(response, 'Show organizations')

    # Built while the site language is Russian, the Russian catalog gets no English fallback; built under the
    # English test setting it would keep one and later tests would read English where they expect Russian.
    @override_settings(LANGUAGE_CODE='ru')
    def test_russian_wording(self):
        from django.utils import translation
        with translation.override('ru', deactivate=True):
            self.assertEqual(translation.gettext('Show schools and universities'), 'Показать школы и вузы')
            self.assertEqual(translation.gettext('My participation'), 'Моё участие')


class ParticipationTabTest(TestCase):
    def setUp(self):
        now = timezone.now()
        self.contest = create_contest(key='pp_tab', is_visible=True,
                                      start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=2))
        self.user = login(self.client, 'pp_user')

    def page(self, username=None):
        if username:
            return self.client.get(reverse('contest_participation', args=(self.contest.key, username)))
        return self.client.get(reverse('contest_participation_own', args=(self.contest.key,)))

    def test_tab_hidden_from_someone_who_did_not_take_part(self):
        response = self.client.get(reverse('contest_view', args=(self.contest.key,)))
        self.assertNotContains(response, reverse('contest_participation_own', args=(self.contest.key,)))

    def test_tab_shown_to_a_participant(self):
        create_contest_participation(contest=self.contest, user=self.user.profile)
        response = self.client.get(reverse('contest_view', args=(self.contest.key,)))
        self.assertContains(response, reverse('contest_participation_own', args=(self.contest.key,)))

    def test_empty_participation_says_so(self):
        response = self.page()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="participation-empty"')
        self.assertNotContains(response, 'id="ranking-table"')

    def test_participation_rows_are_named(self):
        profile = self.user.profile
        ContestParticipation.objects.create(contest=self.contest, user=profile, virtual=ContestParticipation.LIVE)
        ContestParticipation.objects.create(contest=self.contest, user=profile, virtual=1)
        response = self.page()
        self.assertContains(response, 'id="ranking-table"')
        self.assertContains(response, 'pp_user')
        self.assertContains(response, 'In the olympiad')
        self.assertContains(response, 'Virtual, attempt 1')
        self.assertNotContains(response, 'class="participation-empty"')

    def test_other_users_empty_participation(self):
        create_user(username='pp_other')
        response = self.page('pp_other')
        self.assertContains(response, 'This user has not taken part in this olympiad.')

    def test_has_participation_ignores_spectating(self):
        profile = self.user.profile
        self.assertFalse(self.contest.has_participation(profile))
        ContestParticipation.objects.create(contest=self.contest, user=profile, virtual=ContestParticipation.SPECTATE)
        self.assertFalse(self.contest.has_participation(profile))
        ContestParticipation.objects.create(contest=self.contest, user=profile, virtual=ContestParticipation.LIVE)
        self.assertTrue(self.contest.has_participation(profile))
