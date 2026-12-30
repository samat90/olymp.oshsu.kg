"""The site tour (judge/utils/tour.py, resources/tour.js): who gets it, on which pages, which steps, marking it seen."""
import json
import re
from unittest import mock

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from judge.models import HostingConfig, MiscConfig, Profile
from judge.models.tests.util import create_user
from judge.utils import tour
from judge.utils.hosting import config as hosting_config


def tour_data(page):
    """The OLYMP_TOUR object a page carries, or None."""
    found = re.search(r'window\.OLYMP_TOUR = (\{.*?\});</script>', page.content.decode())
    return json.loads(found.group(1)) if found else None


def keys(page):
    return [step['key'] for step in tour_data(page)['steps']]


@override_settings(LANGUAGE_CODE='ru')
@mock.patch.object(tour, 'AUTO', True)
class TourTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='tourstudent')
        self.client = Client()
        self.client.force_login(self.user)

    def test_everybody_once(self):
        page = self.client.get(reverse('home'))
        data = tour_data(page)
        self.assertIsNotNone(data)
        self.assertFalse(data['guest'])
        self.assertEqual(data['version'], tour.VERSION)
        self.assertContains(page, 'tour.js')
        self.assertContains(page, 'tour.css')
        # Other ordinary pages offer it too: someone who never opens the home page still sees it.
        self.assertIsNotNone(tour_data(self.client.get(reverse('problem_list'))))

        done = self.client.post(data['done'])
        self.assertEqual(done.status_code, 204)
        self.assertEqual(Profile.objects.get(user=self.user).tour_version, tour.VERSION)
        page = self.client.get(reverse('home'))
        self.assertIsNone(tour_data(page))
        self.assertNotContains(page, 'tour.js')

    def test_a_new_version_shows_it_again(self):
        Profile.objects.filter(user=self.user).update(tour_version=tour.VERSION - 1)
        self.assertIsNotNone(tour_data(self.client.get(reverse('home'))))

    def test_forced_with_a_parameter(self):
        Profile.objects.filter(user=self.user).update(tour_version=tour.VERSION)
        data = tour_data(self.client.get(reverse('home') + '?tour=1'))
        self.assertTrue(data['force'])

    def test_quiet_pages(self):
        for path in (reverse('workspace'), reverse('games'), '/accounts/password/change/'):
            page = self.client.get(path)
            if page.status_code == 200:
                self.assertIsNone(tour_data(page), path)

    def test_done_only_by_post(self):
        self.assertEqual(self.client.get(reverse('site_tour_done')).status_code, 405)
        self.assertEqual(Profile.objects.get(user=self.user).tour_version, 0)

    def test_done_checks_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(reverse('site_tour_done')).status_code, 403)
        data = tour_data(client.get(reverse('home')))
        page = client.post(data['done'], HTTP_X_CSRFTOKEN=data['csrf'])
        self.assertEqual(page.status_code, 204)
        self.assertEqual(Profile.objects.get(user=self.user).tour_version, tour.VERSION)

    def test_steps(self):
        hosting_config.get_config()
        HostingConfig.objects.filter(pk=1).update(enabled=True)
        hosting_config.forget()
        data = tour_data(self.client.get(reverse('home')))
        self.assertEqual([s['key'] for s in data['steps']],
                         ['problems', 'contests', 'compiler', 'typing', 'quiz', 'courses', 'games', 'projects'])
        for step in data['steps']:
            self.assertTrue(step['wide'] and step['phone'] and step['text'], step['key'])
        # Forms are not for everybody: the tour does not mention them.
        page = json.dumps(data, ensure_ascii=False)
        self.assertNotIn('/forms/', page)
        self.assertNotIn('Форм', page)
        self.assertEqual(data['labels']['skip'], 'Пропустить')
        self.assertEqual(data['labels']['next'], 'Далее')

    def test_projects_step_only_while_the_section_is_on(self):
        hosting_config.get_config()
        HostingConfig.objects.filter(pk=1).update(enabled=False)
        hosting_config.forget()
        self.assertNotIn('projects', keys(self.client.get(reverse('home'))))

    def test_games_step_only_while_games_are_open(self):
        MiscConfig.objects.create(key='games_disabled', value='Закрыто')
        cache.clear()
        self.assertNotIn('games', keys(self.client.get(reverse('home'))))

    def test_no_markup_breaks_out_of_the_script(self):
        page = self.client.get(reverse('home')).content.decode()
        script = re.search(r'window\.OLYMP_TOUR = (.*?);</script>', page).group(1)
        self.assertNotIn('<', script)

    def test_three_languages(self):
        for language, skip, text in (('ru', 'Пропустить', 'Пишите и запускайте код прямо в браузере.'),
                                     ('ky', 'Өткөрүп жиберүү', 'Кодду түз эле браузерде жазып, иштетиңиз.'),
                                     ('en', 'Skip', 'Write and run code right in the browser.')):
            with override_settings(LANGUAGE_CODE=language):
                self.client.cookies['django_language'] = language
                data = tour_data(self.client.get(reverse('home'), HTTP_ACCEPT_LANGUAGE=language))
                self.assertEqual(data['labels']['skip'], skip, language)
                self.assertIn(text, [s['text'] for s in data['steps']], language)


@override_settings(LANGUAGE_CODE='ru')
class CheckBeforeEverybodyTest(TestCase):
    @mock.patch.object(tour, 'AUTO', False)
    def test_only_when_asked(self):
        user = create_user(username='tourchecker')
        client = Client()
        client.force_login(user)
        self.assertIsNone(tour_data(client.get(reverse('home'))))
        self.assertIsNone(tour_data(Client().get(reverse('home'))))
        self.assertTrue(tour_data(client.get(reverse('home') + '?tour=1'))['force'])


@override_settings(LANGUAGE_CODE='ru')
@mock.patch.object(tour, 'AUTO', True)
class GuestTourTest(TestCase):
    def test_guests_get_it_without_projects(self):
        cache.clear()
        data = tour_data(Client().get(reverse('home')))
        self.assertTrue(data['guest'])
        self.assertNotIn('projects', [s['key'] for s in data['steps']])

    def test_done_by_a_guest_changes_nothing(self):
        self.assertEqual(Client().post(reverse('site_tour_done')).status_code, 204)
