"""«Проекты»: the platform owner's pages and actions (judge/views/hosting/admin.py); service, sync, stats, lifetime and
Cloudflare are replaced by mocks."""
import datetime
import json
import os
import shutil
import tempfile
from unittest import mock

import requests
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import (HostedBuild, HostedDomain, HostedProject, HostingAgent, HostingConfig, HostingQuota,
                          Language, Profile, ProjectMetric)
from judge.utils.hosting import cloudflare, config
from judge.utils.hosting.rules import HostingError
from judge.views.hosting import admin as views

PEM = '-----BEGIN ' + 'RSA PRIVATE KEY-----\nMIIEow\n-----END ' + 'RSA PRIVATE KEY-----\n'  # a placeholder, not a key
TOKEN = 'cf_' + 'a' * 37


def make_profile(username, teacher=False, superuser=False):
    user = User.objects.create_user(username, '%s@example.invalid' % username, 'x')
    if superuser:
        user.is_superuser = user.is_staff = True
        user.save()
    return Profile.objects.create(user=user, language=Language.get_default_language(), is_teacher=teacher)


@override_settings(LANGUAGE_CODE='ru', OLYMP_DEVELOPERS=('boss',))
class AdminCase(TestCase):
    def setUp(self):
        cache.clear()
        config.forget()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        override = override_settings(OLYMP_SECRETS_FILE=os.path.join(folder, 'secrets.json'))
        override.enable()
        self.addCleanup(override.disable)
        self.service = self.patch('service')
        self.sync = self.patch('sync')
        self.stats = self.patch('stats')
        self.stats.dashboard.return_value = {}
        self.stats.vm_series.return_value = {'t': [], 'cpu': [], 'mem': [], 'disk': []}
        self.addCleanup(mock.patch.stopall)
        self.requests_get = mock.patch.object(views.requests, 'get', side_effect=requests.ConnectionError()).start()
        self.boss = make_profile('boss')
        self.student = make_profile('student')
        self.teacher = make_profile('teach', teacher=True)
        self.client.force_login(self.boss.user)

    def cf(self, name, **kw):
        return mock.patch.object(cloudflare, name, **kw).start()

    def patch(self, name):
        patcher = mock.patch.object(views, name)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def project(self, owner=None, slug='app', **kw):
        kw.setdefault('name', slug)
        return HostedProject.objects.create(owner=owner or self.student, slug=slug, **kw)

    def act(self, project, action, **data):
        response = self.client.post(reverse('hosting_admin_action'), dict(data, project=project.id, action=action))
        return response, response.json()


class PermissionsTest(AdminCase):
    PAGES = ('hosting_admin', 'hosting_admin_metrics', 'hosting_admin_projects', 'hosting_admin_users',
             'hosting_admin_queue', 'hosting_admin_settings', 'hosting_admin_agent')

    def test_only_developers(self):
        project = self.project()
        for who in (None, self.student, self.teacher, make_profile('admin', superuser=True)):
            self.client.logout()
            if who:
                self.client.force_login(who.user)
            for name in self.PAGES:
                self.assertEqual(self.client.get(reverse(name)).status_code, 404, (who, name))
            self.assertEqual(self.client.post(reverse('hosting_admin_action'),
                                              {'project': project.id, 'action': 'stop'}).status_code, 404)
            self.assertEqual(self.client.post(reverse('hosting_admin_user_action'),
                                              {'user': self.student.id, 'action': 'quota'}).status_code, 404)
            self.assertEqual(self.client.post(reverse('hosting_admin_settings'), {'action': 'save'}).status_code, 404)
        self.service.stop.assert_not_called()

    def test_developer_sees_every_page(self):
        for name in self.PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_methods(self):
        self.assertEqual(self.client.get(reverse('hosting_admin_action')).status_code, 405)
        self.assertEqual(self.client.get(reverse('hosting_admin_user_action')).status_code, 405)
        self.assertEqual(self.client.post(reverse('hosting_admin')).status_code, 405)

    def test_admin_home_link(self):
        superuser = make_profile('chief', superuser=True)
        boss = self.boss.user
        boss.is_staff = boss.is_superuser = True
        boss.save()
        html = self.client.get(reverse('admin:index')).content.decode()
        self.assertIn('href="%s"' % reverse('hosting_admin'), html)
        self.client.force_login(superuser.user)
        html = self.client.get(reverse('admin:index')).content.decode()
        self.assertNotIn('href="%s"' % reverse('hosting_admin'), html)


class DashboardTest(AdminCase):
    def test_figures_agent_and_tabs(self):
        project = self.project(slug='topapp')
        hog = self.project(owner=self.teacher, slug='cpuhog')

        def item(p, value):
            return {'id': p.id, 'slug': p.slug, 'name': p.name, 'owner': p.owner.user.username, 'value': value}
        self.stats.dashboard.return_value = {
            'projects': 7, 'users': 5, 'awake': 3, 'sleeping': 4,
            'builds': {'today_ok': 2, 'today_failed': 1, 'week_ok': 9, 'week_failed': 0},
            'top_visits': [item(project, 321)],
            'top_memory': [item(project, 200)],
            'top_cpu': [item(project, 12.5), item(hog, 80.0)],
            'warnings': [{'kind': 'disk', 'value': 91, 'text': 'Мало места на диске'}],
        }
        HostingAgent.objects.create(agent_id='vm', status=HostingAgent.ACTIVE, version='1.2', address='10.0.0.5',
                                    fingerprint='abcd', last_seen=timezone.now(), approved=timezone.now())
        html = self.client.get(reverse('hosting_admin')).content.decode()
        for text in ('Мало места на диске', '321', 'topapp', '>7<', 'в сети', '1.2', '10.0.0.5', 'ha-tab-on',
                     reverse('hosting_admin_users'), reverse('hosting_admin_queue'), reverse('hosting_admin_settings'),
                     'data-chart="cpu"', 'data-period="month"', '200 МБ · 12%', 'cpuhog', '>80%<'):
            self.assertIn(text, html)
        figures = views.figures()
        self.assertEqual((figures['today'], figures['week']), ({'ok': 2, 'failed': 1}, {'ok': 9, 'failed': 0}))
        self.assertEqual([r['slug'] for r in figures['top_resources']], ['topapp', 'cpuhog'])
        self.assertIn('data-refresh="30"', html)

    def test_offline_agent_and_fragment(self):
        HostingAgent.objects.create(agent_id='vm', status=HostingAgent.ACTIVE,
                                    last_seen=timezone.now() - datetime.timedelta(minutes=5))
        response = self.client.get(reverse('hosting_admin') + '?fragment=1')
        html = response.content.decode()
        self.assertIn('не в сети', html)
        self.assertNotIn('<html', html)
        self.assertNotIn('data-chart', html)

    def test_busy_refresh(self):
        with mock.patch.object(views, 'olympiad_running', return_value=True):
            html = self.client.get(reverse('hosting_admin')).content.decode()
        self.assertIn('data-refresh="120"', html)

    def test_pending_agent_matches_tunnel(self):
        HostingAgent.objects.create(agent_id='new', fingerprint='0123456789abcdef', address='10.1.1.1')
        self.requests_get.side_effect = None
        self.requests_get.return_value = mock.Mock(status_code=200, text='0123456789abcdef\n')
        html = self.client.get(reverse('hosting_admin')).content.decode()
        self.assertIn('совпадает с туннелем', html)
        self.assertIn('0123456789abcdef', html)
        self.requests_get.assert_called_once_with('https://oshsu.xyz/.well-known/olymp-agent', timeout=5)
        cache.clear()
        self.requests_get.return_value = mock.Mock(status_code=200, text='ffff')
        self.assertIn('не совпадает с туннелем', self.client.get(reverse('hosting_admin_agent')).content.decode())
        cache.clear()
        self.requests_get.side_effect = requests.Timeout()
        self.assertIn('туннель не ответил', self.client.get(reverse('hosting_admin_agent')).content.decode())

    def test_metrics(self):
        HostingAgent.objects.create(agent_id='vm', status=HostingAgent.ACTIVE,
                                    last_metrics={'vm': {'mem_total': 8000, 'disk_total': 120000}})
        self.stats.vm_series.return_value = {'t': ['2026-12-29T10:00:00+00:00'], 'cpu': [5], 'mem': [10],
                                             'disk': [1], 'mem_mb': [800], 'disk_mb': [1000], 'mem_total': 0,
                                             'disk_total': 0}
        data = self.client.get(reverse('hosting_admin_metrics') + '?period=week').json()
        self.stats.vm_series.assert_called_with('week')
        self.assertEqual(data['period'], 'week')
        self.assertEqual(data['cpu'], [5])
        self.assertEqual((data['mem_total'], data['disk_total']), (8000, 120000))
        self.stats.vm_series.return_value = {'t': [], 'cpu': [], 'mem': [], 'disk': [], 'mem_total': 4096,
                                             'disk_total': 50000}
        data = self.client.get(reverse('hosting_admin_metrics')).json()
        self.assertEqual((data['mem_total'], data['disk_total']), (4096, 50000))
        data = self.client.get(reverse('hosting_admin_metrics') + '?period=year').json()
        self.stats.vm_series.assert_called_with('day')
        self.assertEqual(data['period'], 'day')


class ProjectsTest(AdminCase):
    def test_list_search_and_filter(self):
        one = self.project(slug='alpha', name='Shop', repo_full_name='stud/shop', status=HostedProject.RUNNING)
        self.project(owner=self.teacher, slug='beta', status=HostedProject.ERROR)
        HostedDomain.objects.create(project=one, domain='shop.example.kg')
        HostedBuild.objects.create(project=one, number=3, status=HostedBuild.FAILED)
        ProjectMetric.objects.create(project=one, time=timezone.now(), mem=123, cpu=7)
        url = reverse('hosting_admin_projects')
        html = self.client.get(url).content.decode()
        self.assertIn('alpha.oshsu.xyz', html)
        self.assertIn('beta.oshsu.xyz', html)
        self.assertIn('#3', html)
        self.assertIn('123', html)
        for q in ('Shop', 'alph', 'student', 'stud/shop', 'example.kg'):
            html = self.client.get(url, {'q': q, 'fragment': 1}).content.decode()
            self.assertIn('alpha.oshsu.xyz', html, q)
            self.assertNotIn('beta.oshsu.xyz', html, q)
        html = self.client.get(url, {'status': 'error', 'fragment': 1}).content.decode()
        self.assertIn('beta.oshsu.xyz', html)
        self.assertNotIn('alpha.oshsu.xyz', html)
        html = self.client.get(url, {'q': 'nothing-like-this'}).content.decode()
        self.assertIn('Ничего не нашлось', html)
        HostedProject.objects.all().delete()
        self.assertIn('Проектов нет', self.client.get(url).content.decode())

    def test_row_shows_platform_limits_as_hints(self):
        self.project(slug='lim')
        HostingQuota.objects.create(profile=self.student, memory_mb=768)
        html = self.client.get(reverse('hosting_admin_projects')).content.decode()
        self.assertIn('placeholder="768 МБ"', html)
        self.project(owner=self.boss, slug='mine')
        self.assertIn('placeholder="∞"', self.client.get(reverse('hosting_admin_projects')).content.decode())


class ActionsTest(AdminCase):
    def setUp(self):
        super().setUp()
        self.p = self.project(slug='site', status=HostedProject.RUNNING)

    def test_commands(self):
        for name in ('stop', 'start', 'restart', 'rollback', 'unarchive', 'delete', 'restore_db'):
            response, data = self.act(self.p, name)
            self.assertEqual(response.status_code, 200, name)
            self.assertTrue(data['ok'])
            self.assertIn('data-row="p%d"' % self.p.id, data['row'])
        for name in ('stop', 'start', 'restart', 'rollback', 'unarchive', 'restore_db'):
            getattr(self.service, name).assert_called_once_with(self.p, by=self.boss)
        self.service.delete_project.assert_called_once_with(self.p, by=self.boss)

    def test_rebuild(self):
        self.act(self.p, 'rebuild')
        self.service.queue_build.assert_called_once_with(self.p, trigger=HostedBuild.MANUAL, by=self.boss)

    def test_unknown_and_refusals(self):
        response, data = self.act(self.p, 'explode')
        self.assertEqual(response.status_code, 400)
        self.service.rollback.side_effect = HostingError('Нет прошлой сборки')
        response, data = self.act(self.p, 'rollback')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(data['error'], 'Нет прошлой сборки')
        self.assertEqual(self.client.post(reverse('hosting_admin_action'),
                                          {'project': 99999, 'action': 'stop'}).status_code, 404)
        self.assertEqual(self.client.post(reverse('hosting_admin_action'),
                                          {'project': 'x', 'action': 'stop'}).status_code, 404)

    def test_deleted_row(self):
        self.service.delete_project.side_effect = lambda project, by=None: project.delete()
        response, data = self.act(self.p, 'delete')
        self.assertEqual(data['row'], '')

    def test_block(self):
        response, data = self.act(self.p, 'block', reason='  ')
        self.assertEqual(response.status_code, 400)
        self.service.block.assert_not_called()
        self.act(self.p, 'block', reason='Майнинг')
        self.service.block.assert_called_once_with(self.p, 'Майнинг', by=self.boss)
        self.act(self.p, 'unblock')
        self.service.unblock.assert_called_once_with(self.p, by=self.boss)

    def test_extend(self):
        today = timezone.localdate()
        self.act(self.p, 'extend', days='10')
        self.p.refresh_from_db()
        self.assertEqual(self.p.expires, today + datetime.timedelta(days=10))
        self.act(self.p, 'extend', days='5')
        self.p.refresh_from_db()
        self.assertEqual(self.p.expires, today + datetime.timedelta(days=15))
        target = today + datetime.timedelta(days=100)
        response, data = self.act(self.p, 'extend', date=target.isoformat())
        self.p.refresh_from_db()
        self.assertEqual(self.p.expires, target)
        self.assertIn(target.strftime('%d.%m.%Y'), data['message'])
        for bad in ({'date': '2001-01-01'}, {'date': 'soon'}, {'days': '0'}, {'days': 'abc'}, {}):
            response, data = self.act(self.p, 'extend', **bad)
            self.assertEqual(response.status_code, 400, bad)

    def test_extend_to_next_semester(self):
        ends = [datetime.date(2027, 1, 31), datetime.date(2027, 6, 30), datetime.date(2028, 1, 31)]

        def semester_end(day):
            return next(end for end in ends if end >= day)
        with mock.patch.object(views.lifetime, 'semester_end', side_effect=semester_end), \
                mock.patch.object(views.timezone, 'localdate', return_value=datetime.date(2026, 12, 29)):
            self.act(self.p, 'extend', semester='1')
            self.p.refresh_from_db()
            self.assertEqual(self.p.expires, datetime.date(2027, 6, 30))
            self.act(self.p, 'extend', semester='1')
            self.p.refresh_from_db()
            self.assertEqual(self.p.expires, datetime.date(2028, 1, 31))

    def test_toggles(self):
        self.act(self.p, 'keep', value='1')
        self.p.refresh_from_db()
        self.assertTrue(self.p.keep)
        self.assertEqual(self.p.kept_by, self.boss)
        self.act(self.p, 'keep', value='0')
        self.p.refresh_from_db()
        self.assertFalse(self.p.keep)
        self.assertIsNone(self.p.kept_by)
        self.service.apply.assert_not_called()
        self.act(self.p, 'always_on', value='1')
        self.p.refresh_from_db()
        self.assertTrue(self.p.always_on)
        self.service.apply.assert_called_once_with(self.p)

    def test_limits(self):
        response, data = self.act(self.p, 'limits', memory_mb='1024', cpus='1,5', disk_mb='')
        self.assertEqual(response.status_code, 200)
        self.p.refresh_from_db()
        self.assertEqual((self.p.memory_mb, self.p.cpus, self.p.disk_mb), (1024, 1.5, None))
        self.service.apply.assert_called_once_with(self.p)
        for bad in ({'memory_mb': '10'}, {'cpus': '100'}, {'disk_mb': 'lots'}, {'memory_mb': '512.5'}):
            response, data = self.act(self.p, 'limits', **bad)
            self.assertEqual(response.status_code, 400, bad)
        self.p.refresh_from_db()
        self.assertEqual(self.p.memory_mb, 1024)

    def test_custom_domains(self):
        self.cloudflare_add_custom_domain = self.cf('add_custom_domain', return_value='ok')
        self.cloudflare_remove_custom_domain = self.cf('remove_custom_domain', return_value='ok')
        response, data = self.act(self.p, 'domain_add', domain='https://Shop.Example.kg/')
        self.assertEqual(response.status_code, 200)
        domain = HostedDomain.objects.get(project=self.p)
        self.assertEqual((domain.domain, domain.dns_status, domain.added_by), ('shop.example.kg', 'ok', self.boss))
        self.cloudflare_add_custom_domain.assert_called_once_with('shop.example.kg')
        self.service.apply.assert_called_once_with(self.p)
        self.assertIn('shop.example.kg', data['row'])
        for bad in ('shop.example.kg', 'not a domain', 'x.oshsu.xyz', 'oshsu.xyz', 'testserver'):
            response, data = self.act(self.p, 'domain_add', domain=bad)
            self.assertEqual(response.status_code, 400, bad)
        self.assertEqual(self.cloudflare_add_custom_domain.call_count, 1)
        self.cloudflare_add_custom_domain.return_value = 'manual: CNAME → t.cfargotunnel.com'
        response, data = self.act(self.p, 'domain_add', domain='other.org')
        self.assertIn('manual', data['message'])
        response, data = self.act(self.p, 'domain_remove', domain=domain.id)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(HostedDomain.objects.filter(domain='shop.example.kg').exists())
        self.cloudflare_remove_custom_domain.assert_called_once_with('shop.example.kg')
        other = self.project(slug='other')
        foreign = HostedDomain.objects.create(project=other, domain='foreign.org')
        response = self.client.post(reverse('hosting_admin_action'),
                                    {'project': self.p.id, 'action': 'domain_remove', 'domain': foreign.id})
        self.assertEqual(response.status_code, 404)

    def test_cancel_build(self):
        self.p.status = HostedProject.QUEUED
        self.p.save()
        build = HostedBuild.objects.create(project=self.p, number=1, status=HostedBuild.QUEUED)
        response, data = self.act(self.p, 'cancel_build', build=build.id)
        self.assertEqual(response.status_code, 200)
        self.service.command.assert_called_once_with(self.p, 'cancel', {'build': build.id})
        build.refresh_from_db()
        self.p.refresh_from_db()
        self.assertEqual(build.status, HostedBuild.CANCELLED)
        self.assertIsNotNone(build.finished)
        self.assertEqual(self.p.status, HostedProject.NEW)
        response, data = self.act(self.p, 'cancel_build', build=build.id)
        self.assertEqual(response.status_code, 400)


class UsersTest(AdminCase):
    def post(self, user, action, **data):
        response = self.client.post(reverse('hosting_admin_user_action'), dict(data, user=user.id, action=action))
        return response, response.json()

    def test_list_and_search(self):
        self.project(slug='one')
        url = reverse('hosting_admin_users')
        html = self.client.get(url).content.decode()
        self.assertIn('student', html)
        self.assertNotIn('>teach<', html)
        html = self.client.get(url, {'q': 'tea', 'fragment': 1}).content.decode()
        self.assertIn('teach', html)
        self.assertNotIn('<html', html)
        self.teacher.user.first_name = 'Айгуль'
        self.teacher.user.save()
        self.assertIn('teach', self.client.get(url, {'q': 'айгуль'}).content.decode())
        self.assertIn('Ничего не нашлось', self.client.get(url, {'q': 'zzzz'}).content.decode())

    def test_quota_and_limits(self):
        live = self.project(slug='live', status=HostedProject.RUNNING)
        self.project(slug='gone', status=HostedProject.ARCHIVED)
        response, data = self.post(self.student, 'quota', projects='5')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(HostingQuota.objects.get(profile=self.student).projects, 5)
        self.assertIn('data-row="u%d"' % self.student.id, data['row'])
        self.post(self.student, 'quota', projects='')
        self.assertIsNone(HostingQuota.objects.get(profile=self.student).projects)
        response, data = self.post(self.student, 'quota', projects='-1')
        self.assertEqual(response.status_code, 400)
        self.post(self.student, 'limits', memory_mb='2048', cpus='2', disk_mb='4096')
        quota = HostingQuota.objects.get(profile=self.student)
        self.assertEqual((quota.memory_mb, quota.cpus, quota.disk_mb), (2048, 2.0, 4096))
        self.service.apply.assert_called_once_with(live)

    def test_block_and_unblock(self):
        running = self.project(slug='run', status=HostedProject.RUNNING)
        abused = self.project(slug='bad', status=HostedProject.BLOCKED, blocked_reason='Майнинг')
        response, data = self.post(self.student, 'block', reason='')
        self.assertEqual(response.status_code, 400)
        self.post(self.student, 'block', reason='  Спам ')
        quota = HostingQuota.objects.get(profile=self.student)
        self.assertTrue(quota.blocked)
        self.assertEqual(quota.blocked_reason, 'Спам')
        self.service.block.assert_called_once_with(running, 'Спам', by=self.boss)
        HostedProject.objects.filter(pk=running.pk).update(status=HostedProject.BLOCKED, blocked_reason='Спам')
        self.post(self.student, 'unblock')
        quota.refresh_from_db()
        self.assertFalse(quota.blocked)
        self.service.unblock.assert_called_once_with(running, by=self.boss)
        self.assertNotIn(abused, [c.args[0] for c in self.service.unblock.call_args_list])
        response, data = self.post(self.boss, 'block', reason='x')
        self.assertEqual(response.status_code, 400)
        response, data = self.post(self.student, 'explode')
        self.assertEqual(response.status_code, 400)


class QueueTest(AdminCase):
    def test_queue_and_log(self):
        p = self.project(slug='q1')
        now = timezone.now()
        building = HostedBuild.objects.create(project=p, number=1, status=HostedBuild.BUILDING,
                                              started=now - datetime.timedelta(minutes=3))
        queued = HostedBuild.objects.create(project=p, number=2, status=HostedBuild.QUEUED)
        done = HostedBuild.objects.create(project=p, number=3, status=HostedBuild.FAILED, error='npm ERR',
                                          log='step 1\nstep 2\n', started=now - datetime.timedelta(minutes=2),
                                          finished=now)
        html = self.client.get(reverse('hosting_admin_queue')).content.decode()
        self.assertLess(html.index('data-row="b%d"' % building.id), html.index('data-row="b%d"' % queued.id))
        self.assertIn('3 мин', html)
        self.assertIn('npm ERR', html)
        self.assertIn('data-build="%d"' % queued.id, html)
        self.assertNotIn('step 2', html)
        data = self.client.get(reverse('hosting_admin_queue'), {'log': done.id}).json()
        self.assertEqual(data['log'], 'step 1\nstep 2\n')
        self.assertEqual(self.client.get(reverse('hosting_admin_queue'), {'log': 999}).status_code, 404)
        HostedBuild.objects.all().delete()
        html = self.client.get(reverse('hosting_admin_queue')).content.decode()
        self.assertIn('Очередь пуста', html)
        self.assertIn('Сборок нет', html)

    def test_waited(self):
        now = timezone.now()
        self.assertEqual(views.waited(now - datetime.timedelta(seconds=5), now), '5 с')
        self.assertEqual(views.waited(now - datetime.timedelta(hours=2, minutes=7), now), '2 ч 7 мин')
        self.assertEqual(views.waited(None), '')


def settings_data(**changes):
    data = {
        'action': 'save', 'enabled': 'on', 'domain': 'oshsu.xyz', 'old_domain': '', 'old_domain_until': '',
        'site_urls': 'http://10.20.30.226 https://olymp.oshsu.kg', 'vm_address': 'vm.oshsu.kg',
        'cf_account_id': '', 'cf_tunnel_id': '', 'cf_tunnel_name': 'projects', 'tunnel_service': 'http://localhost:80',
        'default_quota': '1', 'teacher_quota': '1', 'memory_mb': '512', 'cpus': '0.5', 'disk_mb': '1024',
        'app_memory_mb': '96', 'build_minutes': '15', 'sleep_minutes': '20', 'max_awake': '20', 'rate_limit': '50',
        'fall_end': '01-31', 'spring_end': '06-30', 'archive_days': '60',
    }
    data.update(changes)
    return data


class SettingsTest(AdminCase):
    url = property(lambda self: reverse('hosting_admin_settings'))

    def test_page_and_github_urls(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn('https://testserver/projects/github/callback', html)
        self.assertIn('https://testserver/projects/github/webhook', html)
        self.assertIn('Contents: Read-only', html)
        self.assertIn('data-prev="oshsu.xyz"', html)
        self.assertIn('не задан', html)

    def test_save(self):
        data = settings_data(memory_mb='384', site_urls='https://a.kg/ http://10.0.0.1:8080')
        response = self.client.post(self.url, data)
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        row = HostingConfig.objects.get(pk=1)
        self.assertEqual(row.memory_mb, 384)
        self.assertEqual(row.site_urls, 'https://a.kg http://10.0.0.1:8080')
        self.assertEqual(config.get_config().memory_mb, 384)
        self.service.push_config.assert_called_once_with()
        self.cloudflare_sync_domain = self.cf('sync_domain')
        self.client.post(self.url, settings_data(memory_mb='400'))
        self.cloudflare_sync_domain.assert_not_called()

    def test_validation(self):
        for field, value in (('domain', 'bad domain'), ('site_urls', 'ftp://x'), ('site_urls', ''),
                             ('fall_end', '13-01'), ('spring_end', '02-30'), ('memory_mb', '1'), ('cpus', '0'),
                             ('max_awake', '0'), ('cf_tunnel_id', 'nope'), ('tunnel_service', 'localhost'),
                             ('vm_address', 'bad host!'), ('old_domain', 'x'), ('cf_tunnel_name', 'a b')):
            response = self.client.post(self.url, settings_data(**{field: value}))
            self.assertEqual(response.status_code, 200, field)
            self.assertIn('ha-err', response.content.decode(), field)
        self.assertEqual(HostingConfig.objects.get(pk=1).memory_mb, 512)
        self.service.push_config.assert_not_called()

    def test_domain_change_keeps_old_domain_and_updates_tunnel(self):
        config.set_secrets({config.CLOUDFLARE_TOKEN: TOKEN})
        lines = ['Маршруты туннеля обновлены', 'new.kg: запись создана']
        self.cloudflare_sync_domain = self.cf('sync_domain', return_value=lines)
        response = self.client.post(self.url, settings_data(domain='New.KG'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('new.kg: запись создана', html)
        row = HostingConfig.objects.get(pk=1)
        self.assertEqual((row.domain, row.old_domain), ('new.kg', 'oshsu.xyz'))
        days = (row.old_domain_until - timezone.now()).days
        self.assertIn(days, (29, 30))
        self.cloudflare_sync_domain.assert_called_once()
        # The owner's own date and an old domain equal to the new one.
        response = self.client.post(self.url, settings_data(domain='third.kg', old_domain='new.kg',
                                                            old_domain_until='2027-03-01T10:00'))
        row = HostingConfig.objects.get(pk=1)
        self.assertEqual(row.old_domain, 'new.kg')
        self.assertEqual(timezone.localtime(row.old_domain_until).date(), datetime.date(2027, 3, 1))
        self.client.post(self.url, settings_data(domain='third.kg', old_domain='third.kg'))
        row = HostingConfig.objects.get(pk=1)
        self.assertEqual((row.old_domain, row.old_domain_until), ('', None))

    def test_domain_change_without_token(self):
        self.cloudflare_sync_domain = self.cf('sync_domain')
        response = self.client.post(self.url, settings_data(domain='new.kg'))
        self.assertEqual(response.status_code, 302)
        self.cloudflare_sync_domain.assert_not_called()

    def test_sync_button(self):
        error = cloudflare.CloudflareError('Cloudflare: Authentication error')
        self.cloudflare_sync_domain = self.cf('sync_domain', side_effect=error)
        html = self.client.post(self.url, {'action': 'sync'}).content.decode()
        self.assertIn('Cloudflare: Authentication error', html)

    def test_secrets_never_shown(self):
        response = self.client.post(self.url, {
            'action': 'secrets', config.GITHUB_APP_ID: '123456', config.GITHUB_APP_SLUG: 'olymp-projects',
            config.GITHUB_CLIENT_ID: 'Iv23liABC', config.GITHUB_CLIENT_SECRET: 'secret-client-value-1',
            config.GITHUB_WEBHOOK_SECRET: 'hook-secret-value', config.CLOUDFLARE_TOKEN: TOKEN,
            config.GITHUB_PRIVATE_KEY + '_file': SimpleUploadedFile('app.pem', PEM.encode()),
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(config.secret(config.GITHUB_APP_ID), '123456')
        self.assertEqual(config.secret(config.GITHUB_PRIVATE_KEY), PEM)
        self.assertEqual(config.secret(config.CLOUDFLARE_TOKEN), TOKEN)
        html = self.client.get(self.url).content.decode()
        for value in ('123456', 'olymp-projects', 'Iv23liABC', 'secret-client-value-1', 'hook-secret-value', TOKEN,
                      'MIIEow'):
            self.assertNotIn(value, html)
        self.assertIn('задан', html)
        # An empty field keeps a secret, "remove" removes it.
        self.client.post(self.url, {'action': 'secrets', 'forget_' + config.GITHUB_WEBHOOK_SECRET: '1'})
        self.assertEqual(config.secret(config.GITHUB_WEBHOOK_SECRET), '')
        self.assertEqual(config.secret(config.GITHUB_APP_ID), '123456')

    def test_bad_secrets(self):
        for key, value in ((config.GITHUB_APP_ID, 'abc'), (config.GITHUB_PRIVATE_KEY, 'not a key'),
                           (config.CLOUDFLARE_TOKEN, 'short')):
            self.client.post(self.url, {'action': 'secrets', key: value})
            self.assertEqual(config.secret(key), '', key)
        self.client.post(self.url, {'action': 'secrets', config.GITHUB_PRIVATE_KEY: PEM.replace('\n', '\r\n')})
        self.assertEqual(config.secret(config.GITHUB_PRIVATE_KEY), PEM)

    def test_checks(self):
        self.cloudflare_check_token = self.cf('check_token', return_value=(True, 'Токен действует. Зоны: oshsu.xyz'))
        response = self.client.post(self.url, {'action': 'check_cloudflare'}, follow=True)
        self.assertIn('Зоны: oshsu.xyz', response.content.decode())
        with mock.patch.object(views.github, 'check_app', return_value=(False, 'Заданы не все ключи')):
            response = self.client.post(self.url, {'action': 'check_github'}, follow=True)
        self.assertIn('Заданы не все ключи', response.content.decode())
        with mock.patch.object(views.github, 'check_app', return_value=(True, 'Приложение «OshSU Projects»')):
            response = self.client.post(self.url, {'action': 'check_github'}, follow=True)
        self.assertIn('Приложение «OshSU Projects»', response.content.decode())


class AgentTest(AdminCase):
    def test_approve_reject_revoke(self):
        pending = HostingAgent.objects.create(agent_id='p1', fingerprint='aa')
        url = reverse('hosting_admin_agent')
        response = self.client.post(url, {'agent': pending.id, 'action': 'approve', 'fingerprint': 'aa',
                                          'next': reverse('hosting_admin')})
        self.assertRedirects(response, reverse('hosting_admin'), fetch_redirect_response=False)
        self.sync.approve.assert_called_once_with(pending, fingerprint='aa')
        self.sync.approve.side_effect = HostingError('Отпечаток изменился, проверьте ещё раз')
        response = self.client.post(url, {'agent': pending.id, 'action': 'approve', 'fingerprint': 'bb'}, follow=True)
        self.assertIn('Отпечаток изменился', response.content.decode())
        self.sync.approve.side_effect = None
        self.sync.approve.reset_mock()
        other = HostingAgent.objects.create(agent_id='p2')
        response = self.client.post(url, {'agent': other.id, 'action': 'reject', 'next': 'https://evil.example/'})
        self.assertRedirects(response, url, fetch_redirect_response=False)
        self.sync.revoke.assert_called_once_with(other)
        active = HostingAgent.objects.create(agent_id='a1', status=HostingAgent.ACTIVE)
        self.client.post(url, {'agent': active.id, 'action': 'revoke'})
        self.assertEqual(self.sync.revoke.call_count, 2)
        self.client.post(url, {'agent': active.id, 'action': 'approve'})
        self.sync.approve.assert_not_called()
        self.assertEqual(self.client.post(url, {'agent': 999, 'action': 'approve'}).status_code, 404)

    def test_page(self):
        HostingAgent.objects.create(agent_id='a1', status=HostingAgent.ACTIVE, fingerprint='feedbeef',
                                    approved=timezone.now())
        HostingAgent.objects.create(agent_id='old', status=HostingAgent.REVOKED, fingerprint='0ld0ld')
        html = self.client.get(reverse('hosting_admin_agent')).content.decode()
        for text in ('feedbeef', '0ld0ld', 'value="revoke"', 'data-confirm='):
            self.assertIn(text, html)
        self.requests_get.assert_not_called()


class JsonOnlyErrorsTest(AdminCase):
    def test_answers_are_json(self):
        p = self.project()
        response = self.client.post(reverse('hosting_admin_action'), {'project': p.id, 'action': 'limits',
                                                                      'memory_mb': 'x'})
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertIn('error', json.loads(response.content))


class VmReportTest(AdminCase):
    """The VM's deploy report (scripts/server/projects/deploy.sh) reaches the owner's overview."""

    def post(self, address, text='compose up: ok', result='ok'):
        return self.client.post(reverse('hosting_agent_vm_report'), text, content_type='text/plain',
                                REMOTE_ADDR=address, HTTP_X_DEPLOY_RESULT=result,
                                HTTP_X_DEPLOY_REVISION='f7cb3e2' + '0' * 33)

    def test_only_the_vm_may_report(self):
        from judge.views.hosting import agent
        with mock.patch.object(agent, 'vm_addresses', return_value={'10.20.30.48'}):
            self.assertEqual(self.post('8.8.8.8').status_code, 403)
            self.assertEqual(self.post('127.0.0.1').status_code, 403)
            self.assertIsNone(agent.last_vm_report())
            self.assertEqual(self.post('10.20.30.48', 'the stack did not come up', 'failed').status_code, 200)
            report = agent.last_vm_report()
            self.assertFalse(report['ok'])
            self.assertEqual(report['text'], 'the stack did not come up')
            self.assertEqual(report['address'], '10.20.30.48')
            self.assertEqual(self.post('10.20.30.99').status_code, 200)    # another address inside: shown as such
            self.assertEqual(agent.last_vm_report()['address'], '10.20.30.99 (10.20.30.48)')
        self.assertTrue(agent.last_vm_report()['ok'])
        self.assertEqual(self.client.get(reverse('hosting_agent_vm_report')).status_code, 405)

    def test_overview_shows_it(self):
        from judge.views.hosting import agent
        response = self.client.get(reverse('hosting_admin'))
        self.assertNotContains(response, 'ha-vm-report')
        with mock.patch.object(agent, 'vm_addresses', return_value={'10.20.30.48'}):
            self.post('10.20.30.48', 'olymphost-traefik Up <b>', 'failed')
        response = self.client.get(reverse('hosting_admin'))
        self.assertContains(response, 'ha-vm-report')
        self.assertContains(response, 'olymphost-traefik Up &lt;b&gt;')
        self.client.force_login(self.student.user)
        self.assertEqual(self.client.get(reverse('hosting_admin')).status_code, 404)
