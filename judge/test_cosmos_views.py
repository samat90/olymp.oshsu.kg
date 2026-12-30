"""«Код Вселенной»: pages, saved progress, explored objects, laboratory projects, the olympiad rule, achievements."""
import json
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from judge.models import ContestTag, CosmosExplored, CosmosProgress, CosmosProject, MiscConfig, UserAchievement
from judge.models.tests.util import create_contest, create_contest_participation, create_user
from judge.utils import achievements, cosmos, cosmos_busy
from judge.utils.cosmos.make import mission
from judge.utils.olympiads import TRAINING_TAG

FAKE = [
    mission('1-1', ('Свет до Луны', 'Айга чейин жарык'), ('Сколько секунд', 'Канча секунд'),
            [('Раздели расстояние на скорость света', 'Аралыкты жарыктын ылдамдыгына бөл')],
            'print(384400 / C)', ['numbers']),
    mission('1-2', ('Месяц', 'Ай'), ('Дни между полнолуниями', 'Толгон айлардын ортосундагы күндөр'), [],
            'print(29.5)', ['numbers'], scene={'date': '2027-01-01 00:00'}, tol=0.02, steps=50000),
    mission('2-1', ('Мой возраст', 'Менин жашым'), ('Возраст на Марсе', 'Марстагы жаш'), [],
            'print(input())', ['output'], scene={'input': ['14']}, require=['input']),
]
FAKE_BY_ID = {item['id']: item for item in FAKE}
PAGE_KEYS = {'mode', 'signedIn', 'user', 'busy', 'lang', 'urls', 'explored', 'lastView', 'mission', 'saved',
             'stars', 'next', 'project', 'readOnly', 'moderator', 'canSave', 'levels'}
URL_KEYS = {'map', 'view', 'lab', 'gallery', 'my', 'progress', 'save', 'explored', 'project', 'moderate', 'delete',
            'login'}
COSMOS_TABLES = ('judge_cosmosprogress', 'judge_cosmosexplored')


@override_settings(LANGUAGE_CODE='ru')
class CosmosTests(TestCase):
    def setUp(self):
        cache.clear()
        patcher = mock.patch.multiple(cosmos, MISSIONS=FAKE, BY_ID=FAKE_BY_ID)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.author = create_user(username='cs_author')
        self.other = create_user(username='cs_other')
        self.teacher = create_user(username='cs_teach')
        self.teacher.profile.is_teacher = True
        self.teacher.profile.save(update_fields=['is_teacher'])

    def client_of(self, user=None):
        client = Client()
        if user:
            client.force_login(user)
        return client

    def post(self, client, url, data, clear=True):
        if clear:
            cache.clear()
        return client.post(url, json.dumps(data), content_type='application/json')

    def page(self, client, name, *args):
        response = client.get(reverse(name, args=args))
        self.assertEqual(response.status_code, 200, name)
        return response, response.context['data']

    def busy(self, value='on'):
        MiscConfig.objects.update_or_create(key='cosmos_busy', defaults={'value': value})
        cache.clear()

    def capture(self):
        # The log keeps at most 9000 queries; a full one would make the capture look empty.
        connection.queries_log.clear()
        return CaptureQueriesContext(connection)

    def tables_touched(self, queries):
        self.assertTrue(len(queries))
        return [query['sql'] for query in queries if any(table in query['sql'] for table in COSMOS_TABLES)]

    def progress(self, client, items, clear=True):
        return self.post(client, reverse('cosmos_progress'), {'items': items}, clear)

    def save(self, client, **fields):
        data = {'key': '', 'title': 'Орбита Марса', 'code': 'point(1, 2)\n', 'level': 2, 'public': False}
        return self.post(client, reverse('cosmos_save'), dict(data, **fields))

    def make_project(self, **fields):
        defaults = {'author': self.author.profile, 'title': 'Моя галактика', 'code': 'print(1)\n', 'is_public': True,
                    'level': 4}
        return CosmosProject.objects.create(**dict(defaults, **fields))

    # ---------- pages ----------
    def test_pages_for_guests(self):
        client = self.client_of()
        for name in ('cosmos', 'cosmos_gallery'):
            self.assertEqual(client.get(reverse(name)).status_code, 200, name)
        response, data = self.page(client, 'cosmos_view')
        self.assertContains(response, 'COSMOS_PAGE')
        self.assertEqual(set(data), PAGE_KEYS)
        self.assertEqual(set(data['urls']), URL_KEYS)
        self.assertEqual((data['mode'], data['signedIn'], data['user'], data['busy'], data['lang']),
                         ('view', False, 0, False, 'ru'))
        self.assertIsNone(data['urls']['progress'])
        self.assertIsNone(data['urls']['save'])
        self.assertIn('KEY', data['urls']['project'])
        self.assertTrue(data['urls']['login'].startswith(reverse('auth_login') + '?next='))
        self.assertEqual([item['number'] for item in data['levels']], [1, 2, 3, 4, 5, 6])
        self.assertEqual(data['levels'][0]['title'], 'Земля и Луна')
        self.assertEqual(set(data['levels'][0]), {'number', 'key', 'title', 'about', 'real', 'color', 'icon'})
        _, data = self.page(client, 'cosmos_mission', '1-1')
        self.assertEqual(data['mission']['title'], 'Свет до Луны')
        self.assertEqual(data['next'], reverse('cosmos_mission', args=['1-2']))
        _, data = self.page(client, 'cosmos_lab')
        self.assertEqual((data['mode'], data['project']['key'], data['project']['mine'], data['readOnly']),
                         ('lab', '', True, False))
        self.assertEqual(client.get(reverse('cosmos_my')).status_code, 302)
        self.assertContains(client.get(reverse('cosmos')), 'data-local-stars="cosmos:stars:0"')

    def test_pages_for_a_student(self):
        client = self.client_of(self.author)
        CosmosExplored.objects.create(profile=self.author.profile, names=['Moon', 'Mars'], view={'level': 2})
        CosmosProgress.objects.create(profile=self.author.profile, mission='1-1', stars=2, code='print(1)')
        _, data = self.page(client, 'cosmos_view')
        self.assertEqual((data['signedIn'], data['user'], data['explored'], data['lastView']),
                         (True, self.author.profile.id, ['Moon', 'Mars'], {'level': 2}))
        self.assertEqual(data['urls']['progress'], reverse('cosmos_progress'))
        self.assertEqual(data['urls']['explored'], reverse('cosmos_explored'))
        self.assertEqual(data['urls']['save'], reverse('cosmos_save'))
        self.assertTrue(data['canSave'])
        _, data = self.page(client, 'cosmos_mission', '1-1')
        self.assertEqual((data['saved'], data['stars']), ('print(1)', 2))
        item = data['mission']
        self.assertEqual(set(item), {'id', 'level', 'title', 'goal', 'hints', 'check', 'scene', 'variants', 'start',
                                     'require', 'forbid', 'par', 'tol', 'steps', 'solution'})
        self.assertEqual(item['hints'], ['Раздели расстояние на скорость света'])
        self.assertNotIn('print(384400', json.dumps(data))
        _, data = self.page(client, 'cosmos_mission', '2-1')
        self.assertIsNone(data['next'])
        response = client.get(reverse('cosmos'))
        self.assertContains(response, 'class="pg-level done"')
        self.assertNotContains(response, 'data-local-stars')
        self.assertEqual(client.get(reverse('cosmos_my')).status_code, 200)
        _, data = self.page(client, 'cosmos_lab')
        self.assertEqual(data['project']['level'], 1)
        response = client.get(reverse('cosmos_lab') + '?level=5')
        self.assertEqual(response.context['data']['project']['level'], 5)

    def test_unknown_mission(self):
        self.assertEqual(self.client_of().get(reverse('cosmos_mission', args=['9-9'])).status_code, 404)
        self.assertEqual(self.client_of(self.author).get('/games/cosmos/abc/').status_code, 404)

    def test_kyrgyz_page_data(self):
        client = self.client_of()
        client.cookies['django_language'] = 'ky'
        response = client.get(reverse('cosmos_mission', args=['1-1']), HTTP_ACCEPT_LANGUAGE='ky')
        data = response.context['data']
        self.assertEqual((data['lang'], data['mission']['title'], data['levels'][0]['title']),
                         ('ky', 'Айга чейин жарык', 'Жер жана Ай'))

    def test_hub_has_the_game(self):
        response = self.client_of().get(reverse('games'))
        self.assertContains(response, 'Вселенная живёт по формулам. Напиши их.')
        self.assertContains(response, reverse('cosmos'))
        self.assertContains(response, reverse('cosmos_view'))

    # ---------- progress ----------
    def test_progress_batch_keeps_the_best(self):
        client = self.client_of(self.author)
        reply = self.progress(client, [{'mission': '1-1', 'stars': 3, 'code': 'print(1)'},
                                       {'mission': '1-2', 'stars': 1, 'code': 'print(2)'},
                                       {'mission': '1-2', 'stars': 2, 'code': 'print(22)'}]).json()
        self.assertEqual((reply['ok'], reply['saved'], reply['rejected']), (True, ['1-1', '1-2'], []))
        self.assertEqual(dict(CosmosProgress.objects.values_list('mission', 'stars')), {'1-1': 3, '1-2': 2})
        self.assertEqual(CosmosProgress.objects.get(mission='1-2').code, 'print(22)')
        # A weaker solution does not replace the best one, a better one does; one item without "items" works too.
        self.assertEqual(self.post(client, reverse('cosmos_progress'),
                                   {'mission': '1-1', 'stars': 1, 'code': 'longer()'}).status_code, 200)
        self.progress(client, [{'mission': '1-2', 'stars': 3, 'code': 'best()'}])
        rows = {row.mission: (row.stars, row.code) for row in CosmosProgress.objects.all()}
        self.assertEqual(rows, {'1-1': (3, 'print(1)'), '1-2': (3, 'best()')})
        self.assertEqual(CosmosProgress.objects.count(), 2)

    def test_progress_rejects_bad_data(self):
        client = self.client_of(self.author)
        url = reverse('cosmos_progress')
        good = {'mission': '1-1', 'stars': 2, 'code': 'print(1)'}
        for change in ({'mission': '8-1'}, {'mission': ['1-1']}, {'stars': 4}, {'stars': 0}, {'stars': '3'},
                       {'stars': True}, {'code': ''}, {'code': '  '}, {'code': 'x' * 8001}, {'code': None}):
            self.assertEqual(self.post(client, url, dict(good, **change)).status_code, 400, change)
        for body in ({'items': []}, {'items': 'x'}, {'items': [good] * 51}, {'items': [1, 'a']}):
            self.assertEqual(self.post(client, url, body).status_code, 400)
        self.assertEqual(client.post(url, 'не json', content_type='application/json').status_code, 400)
        self.assertEqual(client.post(url, '[1]', content_type='application/json').status_code, 400)
        self.assertEqual(client.get(url).status_code, 405)
        self.assertFalse(CosmosProgress.objects.exists())
        # Good items of a batch are kept, the bad ones are named.
        reply = self.progress(client, [good, {'mission': 'x'}, dict(good, mission='2-1')]).json()
        self.assertEqual((reply['saved'], reply['rejected']), (['1-1', '2-1'], [1]))

    def test_progress_needs_sign_in_and_is_throttled(self):
        url = reverse('cosmos_progress')
        item = {'mission': '1-1', 'stars': 3, 'code': 'print(1)'}
        self.assertEqual(self.post(self.client_of(), url, item).status_code, 302)
        client = self.client_of(self.author)
        self.assertEqual(self.post(client, url, item).status_code, 200)
        self.assertEqual(self.post(client, url, item, clear=False).status_code, 429)
        # Another mission does not wait; in a batch the repeated one is skipped.
        reply = self.progress(client, [item, dict(item, mission='1-2')], clear=False).json()
        self.assertEqual((reply['saved'], reply['skipped']), (['1-2'], ['1-1']))

    def test_progress_is_capped_for_the_minute(self):
        client = self.client_of(self.author)
        cache.set('cosmos:rate:%d' % self.author.profile.id, 59, 60)
        items = [{'mission': '1-1', 'stars': 3, 'code': 'a'}, {'mission': '1-2', 'stars': 3, 'code': 'b'}]
        self.assertEqual(self.progress(client, items, clear=False).status_code, 429)

    def test_csrf_is_required(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.author)
        for name in ('cosmos_progress', 'cosmos_save', 'cosmos_explored'):
            self.assertEqual(client.post(reverse(name), '{}', content_type='application/json').status_code, 403)

    # ---------- the olympiad rule ----------
    def assert_busy(self, response):
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'ok': False, 'busy': True})
        self.assertEqual(response['Retry-After'], '600')

    def test_busy_writes_nothing(self):
        project = self.make_project()
        self.busy()
        client = self.client_of(self.author)
        calls = (
            (reverse('cosmos_progress'), {'items': [{'mission': '1-1', 'stars': 3, 'code': 'print(1)'}]}),
            (reverse('cosmos_explored'), {'objects': ['Moon'], 'view': {'level': 1}}),
            (reverse('cosmos_save'), {'key': '', 'title': 'x', 'code': 'print(1)', 'level': 1}),
            (reverse('cosmos_delete', args=[project.key]), {}),
            (reverse('cosmos_moderate', args=[project.key]), {'hidden': True}),
        )
        for url, data in calls:
            with self.capture() as queries:
                self.assert_busy(client.post(url, json.dumps(data), content_type='application/json'))
            self.assertTrue(len(queries))
            self.assertFalse([query for query in queries if 'judge_cosmos' in query['sql']], url)
        self.assert_busy(self.post(self.client_of(), reverse('cosmos_progress'), {}, clear=False))
        self.assertFalse(CosmosProgress.objects.exists())
        self.assertFalse(CosmosExplored.objects.exists())
        self.assertEqual(CosmosProject.objects.count(), 1)
        project.refresh_from_db()
        self.assertFalse(project.is_deleted or project.is_hidden)

    def test_busy_pages_do_not_read_progress(self):
        CosmosProgress.objects.create(profile=self.author.profile, mission='1-1', stars=3, code='print(1)')
        CosmosExplored.objects.create(profile=self.author.profile, names=['Moon'], view={'level': 1})
        self.busy()
        client = self.client_of(self.author)
        client.get(reverse('cosmos'))  # the session and the cached flags settle
        for name, args in (('cosmos', ()), ('cosmos_view', ()), ('cosmos_lab', ()), ('cosmos_mission', ('1-1',))):
            with self.capture() as queries:
                response = client.get(reverse(name, args=args))
            self.assertEqual(response.status_code, 200, name)
            self.assertEqual(self.tables_touched(queries), [], name)
            if name != 'cosmos':
                data = response.context['data']
                self.assertEqual((data['busy'], data['explored'], data['lastView'], data['saved'], data['stars']),
                                 (True, [], None, '', 0), name)
        response = client.get(reverse('cosmos'))
        self.assertContains(response, 'data-local-stars="cosmos:stars:%d"' % self.author.profile.id)
        self.assertContains(response, 'data-busy="1"')
        self.assertNotContains(response, 'class="pg-level done"')

    def test_busy_page_costs_no_extra_queries(self):
        client = self.client_of(self.author)
        client.get(reverse('cosmos_view'))
        with self.capture() as free:
            client.get(reverse('cosmos_view'))
        free = [query['sql'] for query in free]  # the next capture empties the log
        self.assertTrue(any('judge_cosmosexplored' in sql for sql in free))
        self.busy()
        client.get(reverse('cosmos_view'))
        with self.capture() as busy:
            client.get(reverse('cosmos_view'))
        self.assertEqual(len(busy), len(free) - 1)  # no explored row is read
        self.assertEqual(self.tables_touched(busy), [])

    def test_running_olympiad_makes_the_game_busy(self):
        now = timezone.now()
        hour = timezone.timedelta(hours=1)
        tag, _ = ContestTag.objects.get_or_create(name=TRAINING_TAG, defaults={'color': '#1d8a5c'})
        training = create_contest(key='cstrain', start_time=now - hour, end_time=now + hour, is_visible=True)
        training.tags.add(tag)
        create_contest(key='cshidden', start_time=now - hour, end_time=now + hour, is_visible=False)
        create_contest(key='csover', start_time=now - 3 * hour, end_time=now - hour, is_visible=True)
        create_contest(key='cslater', start_time=now + hour, end_time=now + 3 * hour, is_visible=True)
        self.assertFalse(cosmos_busy.olympiad_running())
        create_contest(key='csolymp', start_time=now - hour, end_time=now + hour, is_visible=True)
        self.assertFalse(cosmos_busy.olympiad_running())  # cached for a minute
        connection.queries_log.clear()
        with self.assertNumQueries(0):
            cosmos_busy.olympiad_running()
        cosmos_busy.forget()
        self.assertTrue(cosmos_busy.olympiad_running())
        client = self.client_of(self.author)
        self.assert_busy(self.progress(client, [{'mission': '1-1', 'stars': 3, 'code': 'a'}], clear=False))
        self.assertFalse(CosmosProgress.objects.exists())
        _, data = self.page(client, 'cosmos_view')
        self.assertTrue(data['busy'])
        # Admins may let the game work anyway.
        self.busy('off')
        self.assertFalse(cosmos_busy.olympiad_running())
        self.assertEqual(self.progress(client, [{'mission': '1-1', 'stars': 3, 'code': 'a'}]).status_code, 200)

    # ---------- explored ----------
    def test_explored_merges_and_is_capped(self):
        client = self.client_of(self.author)
        url = reverse('cosmos_explored')
        reply = self.post(client, url, {'objects': ['Moon', 'Mars', 'Moon', '  Sirius  ', '', 7, 'x' * 81],
                                        'view': {'level': 3, 'target': 'Sirius'}}).json()
        self.assertEqual((reply['count'], reply['added']), (3, 3))
        self.assertEqual(self.post(client, url, {'objects': ['Mars']}, clear=False).status_code, 429)
        self.post(client, url, {'objects': ['Mars', 'Vega']})
        row = CosmosExplored.objects.get()
        self.assertEqual((row.names, row.view), (['Moon', 'Mars', 'Sirius', 'Vega'], {'level': 3, 'target': 'Sirius'}))
        _, data = self.page(client, 'cosmos_view')
        self.assertEqual((data['explored'], data['lastView']), (row.names, row.view))
        for body in ({'objects': 'Moon'}, {'objects': ['a'] * 2001}, {'objects': [], 'view': 'x'},
                     {'objects': [], 'view': {'note': 'x' * 700}}):
            self.assertEqual(self.post(client, url, body).status_code, 400)
        self.post(client, url, {'objects': ['star %d' % number for number in range(2000)]})
        row.refresh_from_db()
        self.assertEqual(len(row.names), 2000)
        self.assertEqual(row.names[:4], ['Moon', 'Mars', 'Sirius', 'Vega'])
        self.assertEqual(self.post(self.client_of(), url, {'objects': ['Moon']}).status_code, 302)

    # ---------- projects ----------
    def test_project_is_created_and_updated_only_by_its_author(self):
        client = self.client_of(self.author)
        key = self.save(client).json()['key']
        project = CosmosProject.objects.get(key=key)
        self.assertEqual((project.title, project.level, project.is_public), ('Орбита Марса', 2, False))
        self.assertTrue(self.save(client, key=key, title='  Новая \n орбита ', public=True, level=6).json()['ok'])
        project.refresh_from_db()
        self.assertEqual((project.title, project.level, project.is_public), ('Новая орбита', 6, True))
        self.assertEqual(self.save(self.client_of(self.other), key=key, title='Чужой').status_code, 404)
        self.assertEqual(CosmosProject.objects.count(), 1)
        _, data = self.page(client, 'cosmos_project', key)
        self.assertEqual((data['mode'], data['project']['key'], data['project']['mine'], data['readOnly']),
                         ('lab', key, True, False))
        self.assertEqual(data['urls']['delete'], reverse('cosmos_delete', args=[key]))
        _, data = self.page(self.client_of(self.other), 'cosmos_project', key)
        self.assertEqual((data['project']['mine'], data['readOnly'], data['urls']['delete']), (False, True, None))

    def test_project_limits_and_bad_data(self):
        client = self.client_of(self.author)
        for change in ({'code': 'x' * 8001}, {'code': 5}, {'level': 0}, {'level': 7}, {'level': '2'},
                       {'key': 7}, {'title': 'x' * 300}):
            self.assertEqual(self.save(client, **change).status_code, 400, change)
        self.assertFalse(CosmosProject.objects.exists())
        key = self.save(client, code='print("a\x00b\ud800")', title='').json()['key']
        project = CosmosProject.objects.get(key=key)
        self.assertEqual((project.code, project.title), ('print("ab")', 'Без названия'))
        for number in range(19):
            self.assertEqual(self.save(client, title=str(number)).status_code, 200)
        self.assertEqual(self.save(client).status_code, 429)

    def test_delete_moderate_and_gallery(self):
        project = self.make_project()
        private = self.make_project(title='Секретный', is_public=False)
        gallery = reverse('cosmos_gallery')
        self.assertContains(self.client_of().get(gallery), project.title)
        self.assertNotContains(self.client_of().get(gallery), private.title)
        url = reverse('cosmos_moderate', args=(project.key,))
        self.assertEqual(self.post(self.client_of(self.other), url, {'hidden': True}).status_code, 403)
        self.assertEqual(self.post(self.client_of(self.teacher), url, {'hidden': 'yes'}).status_code, 400)
        self.assertEqual(self.post(self.client_of(self.teacher), url, {'hidden': True}).status_code, 200)
        page = reverse('cosmos_project', args=(project.key,))
        self.assertNotContains(self.client_of().get(gallery), project.title)
        self.assertEqual(self.client_of().get(page).status_code, 404)
        self.assertEqual(self.client_of(self.author).get(page).status_code, 200)
        self.assertContains(self.client_of(self.teacher).get(gallery), project.title)
        self.assertEqual(self.client_of(self.teacher).get(page).context['data']['urls']['moderate'], url)
        delete = reverse('cosmos_delete', args=(private.key,))
        self.assertEqual(self.post(self.client_of(self.other), delete, {}).status_code, 404)
        self.assertEqual(self.post(self.client_of(self.author), delete, {}).status_code, 200)
        private.refresh_from_db()
        self.assertTrue(private.is_deleted)
        self.assertEqual(self.client_of(self.author).get(reverse('cosmos_project', args=(private.key,))).status_code,
                         404)
        response = self.client_of(self.author).get(reverse('cosmos_my'))
        self.assertContains(response, project.title)
        self.assertNotContains(response, 'Секретный')

    def test_shared_link_escapes_text(self):
        project = self.make_project(title='</script><script>alert(1)</script>', code='print("</script>")',
                                    is_public=False)
        response = self.client_of().get(reverse('cosmos_project', args=(project.key,)))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, '<script>alert(1)')
        self.assertNotContains(response, 'print("</script>')

    # ---------- closing ----------
    def test_contest_closes_sharing(self):
        project = self.make_project(author=self.other.profile)
        contest = create_contest(key='csrun', is_visible=True)
        participation = create_contest_participation(contest=contest, user=self.author.profile)
        self.author.profile.current_contest = participation
        self.author.profile.save()
        client = self.client_of(self.author)
        self.assertTrue(cosmos_busy.olympiad_running())
        self.busy('off')  # the closing rules of a contest hold on their own
        self.assertFalse(cosmos_busy.olympiad_running())
        self.assertEqual(client.get(reverse('cosmos_gallery')).status_code, 403)
        self.assertEqual(client.get(reverse('cosmos_project', args=(project.key,))).status_code, 403)
        self.assertEqual(self.save(client).status_code, 403)
        _, data = self.page(client, 'cosmos_lab')
        self.assertEqual((data['canSave'], data['urls']['save']), (False, None))
        self.assertEqual(self.client_of(self.other).get(reverse('cosmos_gallery')).status_code, 200)

    def test_section_can_be_switched_off(self):
        MiscConfig.objects.create(key='games_disabled', value='Игры закрыты')
        cache.clear()
        client = self.client_of(self.author)
        for name, args in (('cosmos', ()), ('cosmos_view', ()), ('cosmos_lab', ()), ('cosmos_mission', ('1-1',)),
                           ('cosmos_gallery', ())):
            self.assertEqual(client.get(reverse(name, args=args)).status_code, 403, name)
        self.assertEqual(self.progress(client, [{'mission': '1-1', 'stars': 3, 'code': 'a'}]).status_code, 403)
        self.assertEqual(self.post(client, reverse('cosmos_explored'), {'objects': ['Moon']}).status_code, 403)
        self.assertEqual(self.save(client).status_code, 403)
        self.assertFalse(CosmosProgress.objects.exists())

    # ---------- achievements ----------
    def test_achievements_and_experience(self):
        profile = self.author.profile
        for item in cosmos.missions_of(1):
            CosmosProgress.objects.create(profile=profile, mission=item['id'], stars=2)
        CosmosProgress.objects.create(profile=profile, mission='9-9', stars=3)
        CosmosExplored.objects.create(profile=profile, names=['object %d' % number for number in range(120)])
        values = achievements.metrics(profile)
        self.assertEqual((values['cs_missions'], values['cs_levels'], values['cs_explored']), (2, 1, 120))
        achievements.evaluate(profile)
        keys = set(UserAchievement.objects.filter(profile=profile).values_list('key', flat=True))
        self.assertTrue({'cosmos1', 'cosmoslevel', 'cosmos100'} <= keys)
        self.assertFalse({'cosmosall', 'cosmos500'} & keys)
        self.assertEqual(achievements.experience({'cs_missions': 3}, []), 6)
        self.assertEqual(achievements.BY_KEY['cosmosall'].threshold, len(cosmos.FIRST + cosmos.SECOND) or 37)
        self.assertEqual(str(achievements.BY_KEY['cosmos1'].title), 'Первый полёт')
        # While an olympiad runs the game tables are not read: the stored numbers stay.
        self.busy()
        CosmosProgress.objects.all().delete()
        with self.capture() as queries:
            values = achievements.metrics(profile)
        self.assertEqual(self.tables_touched(queries), [])
        self.assertEqual((values['cs_missions'], values['cs_explored']), (2, 120))

    def test_saving_progress_refreshes_achievements(self):
        cache.set('ach:fresh:%d' % self.author.profile.id, 1, 600)
        self.progress(self.client_of(self.author), [{'mission': '1-1', 'stars': 3, 'code': 'a'}], clear=False)
        self.assertIsNone(cache.get('ach:fresh:%d' % self.author.profile.id))


@override_settings(LANGUAGE_CODE='ru')
class CosmosRealMissionsTests(TestCase):
    def test_every_mission_page_renders(self):
        cache.clear()
        client = Client()
        client.force_login(create_user(username='cs_player'))
        for item in cosmos.MISSIONS:
            response = client.get(reverse('cosmos_mission', args=(item['id'],)))
            self.assertEqual(response.status_code, 200, item['id'])
        self.assertEqual(client.get(reverse('cosmos')).status_code, 200)
