"""«Олимп Класс»: the right, the pages of the teacher and of the developer, and the calls of the program."""
import json
import shutil
import struct
import tempfile
from unittest import mock

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import ActivityLog, Computer, PcAction, PcAppToken, PcCode, PcCommand, PcFile, PcGroup
from judge.models.tests.util import create_user
from judge.utils import computers as logic

JPEG = b'\xff\xd8\xff\xe0' + b'0' * 100


def tile(x, y, w, h, data=b'\xff\xd8jpeg'):
    return struct.pack('<HHHHI', x, y, w, h, len(data)) + data


@override_settings(LANGUAGE_CODE='ru', OLYMP_DEVELOPERS=('dev',))
class ComputersCase(TestCase):
    def setUp(self):
        cache.clear()
        # Never ask GitHub from the tests; the tests of updates give their own release.
        release = mock.patch.object(logic, 'fetch_release', return_value=None)
        release.start()
        self.addCleanup(release.stop)
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)
        self.teacher = self.account('teacher', rights=['computers'])
        self.other = self.account('teacher2', rights=['computers'])
        self.plain = self.account('teacher3', rights=None)     # "every right" of old teachers: not this one
        self.dev = self.account('dev')
        self.dev.is_superuser = True
        self.dev.is_staff = True
        self.dev.save()
        self.admin = self.account('boss')
        self.admin.is_superuser = True
        self.admin.is_staff = True
        self.admin.save()

    def account(self, username, rights=None):
        user = create_user(username=username)
        if rights is not None or username == 'teacher3':
            user.profile.is_teacher = True
            user.profile.teacher_rights = rights
            user.profile.save()
        return user

    # helpers of the program side

    def pair(self, code=None, name='ПК-01', machine='m-1', status=200):
        response = self.client.post(reverse('pc_api_pair'), json.dumps({
            'code': code or logic.code_for(self.teacher.profile), 'name': name, 'machine': machine,
            'os': 'Windows 11 Pro', 'version': '1.0.0'}), content_type='application/json')
        self.assertEqual(response.status_code, status, response.content)
        return response.json()

    def agent(self, method, name, token, body=None, args=(), query='', content_type='application/json', **extra):
        url = reverse(name, args=args) + query
        call = getattr(self.client, method)
        if method == 'post':
            data = body if isinstance(body, bytes) else json.dumps(body or {})
            return call(url, data, content_type=content_type, HTTP_AUTHORIZATION='Bearer ' + token, **extra)
        return call(url, HTTP_AUTHORIZATION='Bearer ' + token, **extra)

    def poll(self, token, wan='127.0.0.1', **body):
        response = self.agent('post', 'pc_api_poll', token, body, REMOTE_ADDR=wan)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def act(self, user, **body):
        self.client.force_login(user)
        response = self.client.post(reverse('pc_action'), json.dumps(body), content_type='application/json')
        self.client.logout()
        return response

    # the right

    def test_right_is_given_by_hand_only(self):
        self.assertTrue(self.teacher.profile.has_teacher_right('computers'))
        self.assertFalse(self.plain.profile.has_teacher_right('computers'))
        self.assertTrue(self.plain.profile.has_teacher_right('problems'))

    def test_page_for_teachers_with_the_right_and_developers(self):
        url = reverse('pc_index')
        for user, status in ((self.teacher, 200), (self.plain, 404), (self.admin, 404), (self.dev, 200)):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, status, user.username)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_page_shows_code_download_and_menu(self):
        self.client.force_login(self.teacher)
        html = self.client.get(reverse('pc_index')).content.decode()
        code = PcCode.objects.get(owner=self.teacher.profile).code
        self.assertIn(code, html)
        self.assertIn(logic.DOWNLOAD_URL, html)
        self.assertIn(reverse('pc_index'), self.client.get(reverse('user_page', args=['teacher'])).content.decode())
        self.client.force_login(self.plain)
        self.assertNotIn(reverse('pc_index'), self.client.get(reverse('user_page', args=['teacher3'])).content.decode())

    def test_new_code(self):
        old = logic.code_for(self.teacher.profile)
        self.client.force_login(self.teacher)
        new = self.client.post(reverse('pc_code')).json()['code']
        self.assertNotEqual(old, new)
        self.assertEqual(len(new), 6)
        self.pair(code=old, status=400)

    def test_new_code_keeps_paired_computers(self):
        token = self.pair()['token']
        self.client.force_login(self.teacher)
        new = self.client.post(reverse('pc_code')).json()['code']
        self.assertEqual(self.poll(token)['interval'], logic.IDLE_INTERVAL)     # the old computer goes on
        self.assertEqual(Computer.objects.get().owner, self.teacher.profile)
        self.pair(code=new, machine='m-2', name='ПК-02')
        self.assertEqual(Computer.objects.count(), 2)

    # pairing

    def test_pair_and_pair_again(self):
        first = self.pair()
        self.assertEqual(first['name'], 'ПК-01')
        computer = Computer.objects.get()
        self.assertEqual(computer.owner, self.teacher.profile)
        self.assertNotEqual(computer.token_hash, first['token'])
        again = self.pair(name='ПК-02')
        self.assertEqual(again['id'], first['id'])
        self.assertEqual(Computer.objects.count(), 1)
        self.assertEqual(self.agent('post', 'pc_api_poll', first['token'], {}).status_code, 401)
        self.poll(again['token'])

    def test_pair_errors(self):
        self.assertEqual(self.pair(code='000000', status=400)['error'], 'Неверный код')
        self.assertIn('error', self.pair(code='12ab', status=400))
        self.assertEqual(self.pair(name=' ', status=400)['error'], 'Введите имя компьютера')
        self.plain.profile.teacher_rights = ['problems']
        self.plain.profile.save()
        self.assertIn('доступа', self.pair(code=logic.code_for(self.plain.profile), status=400)['error'])

    def test_pair_attempts_are_limited(self):
        for _ in range(logic.PAIR_TRIES_PER_MINUTE):
            self.pair(code='000000', status=400)
        self.assertIn('Подождите', self.pair(status=429)['error'])

    def test_many_wrong_codes_pause_pairing(self):
        for _ in range(logic.PAIR_FAILS_BEFORE_PAUSE):
            logic.pair_failed()
        self.pair(status=429)

    # polling

    def test_poll_updates_the_computer(self):
        token = self.pair()['token']
        answer = self.poll(token, user='ivanov', os='Windows 10', version='1.0.1', lan='192.168.1.5',
                           screen=[1920, 1080], locked=False, done=[])
        self.assertEqual(answer, {'interval': logic.IDLE_INTERVAL, 'watched': False, 'thumb': 0, 'live': None,
                                  'locked': False, 'commands': []})
        computer = Computer.objects.get()
        self.assertEqual((computer.user_name, computer.os, computer.version, computer.lan_ip, computer.screen),
                         ('ivanov', 'Windows 10', '1.0.1', '192.168.1.5', '1920x1080'))
        self.assertIsNotNone(computer.last_seen)
        self.assertEqual(logic.online_ids([computer]), {computer.id})

    def test_bad_token(self):
        self.assertEqual(self.agent('post', 'pc_api_poll', 'nope', {}).status_code, 401)
        self.assertEqual(self.client.post(reverse('pc_api_poll'), '{}', content_type='application/json').status_code,
                         401)

    def test_watching_makes_computers_poll_often_and_send_thumbnails(self):
        token = self.pair()['token']
        self.client.force_login(self.teacher)
        self.client.post(reverse('pc_watch'))
        answer = self.poll(token)
        self.assertEqual((answer['interval'], answer['watched'], answer['thumb']),
                         (logic.WATCHED_INTERVAL, True, logic.THUMB_INTERVAL))
        other = self.pair(code=logic.code_for(self.other.profile), machine='m-2')['token']
        self.assertFalse(self.poll(other)['watched'])

    def test_lock_is_a_state(self):
        token = self.pair()['token']
        computer = Computer.objects.get()
        self.assertEqual(self.act(self.teacher, action='lock', ids=[computer.id]).status_code, 200)
        self.assertTrue(self.poll(token)['locked'])
        self.assertTrue(self.poll(token)['locked'])
        self.act(self.teacher, action='unlock')     # no ids: every computer of the teacher
        self.assertFalse(self.poll(token)['locked'])
        self.assertEqual(list(PcAction.objects.values_list('kind', flat=True).order_by('id')), ['lock', 'unlock'])

    def test_commands_come_until_done(self):
        token = self.pair()['token']
        self.act(self.teacher, action='message', text='Начинаем', full=True)
        self.act(self.teacher, action='clipboard', text='print(1)')
        commands = self.poll(token)['commands']
        self.assertEqual([(c['kind'], c['text']) for c in commands],
                         [('message', 'Начинаем'), ('clipboard', 'print(1)')])
        self.assertTrue(commands[0]['full'])
        self.assertEqual(len(self.poll(token)['commands']), 2)
        self.assertEqual(self.poll(token, done=[commands[0]['id']])['commands'], [commands[1]])
        self.assertEqual(self.poll(token, done=[commands[1]['id']])['commands'], [])
        self.assertEqual(self.act(self.teacher, action='message', text='  ').status_code, 400)

    def test_shutdown_and_restart_go_once_to_computers_that_are_on(self):
        token = self.pair()['token']
        off = self.pair(name='ПК-02', machine='m-2')['token']
        self.poll(token)
        on, gone = Computer.objects.get(machine='m-1'), Computer.objects.get(machine='m-2')
        cache.delete('pc:seen:%d' % gone.id)
        answer = self.act(self.teacher, action='shutdown', ids=[on.id, gone.id])
        self.assertEqual(answer.json(), {'ok': True, 'count': 1})
        self.assertEqual([(c['kind'], c['mode']) for c in self.poll(token)['commands']], [('power', 'shutdown')])
        self.assertEqual(self.poll(token)['commands'], [])      # never twice, even without «done»
        self.assertEqual(self.poll(off)['commands'], [])        # it was off: nothing waits for it
        self.act(self.teacher, action='restart', ids=[on.id])
        PcCommand.objects.update(created=timezone.now() - timezone.timedelta(seconds=logic.POWER_SECONDS + 5))
        self.assertEqual(self.poll(token)['commands'], [])      # too old: a computer back tomorrow stays on
        self.assertEqual(PcCommand.objects.count(), 0)
        cache.delete('pc:seen:%d' % on.id)
        cache.delete('pc:seen:%d' % gone.id)
        self.assertEqual(self.act(self.teacher, action='restart').status_code, 400)
        self.assertEqual(list(PcAction.objects.values_list('kind', flat=True).order_by('id')), ['shutdown', 'restart'])

    def test_wake_goes_through_a_computer_that_is_on_in_the_same_network(self):
        tokens = [self.pair(name='ПК-%d' % i, machine='m-%d' % i)['token'] for i in range(1, 5)]
        nets = [('AA-BB-CC-DD-EE-01', '192.168.1.0/24', '1.1.1.1'), ('aa:bb:cc:dd:ee:02', '192.168.1.0/24', '1.1.1.1'),
                ('AA:BB:CC:DD:EE:03', '192.168.1.0/24', '2.2.2.2'), ('AA:BB:CC:DD:EE:04', '10.0.0.0/8', '1.1.1.1')]
        for token, (mac, net, wan) in zip(tokens, nets):
            self.poll(token, mac=mac, net=net, wan=wan)
        pcs = list(Computer.objects.order_by('machine'))
        self.assertEqual((pcs[0].mac, pcs[0].net, pcs[0].wan_ip), ('AA:BB:CC:DD:EE:01', '192.168.1.0/24', '1.1.1.1'))
        self.assertEqual(pcs[1].mac, 'AA:BB:CC:DD:EE:02')
        # ПК-1 and ПК-3 go off. ПК-2 shares ПК-1's network and router; ПК-3's twin network is at another school.
        for pc in (pcs[0], pcs[2]):
            cache.delete('pc:seen:%d' % pc.id)
        answer = self.act(self.teacher, action='wake').json()
        self.assertEqual(answer, {'ok': True, 'count': 1, 'off': 2, 'nopath': ['ПК-3']})
        relay = self.poll(tokens[1], mac=nets[1][0], net=nets[1][1], wan=nets[1][2])['commands']
        self.assertEqual([(c['kind'], c['macs'], c['net']) for c in relay], [('wake', ['AA:BB:CC:DD:EE:01'], '192.168.1.0/24')])
        self.assertEqual(self.poll(tokens[1], wan='1.1.1.1')['commands'], [])
        self.assertEqual(self.poll(tokens[3], wan='1.1.1.1')['commands'], [])
        self.assertEqual(PcAction.objects.filter(kind='wake').count(), 2)

    def test_leaving_the_page_puts_computers_back_to_the_rare_poll_at_once(self):
        token = self.pair()['token']
        self.client.force_login(self.teacher)
        self.client.post(reverse('pc_watch'), {'room': 'all'})
        self.assertEqual(self.poll(token)['interval'], logic.WATCHED_INTERVAL)
        self.client.post(reverse('pc_watch'), {'room': 'all', 'leave': '1'})
        answer = self.poll(token)
        self.assertEqual((answer['interval'], answer['watched'], answer['thumb']), (logic.IDLE_INTERVAL, False, 0))

    def test_an_idle_poll_asks_the_database_nothing_about_commands(self):
        token = self.pair()['token']
        self.poll(token)
        computer = Computer.objects.get()
        with self.assertNumQueries(0):
            self.assertEqual(logic.pending_commands(computer), [])
        self.act(self.teacher, action='message', text='Начинаем')
        self.assertEqual([c['kind'] for c in self.poll(token)['commands']], ['message'])

    def test_versions_are_shown_and_old_programs_marked(self):
        token = self.pair()['token']
        self.poll(token, version='1.0.6', update_error='сеть: время ожидания')
        old = self.pair(name='ПК-02', machine='m-2')['token']
        self.poll(old, version='1.0.0')
        cache.set('pc:release', {'version': '1.0.11', 'url': 'u', 'sha256': 'a' * 64, 'size': 1}, 600)
        self.client.force_login(self.teacher)
        state = self.client.get(reverse('pc_state')).json()
        self.assertEqual(state['latest'], '1.0.11')
        rows = {c['name']: (c['version'], c['update'], c['update_error']) for c in state['computers']}
        self.assertEqual(rows, {'ПК-01': ('1.0.6', 'old', 'сеть: время ожидания'), 'ПК-02': ('1.0.0', 'manual', '')})
        self.poll(token, version='1.0.11', update_error='')
        state = self.client.get(reverse('pc_state')).json()
        self.assertEqual([c['update'] for c in state['computers'] if c['name'] == 'ПК-01'], [''])
        self.assertEqual([c['update_error'] for c in state['computers'] if c['name'] == 'ПК-01'], [''])

    def test_mac_and_network_are_checked(self):
        self.assertEqual(logic.clean_mac('00-1a-2B-3c-4d-5e'), '00:1A:2B:3C:4D:5E')
        for bad in ('', '00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF', '00:1A:2B:3C:4D', 'zz:1A:2B:3C:4D:5E', 1):
            self.assertEqual(logic.clean_mac(bad), '')
        self.assertEqual(logic.clean_net('192.168.1.0/24'), '192.168.1.0/24')
        for bad in ('192.168.1.0', '300.1.1.0/24', '10.0.0.0/4', '10.0.0.0/32', 'x'):
            self.assertEqual(logic.clean_net(bad), '')

    def test_other_teacher_cannot_touch(self):
        self.pair()
        computer = Computer.objects.get()
        self.assertEqual(self.act(self.other, action='lock', ids=[computer.id]).status_code, 400)
        self.assertEqual(self.act(self.other, action='lock', ids=[computer.id], owner='teacher').status_code, 404)
        self.assertFalse(Computer.objects.get().locked)
        self.client.force_login(self.other)
        for name in ('pc_view', 'pc_thumb', 'pc_frame'):
            self.assertEqual(self.client.get(reverse(name, args=[computer.id])).status_code, 404, name)
        self.assertEqual(self.client.post(reverse('pc_input', args=[computer.id]), '{}',
                                          content_type='application/json').status_code, 404)
        self.assertEqual(self.client.get(reverse('pc_state') + '?owner=teacher').status_code, 404)
        self.assertEqual(self.client.get(reverse('pc_state')).json()['computers'], [])

    def test_teacher_losing_the_right_loses_control(self):
        self.pair()
        computer = Computer.objects.get()
        self.teacher.profile.teacher_rights = ['problems']
        self.teacher.profile.save()
        self.assertEqual(self.act(self.teacher, action='lock', ids=[computer.id]).status_code, 404)
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse('pc_view', args=[computer.id])).status_code, 404)

    def test_rename_move_delete(self):
        token = self.pair()['token']
        computer = Computer.objects.get()
        self.client.force_login(self.teacher)
        group = self.client.post(reverse('pc_group'), {'name': 'Группа 12'}).json()
        self.client.logout()
        self.act(self.teacher, action='rename', ids=[computer.id], name='Первый')
        self.act(self.teacher, action='move', ids=[computer.id], to=group['id'])
        computer.refresh_from_db()
        self.assertEqual((computer.name, computer.group_id), ('Первый', group['id']))
        self.client.force_login(self.teacher)
        state = self.client.get(reverse('pc_state')).json()
        self.assertEqual(state['groups'],
                         [{'id': group['id'], 'name': 'Группа 12', 'total': 1, 'online': 0, 'share': []}])
        self.assertEqual(state['computers'][0]['group'], group['id'])
        self.client.post(reverse('pc_group'), {'id': group['id'], 'delete': '1'})
        self.assertFalse(PcGroup.objects.exists())
        computer.refresh_from_db()
        self.assertIsNone(computer.group_id)
        self.client.logout()
        self.act(self.teacher, action='delete', ids=[computer.id])
        self.assertFalse(Computer.objects.exists())
        self.assertEqual(self.agent('post', 'pc_api_poll', token, {}).status_code, 401)
        self.assertTrue(PcAction.objects.filter(kind='delete', computer_name='Первый').exists())

    # files and screenshots

    def test_file_goes_only_to_chosen_computers(self):
        first = self.pair()['token']
        second = self.pair(machine='m-2', name='ПК-02')['token']
        computer = Computer.objects.get(name='ПК-01')
        self.client.force_login(self.teacher)
        response = self.client.post(reverse('pc_file'), {
            'file': SimpleUploadedFile('задание.txt', b'hello'), 'ids': [computer.id]})
        self.assertEqual(response.status_code, 200, response.content)
        command = self.poll(first)['commands'][0]
        self.assertEqual((command['kind'], command['name'], command['size']), ('file', 'задание.txt', 5))
        self.assertEqual(self.poll(second)['commands'], [])
        download = self.agent('get', 'pc_api_file', first, args=[command['file']])
        self.assertEqual(download.status_code, 200)
        self.assertEqual(b''.join(download.streaming_content), b'hello')
        self.assertEqual(self.agent('get', 'pc_api_file', second, args=[command['file']]).status_code, 404)
        self.assertEqual(PcFile.objects.get().computers.count(), 1)

    def test_thumbnail(self):
        token = self.pair()['token']
        computer = Computer.objects.get()
        self.assertEqual(self.agent('post', 'pc_api_thumb', token, JPEG, content_type='image/jpeg').status_code, 204)
        self.assertEqual(self.agent('post', 'pc_api_thumb', token, b'GIF89a',
                                    content_type='image/jpeg').status_code, 400)
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse('pc_thumb', args=[computer.id])).content, JPEG)
        self.assertTrue(self.client.get(reverse('pc_state')).json()['computers'][0]['thumb'])

    # live control

    def test_live_session(self):
        token = self.pair()['token']
        computer = Computer.objects.get()
        self.assertIsNone(self.poll(token)['live'])
        self.client.force_login(self.teacher)
        page = self.client.get(reverse('pc_view', args=[computer.id]))
        self.assertEqual(page.status_code, 200)
        html = page.content.decode()
        # The direct link is offered first; on a phone the keys and the touch modes are there.
        self.assertIn(reverse('pc_rtc', args=[computer.id]), html)
        self.assertIn('computers/touch.js', html)
        self.assertIn('id="pcv-panel"', html)
        self.assertNotIn('просматривается', html)
        first = self.client.get(reverse('pc_frame', args=[computer.id]) + '?since=0')
        self.assertEqual(first.status_code, 204)
        live = self.poll(token)['live']
        self.assertEqual(live['fps'], logic.LIVE_FPS)
        self.assertEqual(self.poll(token)['interval'], logic.WATCHED_INTERVAL)
        frame = reverse('pc_api_frame')
        answer = self.agent('post', 'pc_api_frame', token, tile(0, 0, 128, 128) + tile(128, 0, 64, 128),
                            query='?session=%s&w=192&h=128' % live['session'], content_type='application/octet-stream')
        self.assertEqual(answer.json(), {'live': True, 'key': True, 'events': []}, frame)
        got = self.client.get(reverse('pc_frame', args=[computer.id]) + '?since=0')
        self.assertEqual(got.status_code, 200)
        self.assertEqual(got['X-Screen'], '192x128')
        self.assertEqual(got['X-Seq'], '2')
        self.assertEqual([t[:4] for t in logic.parse_tiles(got.content)], [(0, 0, 128, 128), (128, 0, 64, 128)])
        self.client.post(reverse('pc_input', args=[computer.id]), json.dumps({'events': [
            {'t': 'move', 'x': 10, 'y': 20}, {'t': 'key', 'k': 'KeyA', 'd': True}, {'t': 'bad'},
            {'t': 'key', 'k': '<script>', 'd': True}, {'t': 'cad'}]}), content_type='application/json')
        answer = self.agent('post', 'pc_api_frame', token, tile(0, 0, 128, 128, b'\xff\xd8new'),
                            query='?session=%s&w=192&h=128' % live['session'], content_type='application/octet-stream')
        self.assertEqual(answer.json(), {'live': True, 'key': False, 'events': [
            {'t': 'move', 'x': 10, 'y': 20}, {'t': 'key', 'k': 'KeyA', 'd': True}, {'t': 'cad'}]})
        changed = self.client.get(reverse('pc_frame', args=[computer.id]) + '?since=2')
        self.assertEqual([t[4] for t in logic.parse_tiles(changed.content)], [b'\xff\xd8new'])
        self.assertEqual(self.client.get(reverse('pc_frame', args=[computer.id]) + '?since=3').status_code, 204)
        wrong = self.agent('post', 'pc_api_frame', token, b'', query='?session=other&w=1&h=1',
                           content_type='application/octet-stream')
        self.assertEqual(wrong.json(), {'live': False})
        broken = self.agent('post', 'pc_api_frame', token, b'\x01\x02', query='?session=%s&w=1&h=1' % live['session'],
                            content_type='application/octet-stream')
        self.assertEqual(broken.status_code, 400)
        self.client.post(reverse('pc_stop', args=[computer.id]))
        self.assertIsNone(self.poll(token)['live'])

    def test_tiles_codec(self):
        tiles = [(0, 0, 128, 128, b'a'), (1280, 640, 32, 16, b'bcd')]
        self.assertEqual(logic.parse_tiles(logic.pack_tiles(tiles)), tiles)
        self.assertEqual(logic.pack_tiles([(1, 2, 3, 4, b'x')]), b'\x01\x00\x02\x00\x03\x00\x04\x00\x01\x00\x00\x00x')
        with self.assertRaises(ValueError):
            logic.parse_tiles(b'\x01\x00\x02\x00\x03\x00\x04\x00\x09\x00\x00\x00x')
        self.assertEqual(logic.clean_event({'t': 'move', 'x': -5, 'y': 99999}), {'t': 'move', 'x': 0, 'y': 65535})
        self.assertIsNone(logic.clean_event({'t': 'down', 'b': 7}))
        self.assertEqual(logic.clean_event({'t': 'wheel', 'd': 99999}), {'t': 'wheel', 'd': 1200})

    # the developer

    def test_developer_sees_and_manages_everybody(self):
        self.pair()
        computer = Computer.objects.get()
        self.client.force_login(self.dev)
        page = self.client.get(reverse('pc_all'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'teacher')
        self.assertEqual(self.client.get(reverse('pc_index') + '?owner=teacher').status_code, 200)
        self.assertEqual(self.client.get(reverse('pc_state') + '?owner=teacher').json()['computers'][0]['id'],
                         computer.id)
        self.client.logout()
        self.assertEqual(self.act(self.dev, action='lock', owner='teacher').status_code, 200)
        self.assertTrue(Computer.objects.get().locked)
        record = PcAction.objects.get(kind='lock')
        self.assertEqual((record.actor, record.owner), (self.dev.profile, self.teacher.profile))
        self.assertTrue(ActivityLog.objects.filter(model='Computer', object_id=str(computer.id)).exists())
        for user in (self.teacher, self.admin):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('pc_all')).status_code, 404, user.username)

    def test_admin_block_is_for_developers(self):
        self.pair()
        url = reverse('admin:judge_computer_changelist')
        self.client.force_login(self.dev)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.get(reverse('admin:index')), 'Олимп Класс')
        self.assertTrue(ActivityLog.objects.filter(model='Computer', action='view').exists())
        self.client.force_login(self.admin)
        self.assertNotEqual(self.client.get(url).status_code, 200)
        self.assertNotContains(self.client.get(reverse('admin:index')), 'Олимп Класс')

    def test_commands_vanish_with_the_computer(self):
        token = self.pair()['token']
        self.act(self.teacher, action='message', text='x')
        self.assertEqual(PcCommand.objects.count(), 1)
        self.act(self.teacher, action='delete')
        self.assertEqual(PcCommand.objects.count(), 0)
        self.assertEqual(self.agent('post', 'pc_api_thumb', token, JPEG, content_type='image/jpeg').status_code, 401)

    def test_file_behind_nginx(self):
        token = self.pair()['token']
        self.client.force_login(self.teacher)
        self.client.post(reverse('pc_file'), {'file': SimpleUploadedFile('a b.txt', b'x')})
        command = self.poll(token)['commands'][0]
        response = self.client.get(reverse('pc_api_file', args=[command['file']]), HTTP_AUTHORIZATION='Bearer ' + token,
                                   HTTP_X_OLYMP_ACCEL='1')
        self.assertTrue(response['X-Accel-Redirect'].startswith('/internal/pc-files/'))
        self.assertIn('attachment', response['Content-Disposition'])

    # updates of the program

    RELEASE = {
        'tag_name': 'klass-1.0.7',
        'assets': [{'name': 'OlympKlass.exe', 'size': 5000, 'digest': 'sha256:' + 'ab' * 32,
                    'browser_download_url': 'https://github.com/samat90/olymp.oshsu.kg/releases/download/'
                                            'klass-1.0.7/OlympKlass.exe'}],
    }

    def test_release_is_read_from_github_answer(self):
        release = logic.read_release(self.RELEASE)
        self.assertEqual(release['version'], '1.0.7')
        self.assertEqual(release['sha256'], 'ab' * 32)
        self.assertEqual(release['size'], 5000)
        self.assertIsNone(logic.read_release({'tag_name': 'klass-8ce9eb913', 'assets': self.RELEASE['assets']}))
        bad = json.loads(json.dumps(self.RELEASE))
        bad['assets'][0]['browser_download_url'] = 'https://evil.test/OlympKlass.exe'
        self.assertIsNone(logic.read_release(bad))
        bad = json.loads(json.dumps(self.RELEASE))
        del bad['assets'][0]['digest']
        self.assertIsNone(logic.read_release(bad))
        self.assertEqual(logic.parse_version('1.0.12'), (1, 0, 12))
        self.assertIsNone(logic.parse_version('1.0'))

    def test_poll_offers_a_newer_program_in_its_turn(self):
        token = self.pair()['token']
        computer = Computer.objects.get()
        turn = computer.id % logic.UPDATE_GROUPS * logic.UPDATE_WINDOW
        with mock.patch.object(logic, 'fetch_release', return_value=logic.read_release(self.RELEASE)) as fetch, \
                mock.patch.object(logic.time, 'time', return_value=turn + 10.0):
            self.assertEqual(self.poll(token, version='1.0.6')['update']['version'], '1.0.7')
            self.assertNotIn('update', self.poll(token, version='1.0.7'))
            self.assertNotIn('update', self.poll(token, version='1.0.8'))
            self.assertEqual(fetch.call_count, 1)      # GitHub is asked once, then the cache answers
        with mock.patch.object(logic, 'fetch_release', return_value=logic.read_release(self.RELEASE)), \
                mock.patch.object(logic.time, 'time', return_value=turn + logic.UPDATE_WINDOW + 10.0):
            self.assertNotIn('update', self.poll(token, version='1.0.6'))   # not this computer's turn

    def test_github_down_does_not_break_the_poll(self):
        token = self.pair()['token']
        with mock.patch.object(logic, 'fetch_release', side_effect=OSError('down')) as fetch:
            for i in range(logic.UPDATE_GROUPS):
                with mock.patch.object(logic.time, 'time', return_value=i * logic.UPDATE_WINDOW + 1.0):
                    self.assertNotIn('update', self.poll(token, version='1.0.0'))
            self.assertEqual(fetch.call_count, 1)

    def test_version_for_the_teacher_copy(self):
        with mock.patch.object(logic, 'fetch_release', return_value=logic.read_release(self.RELEASE)):
            self.assertEqual(self.client.get(reverse('pc_api_version')).json()['version'], '1.0.7')
        cache.clear()
        with mock.patch.object(logic, 'fetch_release', return_value=None):
            self.assertEqual(self.client.get(reverse('pc_api_version')).json(), {})

    # nothing piles up

    def test_commands_of_a_computer_that_stays_off_are_capped(self):
        self.pair()
        computer = Computer.objects.get()
        for i in range(logic.MAX_PENDING + 10):
            logic.add_command(computer, 'message', text=str(i))
        texts = [c.payload['text'] for c in PcCommand.objects.order_by('id')]
        self.assertEqual(len(texts), logic.MAX_PENDING)
        self.assertEqual(texts[-1], str(logic.MAX_PENDING + 9))

    def test_cleanup_removes_old_files_commands_and_log(self):
        import os
        from django.core.files.storage import default_storage
        from django.core.management import call_command
        from django.utils import timezone
        self.pair()
        computer = Computer.objects.get()
        self.client.force_login(self.teacher)
        self.client.post(reverse('pc_file'), {'file': SimpleUploadedFile('old.txt', b'old')})
        self.client.post(reverse('pc_file'), {'file': SimpleUploadedFile('new.txt', b'new')})
        old_file = PcFile.objects.get(name='old.txt')
        path = old_file.file.path
        week_ago = timezone.now() - timezone.timedelta(days=logic.FILE_DAYS + 1)
        PcFile.objects.filter(pk=old_file.pk).update(created=week_ago)
        PcCommand.objects.filter(payload__name='old.txt').update(created=week_ago)
        PcAction.objects.create(computer=computer, computer_name='ПК-01', owner=self.teacher.profile,
                                actor=self.teacher.profile, kind='lock')
        PcAction.objects.update(created=timezone.now() - timezone.timedelta(days=logic.ACTION_DAYS + 1))
        stray = default_storage.path('pc-files/202601/stray.bin')
        os.makedirs(os.path.dirname(stray), exist_ok=True)
        with open(stray, 'wb') as f:
            f.write(b'x')
        os.utime(stray, (1, 1))
        call_command('pc_cleanup', stdout=open(os.devnull, 'w'))
        self.assertEqual(list(PcFile.objects.values_list('name', flat=True)), ['new.txt'])
        self.assertFalse(os.path.exists(path))
        self.assertFalse(os.path.exists(stray))
        self.assertTrue(os.path.exists(PcFile.objects.get().file.path))
        self.assertEqual([c.payload['name'] for c in PcCommand.objects.all()], ['new.txt'])
        self.assertFalse(PcAction.objects.exists())

    def test_files_of_a_teacher_have_a_limit(self):
        self.pair()
        self.client.force_login(self.teacher)
        with mock.patch.object(logic, 'FILES_QUOTA', 10):
            self.assertEqual(self.client.post(reverse('pc_file'), {
                'file': SimpleUploadedFile('a.txt', b'123456')}).status_code, 200)
            response = self.client.post(reverse('pc_file'), {'file': SimpleUploadedFile('b.txt', b'123456')})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PcFile.objects.count(), 1)

    # groups

    def test_open_room_loads_only_its_computers(self):
        self.pair()
        self.pair(machine='m-2', name='ПК-02')
        first, second = Computer.objects.order_by('id')
        self.client.force_login(self.teacher)
        room = self.client.post(reverse('pc_group'), {'name': 'Академия Купуева'}).json()
        self.client.logout()
        self.act(self.teacher, action='move', ids=[first.id], to=room['id'])
        self.client.force_login(self.teacher)
        state = self.client.get(reverse('pc_state') + '?room=%d' % room['id']).json()
        self.assertEqual(state['room'], str(room['id']))
        self.assertEqual([c['name'] for c in state['computers']], ['ПК-01'])
        self.assertEqual((state['total'], state['none']['total'], state['groups'][0]['total']), (2, 1, 1))
        state = self.client.get(reverse('pc_state') + '?room=none').json()
        self.assertEqual([c['name'] for c in state['computers']], ['ПК-02'])
        self.assertEqual(len(self.client.get(reverse('pc_state')).json()['computers']), 2)
        # A group of another teacher, or one that is gone, opens «Все».
        alien = PcGroup.objects.create(owner=self.other.profile, name='Чужой')
        state = self.client.get(reverse('pc_state') + '?room=%d' % alien.id).json()
        self.assertEqual((state['room'], len(state['computers'])), ('all', 2))
        self.client.logout()
        self.assertEqual(self.act(self.teacher, action='move', ids=[second.id], to=alien.id).status_code, 404)
        self.act(self.teacher, action='move', ids=[first.id], to='none')
        first.refresh_from_db()
        self.assertIsNone(first.group_id)
        self.assertTrue(PcAction.objects.filter(kind='move').exists())

    def test_only_the_open_room_is_watched(self):
        first = self.pair()['token']
        second = self.pair(machine='m-2', name='ПК-02')['token']
        computer = Computer.objects.get(name='ПК-01')
        self.client.force_login(self.teacher)
        room = self.client.post(reverse('pc_group'), {'name': 'ОшГУ'}).json()
        self.client.logout()
        self.act(self.teacher, action='move', ids=[computer.id], to=room['id'])
        self.client.force_login(self.teacher)
        self.client.post(reverse('pc_watch'), {'room': str(room['id'])})
        self.assertEqual((self.poll(first)['thumb'], self.poll(second)['thumb']), (logic.THUMB_INTERVAL, 0))
        self.assertEqual(self.poll(second)['interval'], logic.IDLE_INTERVAL)
        cache.clear()
        self.client.post(reverse('pc_watch'), {'room': 'none'})
        self.assertEqual((self.poll(first)['thumb'], self.poll(second)['thumb']), (0, logic.THUMB_INTERVAL))
        cache.clear()
        self.client.post(reverse('pc_watch'), {'room': 'all'})
        self.assertTrue(self.poll(first)['watched'] and self.poll(second)['watched'])

    def test_rooms_of_a_teacher_have_a_limit_and_none_are_made_by_themselves(self):
        self.assertFalse(PcGroup.objects.exists())
        self.client.force_login(self.teacher)
        self.client.get(reverse('pc_index'))
        self.assertFalse(PcGroup.objects.exists())
        with mock.patch.object(logic, 'MAX_ROOMS', 1):
            self.assertEqual(self.client.post(reverse('pc_group'), {'name': 'A'}).status_code, 200)
            self.assertEqual(self.client.post(reverse('pc_group'), {'name': 'B'}).status_code, 400)

    # a group shared with other teachers

    def share_group(self):
        """teacher's group «Академия» with ПК-01 in it, shared with teacher2; ПК-02 stays outside."""
        first = self.pair()['token']
        second = self.pair(machine='m-2', name='ПК-02')['token']
        computer = Computer.objects.get(name='ПК-01')
        self.client.force_login(self.teacher)
        group = self.client.post(reverse('pc_group'), {'name': 'Академия'}).json()
        self.client.logout()
        self.act(self.teacher, action='move', ids=[computer.id], to=group['id'])
        self.client.force_login(self.teacher)
        answer = self.client.post(reverse('pc_share'), {'id': group['id'], 'username': 'teacher2'}).json()
        self.assertEqual([p['username'] for p in answer['share']], ['teacher2'])
        self.client.logout()
        return first, second, computer, group

    def test_shared_group_appears_for_the_other_teacher(self):
        first, second, computer, group = self.share_group()
        self.client.force_login(self.other)
        state = self.client.get(reverse('pc_state')).json()
        shared = [g for g in state['groups'] if g.get('shared')]
        self.assertEqual([(g['id'], g['name'], g['total']) for g in shared], [(group['id'], 'Академия', 1)])
        self.assertEqual(state['computers'], [])          # «Все» is the teacher's own computers
        state = self.client.get(reverse('pc_state') + '?room=%d' % group['id']).json()
        self.assertEqual([(c['name'], c['mine']) for c in state['computers']], [('ПК-01', False)])
        self.assertEqual(self.client.get(reverse('pc_view', args=[computer.id])).status_code, 200)
        other_pc = Computer.objects.get(name='ПК-02')
        self.assertEqual(self.client.get(reverse('pc_view', args=[other_pc.id])).status_code, 404)

    def test_shared_teacher_locks_and_sends_but_does_not_rename_move_or_delete(self):
        first, second, computer, group = self.share_group()
        other_pc = Computer.objects.get(name='ПК-02')
        self.assertEqual(self.act(self.other, action='lock', ids=[computer.id]).status_code, 200)
        computer.refresh_from_db()
        self.assertEqual((computer.locked, computer.locked_by), (True, self.other.profile))
        self.assertEqual(self.act(self.other, action='message', ids=[computer.id], text='Привет').status_code, 200)
        self.assertEqual(self.poll(first)['commands'][0]['text'], 'Привет')
        # Not the computers outside the group, and not what only the owner does.
        self.assertEqual(self.act(self.other, action='lock', ids=[other_pc.id]).status_code, 400)
        for kind, extra in (('rename', {'name': 'X'}), ('move', {'to': 'none'}), ('delete', {})):
            self.assertEqual(self.act(self.other, action=kind, ids=[computer.id], **extra).status_code, 400, kind)
        self.assertTrue(Computer.objects.filter(pk=computer.pk, name='ПК-01', group_id=group['id']).exists())
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse('pc_group'), {'id': group['id'], 'name': 'Моя'}).status_code, 404)
        self.assertEqual(self.client.post(reverse('pc_share'), {'id': group['id'], 'username': 'teacher3'}).status_code,
                         404)
        # The owner sees who locked it; every action is in the log with the teacher who did it.
        self.client.force_login(self.teacher)
        state = self.client.get(reverse('pc_state') + '?room=%d' % group['id']).json()
        self.assertEqual(state['computers'][0]['locked_by'], self.other.profile.display_name)
        self.assertEqual(set(PcAction.objects.filter(actor=self.other.profile).values_list('kind', flat=True)),
                         {'lock', 'message'})
        self.assertFalse(ActivityLog.objects.exists())   # teachers at a shared group are not the developer log

    def test_watching_a_shared_group_wakes_its_computers(self):
        first, second, computer, group = self.share_group()
        self.client.force_login(self.other)
        self.client.post(reverse('pc_watch'), {'room': str(group['id'])})
        self.assertEqual((self.poll(first)['thumb'], self.poll(second)['thumb']), (logic.THUMB_INTERVAL, 0))
        alien = PcGroup.objects.create(owner=self.teacher.profile, name='Закрытая')
        self.assertEqual(self.client.post(reverse('pc_watch'), {'room': str(alien.id)}).status_code, 404)

    def test_access_is_given_only_to_teachers_with_the_right_and_taken_back(self):
        first, second, computer, group = self.share_group()
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.post(reverse('pc_share'), {'id': group['id'], 'username': 'teacher3'}).status_code,
                         400)
        self.assertEqual(self.client.post(reverse('pc_share'), {'id': group['id'], 'username': 'nobody'}).status_code,
                         400)
        answer = self.client.post(reverse('pc_share'),
                                  {'id': group['id'], 'username': 'teacher2', 'remove': '1'}).json()
        self.assertEqual(answer['share'], [])
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('pc_view', args=[computer.id])).status_code, 404)
        self.assertFalse([g for g in self.client.get(reverse('pc_state')).json()['groups'] if g.get('shared')])

    def test_screen_open_by_another_teacher_is_shown(self):
        first, second, computer, group = self.share_group()
        self.client.force_login(self.other)
        self.client.get(reverse('pc_frame', args=[computer.id]) + '?since=0')
        self.client.force_login(self.teacher)
        state = self.client.get(reverse('pc_state') + '?room=%d' % group['id']).json()
        self.assertEqual(state['computers'][0]['live_by'], self.other.profile.display_name)

    # the teacher's program: sign-in through the site, then its key in "Authorization: Teacher"

    def app_sign_in(self, user=None, name='Ноутбук'):
        start = self.client.post(reverse('pc_app_login'), json.dumps({'name': name}), content_type='application/json')
        self.assertEqual(start.status_code, 200, start.content)
        start = start.json()
        self.assertRegex(start['code'], r'^[A-Z2-9]{4}-[A-Z2-9]{4}$')
        self.assertIn(reverse('pc_app_allow', args=[start['code']]), start['url'])
        wait = self.client.post(reverse('pc_app_token'), json.dumps({'secret': start['secret']}),
                                content_type='application/json')
        self.assertEqual(wait.status_code, 202)
        self.client.force_login(user or self.teacher)
        page = self.client.get(reverse('pc_app_allow', args=[start['code']])).content.decode()
        self.assertIn(name, page)
        self.client.post(reverse('pc_app_allow', args=[start['code']]), {'allow': '1'})
        self.client.logout()
        done = self.client.post(reverse('pc_app_token'), json.dumps({'secret': start['secret']}),
                                content_type='application/json')
        self.assertEqual(done.status_code, 200, done.content)
        return done.json()

    def app(self, method, name, token, args=(), query='', **kwargs):
        call = getattr(self.client, method)
        return call(reverse(name, args=args) + query, HTTP_AUTHORIZATION='Teacher ' + token, **kwargs)

    def test_program_signs_in_through_the_site(self):
        answer = self.app_sign_in()
        self.assertEqual((answer['username'], answer['name']), ('teacher', self.teacher.profile.display_name))
        record = PcAppToken.objects.get()
        self.assertEqual(record.name, 'Ноутбук')
        self.assertNotEqual(record.key, answer['token'])
        me = self.app('get', 'pc_app_me', answer['token']).json()
        self.assertEqual((me['username'], me['code'], me['developer']),
                         ('teacher', logic.code_for(self.teacher.profile), False))
        # The key is given once.
        self.assertEqual(self.client.post(reverse('pc_app_token'), json.dumps({'secret': 'x'}),
                                          content_type='application/json').status_code, 410)

    def test_program_key_works_on_every_call_without_csrf(self):
        token = self.app_sign_in()['token']
        self.pair()
        computer = Computer.objects.get()
        csrf_client = self.client_class(enforce_csrf_checks=True)
        state = csrf_client.get(reverse('pc_state'), HTTP_AUTHORIZATION='Teacher ' + token).json()
        self.assertEqual([c['id'] for c in state['computers']], [computer.id])
        response = csrf_client.post(reverse('pc_action'), json.dumps({'action': 'lock', 'ids': [computer.id]}),
                                    content_type='application/json', HTTP_AUTHORIZATION='Teacher ' + token)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(Computer.objects.get().locked)
        group = csrf_client.post(reverse('pc_group'), {'name': 'Класс'}, HTTP_AUTHORIZATION='Teacher ' + token)
        self.assertEqual(group.status_code, 200)
        # The same POST with a cookie and no CSRF token is refused.
        csrf_client.force_login(self.teacher)
        self.assertEqual(csrf_client.post(reverse('pc_action'), json.dumps({'action': 'unlock'}),
                                          content_type='application/json').status_code, 403)
        self.assertTrue(Computer.objects.get().locked)

    def test_bad_or_revoked_key_and_lost_right(self):
        self.assertEqual(self.app('get', 'pc_state', 'nonsense').status_code, 401)
        token = self.app_sign_in()['token']
        self.assertEqual(self.app('post', 'pc_app_logout', token).json(), {'ok': True})
        self.assertFalse(PcAppToken.objects.exists())
        self.assertEqual(self.app('get', 'pc_state', token).status_code, 401)
        token = self.app_sign_in()['token']
        self.teacher.profile.teacher_rights = ['problems']
        self.teacher.profile.save()
        self.assertEqual(self.app('get', 'pc_state', token).status_code, 401)

    def test_allow_page_needs_the_right_and_cancel_and_expiry(self):
        start = self.client.post(reverse('pc_app_login'), json.dumps({'name': 'ПК'}),
                                 content_type='application/json').json()
        url = reverse('pc_app_allow', args=[start['code']])
        self.client.force_login(self.plain)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.teacher)
        self.assertIn('Вход отменён', self.client.post(url, {'cancel': '1'}).content.decode())
        self.assertIn('Код устарел', self.client.get(url).content.decode())
        self.assertEqual(self.client.post(reverse('pc_app_token'), json.dumps({'secret': start['secret']}),
                                          content_type='application/json').status_code, 410)
        self.assertFalse(PcAppToken.objects.exists())
        self.assertIn('Код устарел', self.client.get(reverse('pc_app_allow', args=['AAAA-BBBB'])).content.decode())

    def test_codes_are_limited_per_address(self):
        for _ in range(logic.APP_LOGIN_PER_MINUTE):
            self.assertEqual(self.client.post(reverse('pc_app_login'), '{}',
                                              content_type='application/json').status_code, 200)
        self.assertEqual(self.client.post(reverse('pc_app_login'), '{}', content_type='application/json').status_code,
                         429)

    def test_old_program_keys_are_cleaned(self):
        token = self.app_sign_in()['token']
        old = timezone.now() - timezone.timedelta(days=logic.APP_TOKEN_DAYS + 1)
        PcAppToken.objects.update(last_used=old)
        PcAppToken.objects.create(profile=self.teacher.profile, key='b' * 64, name='fresh')
        self.assertEqual(logic.cleanup()['tokens'], 1)
        self.assertEqual(list(PcAppToken.objects.values_list('name', flat=True)), ['fresh'])
        self.assertEqual(self.app('get', 'pc_state', token).status_code, 401)

    # the direct link: the site passes the offer and the answer

    OFFER = 'v=0\r\nm=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n'

    def test_direct_link_offer_and_answer(self):
        token = self.pair()['token']
        computer = Computer.objects.get()
        self.client.force_login(self.teacher)
        url = reverse('pc_rtc', args=[computer.id])
        offer = self.client.post(url, json.dumps({'sdp': self.OFFER, 'kind': 'live'}),
                                 content_type='application/json').json()['id']
        self.assertEqual(self.client.get(url + '?id=' + offer).status_code, 204)
        answer = self.poll(token)
        self.assertEqual(answer['rtc'], [{'id': offer, 'sdp': self.OFFER}])
        self.assertEqual(answer['interval'], logic.WATCHED_INTERVAL)    # an offer wakes the computer
        self.assertNotIn('rtc', self.poll(token))                        # given once
        self.assertEqual(self.agent('post', 'pc_api_rtc', token, {'id': offer, 'sdp': 'answer-sdp'}).status_code, 204)
        self.assertEqual(self.client.get(url + '?id=' + offer).json(), {'sdp': 'answer-sdp'})
        self.assertEqual(self.client.get(url + '?id=nope').status_code, 404)
        self.assertTrue(PcAction.objects.filter(kind='open').exists())
        # Still watching over the direct link: the tile shows who.
        self.assertEqual(self.client.post(url, json.dumps({'alive': True}), content_type='application/json').json(),
                         {'ok': True})
        self.assertEqual(logic.live_viewers([computer])[computer.id], self.teacher.profile.display_name)

    def test_direct_link_failure_limits_and_rights(self):
        token = self.pair()['token']
        computer = Computer.objects.get()
        url = reverse('pc_rtc', args=[computer.id])
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.post(url, json.dumps({'sdp': 'v=0 audio'}),
                                          content_type='application/json').status_code, 400)
        self.assertEqual(self.client.post(url, json.dumps({'sdp': self.OFFER + 'a' * logic.RTC_MAX_SDP}),
                                          content_type='application/json').status_code, 400)
        ids = [self.client.post(url, json.dumps({'sdp': self.OFFER, 'kind': 'thumb'}),
                                content_type='application/json').json()['id'] for _ in range(logic.RTC_MAX_OFFERS)]
        self.assertEqual(self.client.post(url, json.dumps({'sdp': self.OFFER}),
                                          content_type='application/json').status_code, 429)
        self.assertFalse(PcAction.objects.filter(kind='open').exists())
        self.assertEqual(len(self.poll(token)['rtc']), logic.RTC_MAX_OFFERS)
        self.assertEqual(self.agent('post', 'pc_api_rtc', token, {'id': ids[0], 'error': 'no network'}).status_code,
                         204)
        self.assertEqual(self.client.get(url + '?id=' + ids[0]).json(), {'error': 'no network'})
        # Another computer cannot answer for this one; another teacher cannot see it.
        other = self.pair(machine='m-2', name='ПК-02')['token']
        self.assertEqual(self.agent('post', 'pc_api_rtc', other, {'id': ids[1], 'sdp': 'x'}).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url, json.dumps({'sdp': self.OFFER}),
                                          content_type='application/json').status_code, 404)
