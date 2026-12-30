"""«Ханойская башня»: the levels and their fewest moves, the pages, saved results, the olympiad rule, achievements."""
import json
from collections import deque

from django.core.cache import cache
from django.db import connection
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from judge.models import HanoiProgress, MiscConfig, UserAchievement
from judge.models.tests.util import create_user
from judge.utils import achievements, hanoi

TABLE = 'judge_hanoiprogress'


def full_search(variant, n, start):
    """Fewest moves by a plain search over every state (sizes: the two-colour disks 2k - 1 and 2k have size k)."""
    rods = hanoi.BY_KEY[variant]['rods']

    def size(disk):
        return (disk + 1) // 2 if variant == 'bicolor' else disk

    def linked(a, b):
        if variant == 'adjacent':
            return abs(a - b) == 1
        if variant == 'cyclic':
            return b == (a + 1) % rods
        return a != b

    if variant == 'bicolor':
        goal = ((), tuple(range(2 * n - 1, 0, -2)), tuple(range(2 * n, 0, -2)))
    else:
        goal = tuple(tuple(range(n, 0, -1)) if index == rods - 1 else () for index in range(rods))
    first = tuple(tuple(rod) for rod in start)
    seen, queue = {first: 0}, deque([first])
    while queue:
        state = queue.popleft()
        if state == goal:
            return seen[state]
        for a in range(rods):
            for b in range(rods):
                if not state[a] or not linked(a, b) or (state[b] and size(state[b][-1]) < size(state[a][-1])):
                    continue
                rows = list(state)
                rows[b] = state[b] + (state[a][-1],)
                rows[a] = state[a][:-1]
                following = tuple(rows)
                if following not in seen:
                    seen[following] = seen[state] + 1
                    queue.append(following)
    return None


class HanoiLevelsTest(SimpleTestCase):
    def test_fewest_moves_are_those_of_a_full_search(self):
        for item in hanoi.LEVELS:
            if item['variant'] == 'four' and item['n'] > 6:
                continue
            self.assertEqual(full_search(item['variant'], item['n'], item['start']), item['par'], item['id'])
        for n, moves in hanoi.BICOLOR.items():
            self.assertEqual(full_search('bicolor', n, hanoi.tower('bicolor', n)), moves, n)
        self.assertEqual([hanoi.frame_stewart(n) for n in range(1, 9)], [1, 3, 5, 9, 13, 17, 25, 33])
        self.assertEqual([hanoi.cyclic(n) for n in range(1, 5)], [2, 7, 21, 59])

    def test_levels(self):
        self.assertEqual(len(hanoi.LEVELS), 26)
        self.assertEqual(len(hanoi.BY_ID), len(hanoi.LEVELS))
        self.assertEqual(hanoi.next_id('classic-8'), 'adjacent-2')
        self.assertIsNone(hanoi.next_id(hanoi.LEVELS[-1]['id']))
        self.assertEqual([item['n'] for item in hanoi.levels_of('bicolor')], [2, 3, 4])
        self.assertEqual(hanoi.tower('bicolor', 2), [[3, 4, 1, 2], [], []])
        self.assertEqual(hanoi.tower('four', 2), [[2, 1], [], [], []])
        for item in hanoi.LEVELS:
            self.assertLessEqual(len(item['id']), 16)
            disks = sorted(disk for rod in item['start'] for disk in rod)
            self.assertEqual(disks, list(range(1, (2 if item['variant'] == 'bicolor' else 1) * item['n'] + 1)))

    def test_stars(self):
        self.assertEqual([hanoi.stars_for(moves, 7) for moves in (7, 10, 11, 12, 100)], [3, 2, 2, 1, 1])
        self.assertEqual(hanoi.stars_for(2, 1), 2)


@override_settings(LANGUAGE_CODE='ru')
class HanoiViewsTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='hn_player')
        self.other = create_user(username='hn_other')

    def client_of(self, user=None):
        client = Client()
        if user:
            client.force_login(user)
        return client

    def post(self, client, data, clear=True):
        if clear:
            cache.clear()
        return client.post(reverse('hanoi_progress'), json.dumps(data), content_type='application/json')

    def busy(self, value='on'):
        MiscConfig.objects.update_or_create(key='cosmos_busy', defaults={'value': value})
        cache.clear()

    def capture(self):
        connection.queries_log.clear()
        return CaptureQueriesContext(connection)

    # ---------- pages ----------
    def test_pages_for_a_guest(self):
        client = self.client_of()
        response = client.get(reverse('hanoi'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-local-stars="hanoi:stars:0"')
        self.assertContains(response, reverse('hanoi_level', args=['classic-3']))
        self.assertContains(response, 'Только по кругу: A → B → C → A')
        response = client.get(reverse('hanoi_level', args=['classic-3']))
        self.assertEqual(response.status_code, 200)
        data = response.context['data']
        self.assertEqual(set(data), {'level', 'signedIn', 'user', 'busy', 'lang', 'stars', 'moves', 'saved', 'next',
                                     'map', 'saveUrl'})
        self.assertEqual(data['level'], {'id': 'classic-3', 'variant': 'classic', 'n': 3, 'rods': 3,
                                         'start': [[3, 2, 1], [], []], 'par': 7})
        self.assertEqual((data['signedIn'], data['user'], data['busy'], data['lang'], data['saveUrl']),
                         (False, 0, False, 'ru', None))
        self.assertEqual(data['next'], reverse('hanoi_level', args=['classic-4']))
        self.assertContains(response, 'HANOI_PAGE')
        self.assertContains(response, 'games/hanoi/core.js')
        self.assertContains(response, 'Классика · 3')
        self.assertIsNone(client.get(reverse('hanoi_level', args=['bicolor-4'])).context['data']['next'])

    def test_unknown_level(self):
        self.assertEqual(self.client_of().get(reverse('hanoi_level', args=['classic-99'])).status_code, 404)
        self.assertEqual(self.client_of(self.user).get('/games/hanoi/x/').status_code, 404)

    def test_pages_for_a_player(self):
        HanoiProgress.objects.create(profile=self.user.profile, level='classic-3', stars=2, moves=9, code='move()')
        HanoiProgress.objects.create(profile=self.user.profile, level='gone-1', stars=3, moves=1)
        client = self.client_of(self.user)
        response = client.get(reverse('hanoi'))
        self.assertNotContains(response, 'data-local-stars')
        self.assertContains(response, 'class="pg-level done"', count=1)
        self.assertEqual(response.context['totals'], {'done': 1, 'levels': 26, 'stars': 2, 'max_stars': 78})
        self.assertContains(response, reverse('hanoi_level', args=['classic-4']))
        data = client.get(reverse('hanoi_level', args=['classic-3'])).context['data']
        self.assertEqual((data['stars'], data['moves'], data['saved'], data['user'], data['saveUrl']),
                         (2, 9, 'move()', self.user.profile.id, reverse('hanoi_progress')))
        data = self.client_of(self.other).get(reverse('hanoi_level', args=['classic-3'])).context['data']
        self.assertEqual((data['stars'], data['saved']), (0, ''))

    def test_kyrgyz(self):
        client = self.client_of()
        client.cookies['django_language'] = 'ky'
        response = client.get(reverse('hanoi_level', args=['bicolor-2']), HTTP_ACCEPT_LANGUAGE='ky')
        self.assertEqual(response.context['data']['lang'], 'ky')
        self.assertContains(response, 'Эки түстүү · 2')
        self.assertContains(response, 'Ханой мунарасы')
        self.assertContains(client.get(reverse('hanoi'), HTTP_ACCEPT_LANGUAGE='ky'), 'Тегерек боюнча')

    def test_hub_has_the_game(self):
        response = self.client_of().get(reverse('games'))
        self.assertContains(response, 'Ханойская башня')
        self.assertContains(response, reverse('hanoi'))

    def test_section_can_be_switched_off(self):
        MiscConfig.objects.create(key='games_disabled', value='Игры закрыты')
        cache.clear()
        client = self.client_of(self.user)
        self.assertEqual(client.get(reverse('hanoi')).status_code, 403)
        self.assertEqual(client.get(reverse('hanoi_level', args=['classic-3'])).status_code, 403)
        item = {'level': 'classic-3', 'stars': 3, 'moves': 7}
        self.assertEqual(self.post(client, item).status_code, 403)
        self.assertFalse(HanoiProgress.objects.exists())

    # ---------- results ----------
    def test_results_keep_the_best(self):
        client = self.client_of(self.user)
        reply = self.post(client, {'items': [{'level': 'classic-3', 'stars': 2, 'moves': 9, 'code': ''},
                                             {'level': 'classic-3', 'stars': 3, 'moves': 7, 'code': 'move()'},
                                             {'level': 'four-4', 'stars': 1, 'moves': 30}]}).json()
        self.assertEqual((reply['ok'], reply['saved'], reply['rejected']), (True, ['classic-3', 'four-4'], []))
        rows = {row.level: (row.stars, row.moves, row.code) for row in HanoiProgress.objects.all()}
        self.assertEqual(rows, {'classic-3': (3, 7, 'move()'), 'four-4': (1, 30, '')})
        # A weaker result changes nothing; a solution by hand keeps the program; fewer moves of equal stars win.
        self.post(client, {'level': 'classic-3', 'stars': 2, 'moves': 10, 'code': 'other()'})
        self.post(client, {'level': 'four-4', 'stars': 1, 'moves': 25, 'code': ''})
        self.post(client, {'level': 'four-4', 'stars': 1, 'moves': 28, 'code': 'h4()'})
        rows = {row.level: (row.stars, row.moves, row.code) for row in HanoiProgress.objects.all()}
        self.assertEqual(rows, {'classic-3': (3, 7, 'move()'), 'four-4': (1, 25, 'h4()')})
        self.post(client, {'level': 'four-4', 'stars': 3, 'moves': 9, 'code': ''})
        self.assertEqual(HanoiProgress.objects.values_list('stars', 'moves', 'code').get(level='four-4'),
                         (3, 9, 'h4()'))

    def test_results_must_be_possible(self):
        client = self.client_of(self.user)
        good = {'level': 'classic-3', 'stars': 3, 'moves': 7, 'code': ''}
        for change in ({'level': 'classic-2'}, {'level': ['classic-3']}, {'stars': 4}, {'stars': 0}, {'stars': '3'},
                       {'stars': True}, {'moves': 6}, {'moves': 20001}, {'moves': 7.0}, {'code': 'x' * 8001},
                       {'code': None}):
            self.assertEqual(self.post(client, dict(good, **change)).status_code, 400, change)
        for body in ({'items': []}, {'items': 'x'}, {'items': [good] * 41}, {'items': [1, 'a']}):
            self.assertEqual(self.post(client, body).status_code, 400)
        self.assertEqual(client.post(reverse('hanoi_progress'), 'нет', content_type='application/json').status_code,
                         400)
        self.assertEqual(client.get(reverse('hanoi_progress')).status_code, 405)
        self.assertFalse(HanoiProgress.objects.exists())
        # Three stars need the fewest moves: more moves give the stars they are worth.
        reply = self.post(client, {'items': [dict(good, moves=12), {'level': 'x'}]}).json()
        self.assertEqual((reply['saved'], reply['rejected']), (['classic-3'], [1]))
        self.assertEqual(HanoiProgress.objects.values_list('stars', 'moves').get(), (1, 12))

    def test_sign_in_throttle_and_csrf(self):
        item = {'level': 'classic-3', 'stars': 3, 'moves': 7}
        self.assertEqual(self.post(self.client_of(), item).status_code, 302)
        client = self.client_of(self.user)
        self.assertEqual(self.post(client, item).status_code, 200)
        self.assertEqual(self.post(client, item, clear=False).status_code, 429)
        reply = self.post(client, {'items': [item, dict(item, level='classic-4', moves=15)]}, clear=False).json()
        self.assertEqual((reply['saved'], reply['skipped']), (['classic-4'], ['classic-3']))
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(strict.post(reverse('hanoi_progress'), '{}', content_type='application/json').status_code,
                         403)

    # ---------- the olympiad rule ----------
    def test_busy_writes_and_reads_nothing(self):
        HanoiProgress.objects.create(profile=self.user.profile, level='classic-3', stars=3, moves=7, code='x')
        self.busy()
        client = self.client_of(self.user)
        with self.capture() as queries:
            response = self.post(client, {'level': 'classic-4', 'stars': 3, 'moves': 15}, clear=False)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'ok': False, 'busy': True})
        self.assertFalse([query for query in queries if TABLE in query['sql']])
        client.get(reverse('hanoi'))
        for url in (reverse('hanoi'), reverse('hanoi_level', args=['classic-3'])):
            with self.capture() as queries:
                response = client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertFalse([query for query in queries if TABLE in query['sql']], url)
        self.assertContains(client.get(reverse('hanoi')), 'data-local-stars="hanoi:stars:%d"' % self.user.profile.id)
        data = client.get(reverse('hanoi_level', args=['classic-3'])).context['data']
        self.assertEqual((data['busy'], data['stars'], data['saved']), (True, 0, ''))
        self.assertEqual(HanoiProgress.objects.count(), 1)

    # ---------- achievements ----------
    def test_achievements(self):
        profile = self.user.profile
        self.post(self.client_of(self.user), {'level': 'classic-3', 'stars': 3, 'moves': 7})
        values = achievements.metrics(profile)
        self.assertEqual(values['hn_levels'], 1)
        achievements.evaluate(profile)
        keys = set(UserAchievement.objects.filter(profile=profile).values_list('key', flat=True))
        self.assertIn('hanoi1', keys)
        self.assertNotIn('hanoiall', keys)
        self.assertEqual(achievements.BY_KEY['hanoiall'].threshold, len(hanoi.LEVELS))
        self.assertEqual(achievements.experience({'hn_levels': 4}, []), 8)
        for item in hanoi.LEVELS:
            HanoiProgress.objects.get_or_create(profile=profile, level=item['id'], defaults={'moves': item['par']})
        achievements.evaluate(profile)
        self.assertTrue(UserAchievement.objects.filter(profile=profile, key='hanoiall').exists())
        self.busy()
        HanoiProgress.objects.all().delete()
        with self.capture() as queries:
            values = achievements.metrics(profile)
        self.assertFalse([query for query in queries if TABLE in query['sql']])
        self.assertEqual(values['hn_levels'], len(hanoi.LEVELS))
