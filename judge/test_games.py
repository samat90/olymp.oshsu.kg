"""The "Games" section: pages, saved progress, workshop projects, gallery moderation and achievements."""
import json

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from judge.models import MiscConfig, NavigationBar, PyLandProgress, PyLandProject, UserAchievement
from judge.models.tests.util import create_user
from judge.utils import achievements, pyland


@override_settings(LANGUAGE_CODE='ru')
class GameTests(TestCase):
    def setUp(self):
        cache.clear()
        self.author = create_user(username='author')
        self.other = create_user(username='other')
        self.teacher = create_user(username='teach')
        self.teacher.profile.is_teacher = True
        self.teacher.profile.save(update_fields=['is_teacher'])

    def client_of(self, user=None):
        client = Client()
        if user:
            client.force_login(user)
        return client

    def post(self, client, url, data):
        cache.clear()
        return client.post(url, json.dumps(data), content_type='application/json')

    def make_project(self, **fields):
        defaults = {'author': self.author.profile, 'title': 'Мой рисунок', 'code': 'move()\n', 'is_public': True}
        return PyLandProject.objects.create(**dict(defaults, **fields))

    def save(self, client, **fields):
        data = {'key': '', 'title': 'Дом', 'code': 'move(2)\n', 'hero': 'camel', 'background': 'space',
                'public': False}
        return self.post(client, reverse('pyland_save'), dict(data, **fields))

    # ---------- levels ----------
    def test_levels_are_complete(self):
        self.assertEqual(len(pyland.WORLDS), 7)
        for world in pyland.WORLDS:
            self.assertEqual(len(pyland.levels_of(world['number'])), 10)
        self.assertEqual(len(pyland.BY_ID), 70)
        self.assertEqual(pyland.next_id('1-10'), '2-1')
        self.assertEqual(pyland.next_id('6-10'), '7-1')
        self.assertIsNone(pyland.next_id('7-10'))

    def test_pages_open_for_guests(self):
        client = self.client_of()
        for name, args in (('games', ()), ('pyland', ()), ('pyland_workshop', ()), ('pyland_gallery', ()),
                           ('pyland_level', ('1-1',)), ('pyland_level', ('6-10',)),
                           ('pyland_level', ('7-10',))):
            response = client.get(reverse(name, args=args))
            self.assertEqual(response.status_code, 200, name)
        self.assertContains(client.get(reverse('pyland')), 'Первые шаги')
        self.assertContains(client.get(reverse('pyland_level', args=('1-1',))), 'PYLAND_PAGE')
        self.assertEqual(client.get(reverse('pyland_level', args=('9-9',))).status_code, 404)
        self.assertEqual(client.get(reverse('pyland_my')).status_code, 302)

    def test_every_level_page_renders(self):
        client = self.client_of(self.author)
        for item in pyland.LEVELS:
            self.assertEqual(client.get(reverse('pyland_level', args=(item['id'],))).status_code, 200, item['id'])

    def test_kyrgyz_interface(self):
        client = self.client_of()
        client.cookies['django_language'] = 'ky'
        response = client.get(reverse('pyland_level', args=('1-1',)), HTTP_ACCEPT_LANGUAGE='ky')
        self.assertContains(response, pyland.BY_ID['1-1']['goal']['ky'])
        self.assertContains(response, 'Толук экранга')
        for text in ('Блокторду бул жерге сүйрө.', 'Жокко чыгаруу', 'Кичирейтүү'):  # page strings, as JSON
            self.assertContains(response, json.dumps(text)[1:-1])

    def test_field_can_go_full_screen(self):
        response = self.client_of().get(reverse('pyland_workshop'))
        self.assertContains(response, 'id="pl-full"')
        self.assertContains(response, json.dumps('Перетащи блоки сюда.')[1:-1])

    def test_menu_has_games(self):
        self.assertTrue(NavigationBar.objects.filter(key='games', path='/games/', parent=None).exists())

    def test_section_can_be_switched_off(self):
        MiscConfig.objects.create(key='games_disabled', value='Игры закрыты на время экзамена')
        cache.clear()
        self.assertEqual(self.client_of(self.author).get(reverse('games')).status_code, 403)
        self.assertEqual(self.save(self.client_of(self.author)).status_code, 403)

    # ---------- progress ----------
    def test_progress_keeps_the_best_stars_and_solution(self):
        client = self.client_of(self.author)
        url = reverse('pyland_progress')
        self.assertTrue(self.post(client, url, {'level': '1-1', 'stars': 3, 'code': 'move(4)'}).json()['ok'])
        self.assertTrue(self.post(client, url, {'level': '1-1', 'stars': 1, 'code': 'move()\nmove(3)'}).json()['ok'])
        row = PyLandProgress.objects.get()
        self.assertEqual((row.stars, row.code), (3, 'move(4)'))
        self.assertContains(client.get(reverse('pyland_level', args=('1-1',))), '"stars": 3')

    def test_progress_rejects_bad_data(self):
        client = self.client_of(self.author)
        url = reverse('pyland_progress')
        good = {'level': '1-1', 'stars': 2, 'code': 'move(4)'}
        for change in ({'level': '8-1'}, {'level': ['1-1']}, {'stars': 4}, {'stars': 0}, {'stars': '3'},
                       {'stars': True}, {'code': ''}, {'code': 'x' * 8001}, {'code': None}):
            self.assertEqual(self.post(client, url, dict(good, **change)).status_code, 400, change)
        self.assertEqual(client.post(url, 'не json', content_type='application/json').status_code, 400)
        self.assertEqual(client.post(url, '[1]', content_type='application/json').status_code, 400)
        self.assertEqual(client.post(url, ' ' * 70000, content_type='application/json').status_code, 400)
        self.assertEqual(client.get(url).status_code, 405)
        self.assertFalse(PyLandProgress.objects.exists())

    def test_progress_needs_sign_in_and_is_throttled(self):
        url = reverse('pyland_progress')
        data = json.dumps({'level': '1-1', 'stars': 3, 'code': 'move(4)'})
        self.assertEqual(self.client_of().post(url, data, content_type='application/json').status_code, 302)
        client = self.client_of(self.author)
        self.assertEqual(client.post(url, data, content_type='application/json').status_code, 200)
        self.assertEqual(client.post(url, data, content_type='application/json').status_code, 429)
        # Another level does not wait.
        other = json.dumps({'level': '1-2', 'stars': 3, 'code': 'move(5)'})
        self.assertEqual(client.post(url, other, content_type='application/json').status_code, 200)

    def test_csrf_is_required(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.author)
        for name in ('pyland_progress', 'pyland_save'):
            self.assertEqual(client.post(reverse(name), '{}', content_type='application/json').status_code, 403)

    def test_achievements_for_levels(self):
        for item in pyland.levels_of(1):
            PyLandProgress.objects.create(profile=self.author.profile, level=item['id'], stars=2)
        PyLandProgress.objects.create(profile=self.author.profile, level='9-1', stars=3)
        values = achievements.metrics(self.author.profile)
        self.assertEqual((values['pl_levels'], values['pl_worlds']), (10, 1))
        achievements.evaluate(self.author.profile)
        keys = set(UserAchievement.objects.filter(profile=self.author.profile).values_list('key', flat=True))
        self.assertTrue({'pyland1', 'pylandworld'} <= keys)
        self.assertNotIn('pylandall', keys)

    # ---------- projects ----------
    def test_project_is_created_and_updated_only_by_its_author(self):
        client = self.client_of(self.author)
        key = self.save(client).json()['key']
        project = PyLandProject.objects.get(key=key)
        self.assertEqual((project.title, project.hero, project.background, project.is_public),
                         ('Дом', 'camel', 'space', False))
        self.assertTrue(self.save(client, key=key, title='  Новый \n дом ', public=True).json()['ok'])
        project.refresh_from_db()
        self.assertEqual((project.title, project.is_public), ('Новый дом', True))
        self.assertEqual(self.save(self.client_of(self.other), key=key, title='Чужой').status_code, 404)
        project.refresh_from_db()
        self.assertEqual(project.title, 'Новый дом')
        self.assertEqual(PyLandProject.objects.count(), 1)

    def test_project_limits_and_bad_data(self):
        client = self.client_of(self.author)
        for change in ({'code': 'x' * 8001}, {'code': 5}, {'hero': 'dragon'}, {'background': '<b>'},
                       {'key': 7}, {'title': 'x' * 300}):
            self.assertEqual(self.save(client, **change).status_code, 400, change)
        self.assertFalse(PyLandProject.objects.exists())
        key = self.save(client, code='print("a\x00b\ud800")', title='').json()['key']
        project = PyLandProject.objects.get(key=key)
        self.assertEqual(project.code, 'print("ab")')
        self.assertEqual(project.title, 'Без названия')
        for number in range(19):
            self.assertEqual(self.save(client, title=str(number)).status_code, 200)
        self.assertEqual(self.save(client).status_code, 429)

    def test_saving_is_capped_for_the_minute(self):
        client = self.client_of(self.author)
        data = {'title': 'x', 'code': '', 'hero': 'cat', 'background': 'sea'}
        codes = [client.post(reverse('pyland_save'), json.dumps(dict(data, key='k%d' % n)),
                             content_type='application/json').status_code for n in range(61)]
        self.assertEqual(codes[:60], [404] * 60)
        self.assertEqual(codes[60], 429)

    def test_muted_users_cannot_publish(self):
        self.author.profile.mute = True
        self.author.profile.save(update_fields=['mute'])
        key = self.save(self.client_of(self.author), public=True).json()['key']
        self.assertFalse(PyLandProject.objects.get(key=key).is_public)

    def test_shared_link_works_for_guests_and_escapes_text(self):
        project = self.make_project(title='</script><script>alert(1)</script>', code='print("</script>")',
                                    is_public=False)
        response = self.client_of().get(reverse('pyland_project', args=(project.key,)))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, '<script>alert(1)')
        self.assertNotContains(response, 'print("</script>')
        self.assertNotContains(response, 'id="pl-save"')

    def test_delete_keeps_the_row_and_is_only_for_the_author(self):
        project = self.make_project()
        url = reverse('pyland_delete', args=(project.key,))
        self.assertEqual(self.client_of(self.other).post(url).status_code, 404)
        self.assertEqual(self.client_of(self.author).post(url).status_code, 200)
        project.refresh_from_db()
        self.assertTrue(project.is_deleted)
        self.assertEqual(self.client_of().get(reverse('pyland_project', args=(project.key,))).status_code, 404)
        self.assertNotContains(self.client_of().get(reverse('pyland_gallery')), project.title)

    def test_teachers_moderate_the_gallery(self):
        project = self.make_project()
        private = self.make_project(title='Секретный', is_public=False)
        gallery = reverse('pyland_gallery')
        self.assertContains(self.client_of().get(gallery), project.title)
        self.assertNotContains(self.client_of().get(gallery), private.title)
        url = reverse('pyland_moderate', args=(project.key,))
        self.assertEqual(self.post(self.client_of(self.other), url, {'hidden': True}).status_code, 403)
        self.assertEqual(self.post(self.client_of(self.teacher), url, {'hidden': 'yes'}).status_code, 400)
        self.assertEqual(self.post(self.client_of(self.teacher), url, {'hidden': True}).status_code, 200)
        page = reverse('pyland_project', args=(project.key,))
        self.assertNotContains(self.client_of().get(gallery), project.title)
        self.assertEqual(self.client_of().get(page).status_code, 404)
        self.assertEqual(self.client_of(self.author).get(page).status_code, 200)
        self.assertContains(self.client_of(self.teacher).get(gallery), project.title)
        self.assertEqual(self.post(self.client_of(self.teacher), url, {'hidden': False}).status_code, 200)
        self.assertContains(self.client_of().get(gallery), project.title)

    def test_my_projects_lists_only_own(self):
        self.make_project(title='Мой секрет', is_public=False)
        self.make_project(author=self.other.profile, title='Чужая работа')
        response = self.client_of(self.author).get(reverse('pyland_my'))
        self.assertContains(response, 'Мой секрет')
        self.assertNotContains(response, 'Чужая работа')
