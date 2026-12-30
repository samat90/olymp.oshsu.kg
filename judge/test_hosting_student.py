"""«Проекты» for a learner: the list, creating a project, its page and the JSON the page scripts use
(judge/views/hosting/student.py). The agent's side, GitHub and the figures are replaced by mocks."""
import json
import re
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.template import engines
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import (CourseBlock, CourseEnrollment, CourseWork, GithubAccount, HostedBuild, HostedProject,
                          HostedSubmission, HostingQuota, ProjectEnv)
from judge.models.tests.util import create_user
from judge.test_courses import add_block, add_lesson, make_course
from judge.utils.hosting import config, github, rules, service, stats
from judge.views.hosting import student

REPO = {'id': 77, 'full_name': 'stud/site', 'name': 'site', 'private': False, 'default_branch': 'main',
        'pushed_at': '2026-12-28T10:00:00Z'}
SERVICE = ('create_project', 'queue_build', 'apply', 'start', 'stop', 'restart', 'rollback', 'delete_project',
           'set_env', 'delete_env', 'watch_logs', 'runtime_log', 'unarchive')


@override_settings(OLYMP_DEVELOPERS=('boss',), LANGUAGE_CODE='ru')
class Base(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        cache.clear()
        config.forget()
        self.boss = create_user(username='boss')
        self.student = create_user(username='stud')
        self.other = create_user(username='other')
        self.teacher = create_user(username='teach')
        self.teacher.profile.is_teacher = True
        self.teacher.profile.save()
        self.mocks = {}
        for name in SERVICE:
            patcher = mock.patch.object(service, name)
            self.mocks[name] = patcher.start()
            self.addCleanup(patcher.stop)
        self.mocks['runtime_log'].return_value = ('', 0)
        self.mocks['create_project'].side_effect = self.fake_create
        self.mocks['set_env'].side_effect = lambda project, key, value: ProjectEnv.objects.update_or_create(
            project=project, key=key, defaults={'value': value})
        self.mocks['delete_env'].side_effect = lambda project, key: ProjectEnv.objects.filter(
            project=project, key=key).delete()

    @staticmethod
    def fake_create(owner, *, name, slug, kind, stack='auto', repo_full_name='', repo_id=None, branch='',
                    root_dir='', by=None):
        return HostedProject.objects.create(owner=owner, name=name, slug=slug, kind=kind, stack=stack,
                                            repo_full_name=repo_full_name, repo_id=repo_id, branch=branch,
                                            root_dir=root_dir, status=HostedProject.QUEUED)

    def project(self, user=None, slug='site', **kw):
        kw.setdefault('repo_full_name', 'stud/site')
        kw.setdefault('branch', 'main')
        return HostedProject.objects.create(owner=(user or self.student).profile, name=kw.pop('name', 'Сайт'),
                                            slug=slug, **kw)

    def build(self, project, number=1, **kw):
        return HostedBuild.objects.create(project=project, number=number, **kw)

    def connect(self, user=None):
        return GithubAccount.objects.create(profile=(user or self.student).profile, github_id=1000 + (
            user or self.student).id, login=(user or self.student).username, installation_id=5)

    def as_user(self, user):
        self.client.force_login(user)
        return self.client

    def post_json(self, name, pk, data, user=None):
        if user:
            self.as_user(user)
        return self.client.post(reverse(name, args=[pk]), json.dumps(data), content_type='application/json')

    def get_json(self, url, user=None, **params):
        if user:
            self.as_user(user)
        response = self.client.get(url, params)
        return response, (response.json() if response['Content-Type'].startswith('application/json') else None)


class ListTest(Base):
    def test_signed_out_go_to_login(self):
        self.assertEqual(self.client.get(reverse('hosting_index')).status_code, 302)

    def test_empty_list_and_buttons(self):
        page = self.as_user(self.student).get(reverse('hosting_index'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'Проектов нет')
        self.assertContains(page, 'href="%s"' % reverse('hosting_new'))
        self.assertContains(page, 'href="%s?kind=app"' % reverse('hosting_new'))
        self.assertContains(page, reverse('hosting_github_connect'))
        self.assertNotContains(page, reverse('hosting_admin'))
        self.assertNotContains(page, reverse('hosting_teacher'))

    def test_project_card(self):
        p = self.project(status=HostedProject.RUNNING, last_commit='a' * 40, last_commit_message='Первый')
        self.project(user=self.other, slug='alien')
        page = self.as_user(self.student).get(reverse('hosting_index')).content.decode()
        self.assertIn('data-project="%d"' % p.id, page)
        self.assertIn('https://site.oshsu.xyz/', page)
        self.assertIn('Работает', page)
        self.assertIn('hs-tone-ok', page)
        self.assertIn('<code>aaaaaaa</code> Первый', page)
        self.assertNotIn('alien', page)

    def test_over_quota_disables_creating(self):
        self.project()
        page = self.as_user(self.student).get(reverse('hosting_index')).content.decode()
        self.assertIn('disabled title="Достигнут лимит проектов: 1"', page)
        self.assertNotIn('href="%s"' % reverse('hosting_new'), page)

    def test_blocked_user(self):
        HostingQuota.objects.create(profile=self.student.profile, blocked=True)
        page = self.as_user(self.student).get(reverse('hosting_index')).content.decode()
        self.assertIn('Вам закрыт доступ к «Проектам»', page)
        self.assertNotIn(reverse('hosting_github_connect'), page)

    def test_github_line(self):
        self.connect()
        page = self.as_user(self.student).get(reverse('hosting_index')).content.decode()
        self.assertIn('stud</b>', page)
        self.assertIn('action="%s"' % reverse('hosting_github_disconnect'), page)
        self.assertIn('data-confirm=', page)

    def test_github_callback_notices(self):
        self.as_user(self.student)
        page = self.client.get(reverse('hosting_index'), {'github': 'ok'}).content.decode()
        self.assertIn('GitHub подключён', page)
        page = self.client.get(reverse('hosting_index'), {'github': 'error', 'msg': 'Это не ваш репозиторий'})
        self.assertContains(page, 'Это не ваш репозиторий')
        page = self.client.get(reverse('hosting_index'), {'github': 'error'})
        self.assertContains(page, 'Не удалось подключить GitHub')

    def test_links_for_admin_and_teacher(self):
        page = self.as_user(self.boss).get(reverse('hosting_index')).content.decode()
        self.assertIn(reverse('hosting_admin'), page)
        self.assertNotIn('disabled title', page)
        TeacherTest.hand_in(self, self.project())
        page = self.as_user(self.teacher).get(reverse('hosting_index')).content.decode()
        self.assertIn(reverse('hosting_teacher'), page)

    def test_switched_off_section(self):
        config.get_config()
        from judge.models import HostingConfig
        HostingConfig.objects.filter(pk=1).update(enabled=False)
        config.forget()
        self.assertEqual(self.as_user(self.student).get(reverse('hosting_index')).status_code, 404)
        self.assertEqual(self.as_user(self.boss).get(reverse('hosting_index')).status_code, 200)
        self.project()
        page = self.as_user(self.student).get(reverse('hosting_index'))
        self.assertContains(page, 'Раздел «Проекты» выключен')


class MenuTest(Base):
    def setUp(self):
        super().setUp()
        env = self.env()
        self.had = 'hosting_menu' in env.globals
        env.globals['hosting_menu'] = student.menu_visible

    def tearDown(self):
        if not self.had:
            self.env().globals.pop('hosting_menu', None)

    @staticmethod
    def env():
        return next(engine.env for engine in engines.all() if hasattr(engine, 'env'))

    def test_menu_link_in_both_places(self):
        page = self.as_user(self.student).get(reverse('hosting_index')).content.decode()
        self.assertEqual(page.count('href="%s"><i class="fa fa-cloud"' % reverse('hosting_index')), 2)
        self.assertIn('Мои проекты', page)

    def test_menu_hidden_when_switched_off_except_for_the_owner(self):
        from judge.models import HostingConfig
        config.get_config()
        HostingConfig.objects.filter(pk=1).update(enabled=False)
        config.forget()
        page = self.as_user(self.student).get(reverse('user_page')).content.decode()
        self.assertNotIn('fa fa-cloud', page)
        page = self.as_user(self.boss).get(reverse('user_page')).content.decode()
        self.assertIn('fa fa-cloud', page)

    def test_menu_visible_function(self):
        request = mock.Mock(user=mock.Mock(is_authenticated=False))
        self.assertFalse(student.menu_visible(request))


class CreateTest(Base):
    def test_web_form_without_github_shows_only_connect(self):
        page = self.as_user(self.student).get(reverse('hosting_new')).content.decode()
        self.assertIn(reverse('hosting_github_connect'), page)
        self.assertNotIn('id="hs-form"', page)

    def test_forms(self):
        self.connect()
        page = self.as_user(self.student).get(reverse('hosting_new')).content.decode()
        for part in ('id="hs-repo"', 'placeholder="Папка в репозитории"', 'placeholder="Название"', '.oshsu.xyz',
                     'value="django"'):
            self.assertIn(part, page)
        self.assertNotIn('value="pocketbase"', page)
        page = self.client.get(reverse('hosting_new'), {'kind': 'app'}).content.decode()
        self.assertIn('id="hs-form"', page)
        self.assertNotIn('id="hs-repo"', page)
        self.assertIn('База для приложения', page)

    def test_app_does_not_need_github(self):
        page = self.as_user(self.student).get(reverse('hosting_new'), {'kind': 'app'}).content.decode()
        self.assertIn('id="hs-form"', page)

    def test_create_web(self):
        self.connect()
        with mock.patch.object(github, 'check_repo', return_value=REPO) as check:
            response = self.as_user(self.student).post(reverse('hosting_new'), {
                'kind': 'web', 'repo': 'stud/site', 'branch': 'dev', 'stack': 'flask', 'root_dir': '/backend/',
                'name': 'Мой сайт', 'slug': 'my-site'})
        project = HostedProject.objects.get()
        self.assertRedirects(response, reverse('hosting_view', args=[project.id]), fetch_redirect_response=False)
        check.assert_called_once()
        kwargs = self.mocks['create_project'].call_args.kwargs
        self.assertEqual(self.mocks['create_project'].call_args.args, (self.student.profile,))
        self.assertEqual(kwargs, {'name': 'Мой сайт', 'slug': 'my-site', 'kind': 'web', 'by': self.student.profile,
                                  'stack': 'flask', 'repo_full_name': 'stud/site', 'repo_id': 77, 'branch': 'dev',
                                  'root_dir': 'backend'})

    def test_create_json_and_defaults(self):
        self.connect()
        with mock.patch.object(github, 'check_repo', return_value=REPO):
            response = self.as_user(self.student).post(reverse('hosting_new'), {
                'kind': 'web', 'repo': 'stud/site', 'name': 'Shop'}, HTTP_ACCEPT='application/json')
        project = HostedProject.objects.get()
        self.assertEqual(response.json(), {'redirect': reverse('hosting_view', args=[project.id])})
        kwargs = self.mocks['create_project'].call_args.kwargs
        self.assertEqual((kwargs['slug'], kwargs['branch'], kwargs['stack']), ('stud-shop', 'main', 'auto'))

    def test_create_refusals(self):
        self.connect()
        self.as_user(self.student)
        url = reverse('hosting_new')
        cases = [
            ({'kind': 'web', 'repo': 'stud/site', 'name': ''}, 'Введите название'),
            ({'kind': 'web', 'repo': '', 'name': 'x'}, 'Выберите репозиторий'),
            ({'kind': 'web', 'repo': 'stud/site', 'name': 'x', 'slug': 'Bad slug!'}, 'Адрес: латинские'),
            ({'kind': 'web', 'repo': 'stud/site', 'name': 'x', 'slug': 'admin'}, 'Этот адрес занят'),
            ({'kind': 'web', 'repo': 'stud/site', 'name': 'x', 'stack': 'cobol'}, 'Неизвестный стек'),
            ({'kind': 'web', 'repo': 'stud/site', 'name': 'x', 'stack': 'pocketbase'}, 'Неизвестный стек'),
            ({'kind': 'web', 'repo': 'stud/site', 'name': 'x', 'root_dir': '../etc'}, 'Неверная папка'),
            ({'kind': 'web', 'repo': 'stud/site', 'name': 'x' * 61}, 'до 60 знаков'),
        ]
        with mock.patch.object(github, 'check_repo', return_value=REPO):
            for data, error in cases:
                with self.subTest(data=data):
                    response = self.client.post(url, data, HTTP_ACCEPT='application/json')
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(error, response.json()['error'])
        with mock.patch.object(github, 'check_repo', side_effect=github.GithubError('Это форк')):
            response = self.client.post(url, {'kind': 'web', 'repo': 'x/y', 'name': 'x'},
                                        HTTP_ACCEPT='application/json')
            self.assertEqual(response.json()['error'], 'Это форк')
        self.mocks['create_project'].side_effect = rules.HostingError('Нельзя')
        with mock.patch.object(github, 'check_repo', return_value=REPO):
            response = self.client.post(url, {'kind': 'web', 'repo': 'stud/site', 'name': 'x', 'slug': 'free-one'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Нельзя')
        self.assertContains(response, 'value="free-one"')
        self.assertFalse(HostedProject.objects.exists())

    def test_create_app(self):
        response = self.as_user(self.student).post(reverse('hosting_new'), {
            'kind': 'app', 'name': 'Данные', 'slug': 'data-app', 'repo': 'ignored/x'}, HTTP_ACCEPT='application/json')
        project = HostedProject.objects.get()
        self.assertEqual(response.json()['redirect'], reverse('hosting_view', args=[project.id]))
        self.assertEqual(self.mocks['create_project'].call_args.kwargs,
                         {'name': 'Данные', 'slug': 'data-app', 'kind': 'app', 'by': self.student.profile,
                          'stack': 'pocketbase'})

    def test_over_quota_and_blocked(self):
        self.project()
        response = self.as_user(self.student).get(reverse('hosting_new'))
        self.assertRedirects(response, reverse('hosting_index'), fetch_redirect_response=False)
        response = self.client.post(reverse('hosting_new'), {'kind': 'app', 'name': 'x'},
                                    HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 403)
        self.assertIn('лимит', response.json()['error'])
        HostingQuota.objects.create(profile=self.other.profile, blocked=True)
        response = self.as_user(self.other).post(reverse('hosting_new'), {'kind': 'app', 'name': 'x'},
                                                 HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.mocks['create_project'].called)


class FormJsonTest(Base):
    def test_repos(self):
        response, data = self.get_json(reverse('hosting_repos'), self.student, q='si')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(data['error'], 'Подключите GitHub')
        account = self.connect()
        with mock.patch.object(github, 'repos', return_value=[dict(REPO, secret='x')]) as found:
            response, data = self.get_json(reverse('hosting_repos'), q='si')
        found.assert_called_once_with(account, 'si')
        self.assertEqual(data, {'repos': [REPO]})
        with mock.patch.object(github, 'repos', side_effect=github.GithubError('GitHub не отвечает')):
            response, data = self.get_json(reverse('hosting_repos'))
        self.assertEqual((response.status_code, data['error']), (502, 'GitHub не отвечает'))

    def test_branches(self):
        account = self.connect()
        self.as_user(self.student)
        response, data = self.get_json(reverse('hosting_branches'))
        self.assertEqual(response.status_code, 400)
        with mock.patch.object(github, 'branches', return_value=['main', {'name': 'dev'}]) as found:
            response, data = self.get_json(reverse('hosting_branches'), repo='stud/site')
        found.assert_called_once_with(account, 'stud/site')
        self.assertEqual(data, {'branches': ['main', 'dev']})

    def test_detect(self):
        account = self.connect()
        self.as_user(self.student)
        with mock.patch.object(github, 'detect', return_value='django') as found:
            response, data = self.get_json(reverse('hosting_detect'), repo='stud/site', branch='main', root='api/')
        found.assert_called_once_with(account, 'stud/site', 'main', 'api')
        self.assertEqual(data, {'stack': 'django', 'label': 'Django'})
        with mock.patch.object(github, 'detect', return_value='weird'):
            response, data = self.get_json(reverse('hosting_detect'), repo='stud/site', branch='main')
        self.assertEqual(data['stack'], 'auto')
        response, data = self.get_json(reverse('hosting_detect'), repo='stud/site', branch='main', root='../x')
        self.assertEqual(response.status_code, 400)

    def test_check_name(self):
        self.as_user(self.student)
        response, data = self.get_json(reverse('hosting_check_name'), slug='My-Site')
        self.assertEqual(data, {'ok': True, 'slug': 'my-site', 'host': 'my-site.oshsu.xyz'})
        mine = self.project(slug='taken')
        response, data = self.get_json(reverse('hosting_check_name'), slug='taken')
        self.assertEqual(data, {'ok': False, 'error': 'Этот адрес занят'})
        response, data = self.get_json(reverse('hosting_check_name'), slug='taken', exclude=mine.id)
        self.assertTrue(data['ok'])
        # Somebody else's project can't be excluded.
        response, data = self.get_json(reverse('hosting_check_name'), self.other, slug='taken', exclude=mine.id)
        self.assertFalse(data['ok'])
        response, data = self.get_json(reverse('hosting_check_name'), self.student, name='Мой Shop')
        self.assertEqual(data, {'slug': 'stud-shop', 'host': 'stud-shop.oshsu.xyz'})
        response, data = self.get_json(reverse('hosting_check_name'), slug='a b')
        self.assertFalse(data['ok'])


class PageTest(Base):
    def test_owner_page(self):
        p = self.project(status=HostedProject.RUNNING)
        page = self.as_user(self.student).get(reverse('hosting_view', args=[p.id])).content.decode()
        for part in ('id="hs-name"', 'data-tab="builds"', 'data-tab="log"', 'data-tab="env"', 'data-tab="settings"',
                     'data-tab="stats"', 'https://site.oshsu.xyz/', 'project.js', 'Переименовать'):
            self.assertIn(part, page)
        self.assertNotIn('always_on', page)
        self.assertNotIn('Всегда работает', page)

    def test_page_script_settings(self):
        p = self.project(status=HostedProject.RUNNING)
        page = self.as_user(self.student).get(reverse('hosting_view', args=[p.id])).content.decode()
        strings = json.loads(re.search(r'OLYMP_HOSTING_PROJECT\.t = (\{.*?\});', page, re.S).group(1))
        self.assertEqual(strings['archivedUntil'], 'В архиве до %s')
        self.assertEqual(strings['buildN'], 'Сборка №%s')
        self.assertEqual(strings['confirmEnv'], 'Удалить переменную %s?')
        settings = json.loads(re.search(r'OLYMP_HOSTING_PROJECT = (\{.*?\});\n', page, re.S).group(1))
        self.assertEqual(settings['urls']['logs'], reverse('hosting_logs', args=[p.id]))
        self.assertEqual((settings['manage'], settings['restart'], settings['web']), (True, True, True))
        self.assertEqual(settings['state']['status'], 'running')

    def test_others_get_404_everywhere(self):
        p = self.project()
        self.as_user(self.other)
        for name in ('hosting_view', 'hosting_state', 'hosting_logs', 'hosting_builds', 'hosting_stats', 'hosting_env'):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name, args=[p.id])).status_code, 404)
        for name in ('hosting_action', 'hosting_env', 'hosting_settings'):
            with self.subTest(name=name):
                self.assertEqual(self.post_json(name, p.id, {'action': 'stop'}).status_code, 404)
        self.assertFalse(self.mocks['stop'].called)
        self.assertEqual(self.client.get(reverse('hosting_view', args=[99999])).status_code, 404)

    def test_admin_sees_and_manages_anybody(self):
        p = self.project(status=HostedProject.RUNNING)
        page = self.as_user(self.boss).get(reverse('hosting_view', args=[p.id])).content.decode()
        self.assertIn('data-tab="settings"', page)
        self.assertIn('href="%s"' % reverse('hosting_admin'), page)
        self.assertEqual(self.post_json('hosting_action', p.id, {'action': 'stop'}).status_code, 200)
        self.mocks['stop'].assert_called_once_with(p, by=self.boss.profile)

    def test_app_page(self):
        p = self.project(slug='base', kind=HostedProject.APP, stack=HostedProject.POCKETBASE, repo_full_name='',
                         status=HostedProject.RUNNING)
        page = self.as_user(self.student).get(reverse('hosting_view', args=[p.id])).content.decode()
        self.assertIn('https://base.oshsu.xyz/_/', page)
        self.assertIn('<code>https://base.oshsu.xyz/</code>', page)
        self.assertNotIn('data-tab="builds"', page)
        self.assertNotIn('data-tab="env"', page)
        self.assertIn('data-tab="settings"', page)
        self.assertIn('data-tab="stats"', page)

    def test_archived_page(self):
        p = self.project(status=HostedProject.ARCHIVED, archived_at=timezone.now())
        page = self.as_user(self.student).get(reverse('hosting_view', args=[p.id])).content.decode()
        self.assertIn('В архиве до ', page)
        state = self.client.get(reverse('hosting_state', args=[p.id])).json()
        expected = (p.archived_at + timedelta(days=config.get_config().archive_days)).date().isoformat()
        self.assertEqual(state['archived_until'], expected)

    def test_blocked_user_page_is_read_only(self):
        p = self.project(status=HostedProject.RUNNING)
        HostingQuota.objects.create(profile=self.student.profile, blocked=True)
        page = self.as_user(self.student).get(reverse('hosting_view', args=[p.id])).content.decode()
        self.assertIn('Вам закрыт доступ', page)
        self.assertNotIn('data-tab="settings"', page)
        for action in ('stop', 'restart', 'rebuild', 'delete'):
            self.assertEqual(self.post_json('hosting_action', p.id, {'action': action}).status_code, 403)
        self.assertEqual(self.post_json('hosting_settings', p.id, {'slug': 'new'}).status_code, 403)
        self.assertEqual(self.client.get(reverse('hosting_env', args=[p.id])).status_code, 404)


class StateTest(Base):
    def test_state_shape(self):
        p = self.project(status=HostedProject.BUILDING, status_detail='npm install', last_commit='b' * 40,
                         last_commit_message='fix', stack='auto', detected_stack='react')
        b = self.build(p, status=HostedBuild.BUILDING)
        response, data = self.get_json(reverse('hosting_state', args=[p.id]), self.student)
        self.assertEqual(data['status'], 'building')
        self.assertEqual(data['label'], 'Собирается')
        self.assertEqual(data['detail'], 'npm install')
        self.assertEqual(data['tone'], 'busy')
        self.assertTrue(data['changing'])
        self.assertEqual(data['build'], {'id': b.id, 'number': 1, 'status': 'building'})
        self.assertEqual(data['last_commit'], {'sha': 'b' * 40, 'short': 'bbbbbbb', 'message': 'fix'})
        self.assertEqual(data['url'], 'https://site.oshsu.xyz/')
        self.assertEqual((data['stack'], data['stack_label']), ('react', 'React'))
        self.assertFalse(data['rollback'])
        self.assertFalse(data['busy'])
        self.assertIsNone(data['archived_until'])

    def test_rollback_flag(self):
        p = self.project(status=HostedProject.ERROR)
        old = self.build(p, 1, status=HostedBuild.SUCCESS)
        current = self.build(p, 2, status=HostedBuild.SUCCESS)
        self.build(p, 3, status=HostedBuild.FAILED)
        p.current_build = current
        p.save()
        self.assertTrue(student.state_json(p)['rollback'])
        p.current_build = old
        p.save()
        self.assertFalse(student.state_json(p)['rollback'])
        p.current_build = None
        p.save()
        self.assertTrue(student.state_json(p)['rollback'])


class BuildsLogsTest(Base):
    def test_builds_pages(self):
        p = self.project()
        made = [self.build(p, n, status=HostedBuild.SUCCESS, commit='c' * 40, commit_message='m%d' % n,
                           trigger=HostedBuild.PUSH, by=self.student.profile) for n in range(1, 26)]
        now = timezone.now()
        HostedBuild.objects.filter(id=made[-1].id).update(started=now - timedelta(seconds=95), finished=now)
        response, data = self.get_json(reverse('hosting_builds', args=[p.id]), self.student)
        self.assertEqual(len(data['builds']), 20)
        self.assertTrue(data['more'])
        first = data['builds'][0]
        self.assertEqual((first['number'], first['label'], first['tone'], first['short'], first['duration']),
                         (25, 'Готово', 'ok', 'ccccccc', 95))
        self.assertEqual(first['trigger_label'], 'Новый коммит')
        self.assertTrue(first['done'])
        response, data = self.get_json(reverse('hosting_builds', args=[p.id]), before=data['builds'][-1]['id'])
        self.assertEqual([b['number'] for b in data['builds']], [5, 4, 3, 2, 1])
        self.assertFalse(data['more'])

    def test_build_log_pieces(self):
        p = self.project()
        self.build(p, 1, status=HostedBuild.SUCCESS, log='old')
        b = self.build(p, 2, status=HostedBuild.BUILDING, log='\x1b[32mStep 1\x1b[0m\nStep 2\n')
        url = reverse('hosting_logs', args=[p.id])
        response, data = self.get_json(url, self.student)
        self.assertEqual(data['text'], b.log)
        self.assertEqual(data['next'], len(b.log))
        self.assertFalse(data['done'])
        self.assertFalse(data['reset'])
        self.assertEqual(data['build']['number'], 2)
        response, data = self.get_json(url, build=b.id, after=len(b.log))
        self.assertEqual(data['text'], '')
        HostedBuild.objects.filter(id=b.id).update(log=b.log + 'Done\n', status=HostedBuild.SUCCESS)
        response, data = self.get_json(url, build=b.id, after=len(b.log))
        self.assertEqual((data['text'], data['done']), ('Done\n', True))
        # A cut log starts over.
        response, data = self.get_json(url, build=b.id, after=10 ** 6)
        self.assertTrue(data['reset'])
        self.assertEqual(data['text'], b.log + 'Done\n')
        response, data = self.get_json(url, after='junk')
        self.assertEqual(data['next'], len(b.log) + 5)

    def test_log_without_builds(self):
        p = self.project()
        response, data = self.get_json(reverse('hosting_logs', args=[p.id]), self.student)
        self.assertEqual(data, {'text': '', 'next': 0, 'done': True, 'reset': False, 'build': None})

    def test_build_of_another_project_is_not_shown(self):
        mine = self.project()
        alien = self.project(user=self.other, slug='alien')
        b = self.build(alien, 1, log='secret')
        response, data = self.get_json(reverse('hosting_logs', args=[mine.id]), self.student, build=b.id)
        self.assertNotIn('secret', json.dumps(data))

    def test_runtime_log(self):
        p = self.project(status=HostedProject.RUNNING)
        self.mocks['runtime_log'].return_value = ('line\n', 15)
        url = reverse('hosting_logs', args=[p.id])
        response, data = self.get_json(url, self.student, runtime=1, after=10)
        self.assertEqual(data, {'text': 'line\n', 'next': 15, 'done': False, 'reset': False})
        self.mocks['watch_logs'].assert_called_once_with(p)
        self.mocks['runtime_log'].assert_called_once_with(p, 10)
        # The agent is asked again only after a while.
        self.get_json(url, runtime=1, after=15)
        self.assertEqual(self.mocks['watch_logs'].call_count, 1)
        cache.clear()
        self.get_json(url, runtime=1, after=15)
        self.assertEqual(self.mocks['watch_logs'].call_count, 2)
        self.mocks['runtime_log'].return_value = ('new\n', 4)
        response, data = self.get_json(url, runtime=1, after=500)
        self.assertTrue(data['reset'])

    def test_runtime_log_waits_for_the_olympiad(self):
        p = self.project(status=HostedProject.RUNNING)
        with mock.patch('judge.utils.cosmos_busy.olympiad_running', return_value=True):
            response, data = self.get_json(reverse('hosting_logs', args=[p.id]), self.student, runtime=1)
            self.assertEqual(response.status_code, 503)
            self.assertTrue(data['busy'])
            self.assertTrue(self.client.get(reverse('hosting_state', args=[p.id])).json()['busy'])
        self.assertFalse(self.mocks['watch_logs'].called)


class ActionTest(Base):
    def test_actions_call_the_service(self):
        p = self.project(status=HostedProject.RUNNING)
        self.as_user(self.student)
        for action, name in (('rebuild', 'queue_build'), ('restart', 'restart'), ('stop', 'stop'), ('start', 'start')):
            with self.subTest(action=action):
                response = self.post_json('hosting_action', p.id, {'action': action})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['state']['id'], p.id)
                self.assertTrue(self.mocks[name].called)
        self.mocks['queue_build'].assert_called_once_with(p, trigger=HostedBuild.MANUAL, by=self.student.profile)
        self.mocks['restart'].assert_called_once_with(p, by=self.student.profile)

    def test_form_post_works_too(self):
        p = self.project(status=HostedProject.RUNNING)
        response = self.as_user(self.student).post(reverse('hosting_action', args=[p.id]), {'action': 'stop'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.mocks['stop'].called)

    def test_unknown_and_get(self):
        p = self.project()
        self.assertEqual(self.post_json('hosting_action', p.id, {'action': 'mine'}, self.student).status_code, 400)
        self.assertEqual(self.client.get(reverse('hosting_action', args=[p.id])).status_code, 405)
        response = self.client.post(reverse('hosting_action', args=[p.id]), 'not json', content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_rename(self):
        p = self.project()
        response = self.post_json('hosting_action', p.id, {'action': 'rename', 'name': '  Новое  '}, self.student)
        self.assertEqual(response.json()['state']['name'], 'Новое')
        p.refresh_from_db()
        self.assertEqual(p.name, 'Новое')
        response = self.post_json('hosting_action', p.id, {'action': 'rename', 'name': ' '})
        self.assertEqual(response.json()['error'], 'Введите название')

    def test_rollback(self):
        p = self.project(status=HostedProject.ERROR)
        response = self.post_json('hosting_action', p.id, {'action': 'rollback'}, self.student)
        self.assertEqual((response.status_code, response.json()['error']), (409, 'Нет прошлой рабочей сборки'))
        self.build(p, 1, status=HostedBuild.SUCCESS)
        self.assertEqual(self.post_json('hosting_action', p.id, {'action': 'rollback'}).status_code, 200)
        self.mocks['rollback'].assert_called_once_with(p, by=self.student.profile)
        self.mocks['rollback'].side_effect = rules.HostingError('Образ уже удалён')
        response = self.post_json('hosting_action', p.id, {'action': 'rollback'})
        self.assertEqual(response.json()['error'], 'Образ уже удалён')

    def test_delete(self):
        p = self.project()
        response = self.post_json('hosting_action', p.id, {'action': 'delete'}, self.student)
        self.assertEqual(response.json(), {'ok': True, 'redirect': reverse('hosting_index')})
        self.mocks['delete_project'].assert_called_once_with(p, by=self.student.profile)

    def test_archived(self):
        p = self.project(status=HostedProject.ARCHIVED, archived_at=timezone.now())
        self.as_user(self.student)
        self.assertEqual(self.post_json('hosting_action', p.id, {'action': 'start'}).status_code, 409)
        self.assertEqual(self.post_json('hosting_action', p.id, {'action': 'unarchive'}).status_code, 200)
        self.mocks['unarchive'].assert_called_once_with(p, by=self.student.profile)
        live = self.project(user=self.other, slug='live', status=HostedProject.RUNNING)
        response = self.post_json('hosting_action', live.id, {'action': 'unarchive'}, self.other)
        self.assertEqual(response.status_code, 409)

    def test_blocked_and_deleting_projects(self):
        p = self.project(status=HostedProject.BLOCKED, blocked_reason='Майнинг')
        page = self.as_user(self.student).get(reverse('hosting_view', args=[p.id]))
        self.assertContains(page, 'Майнинг')
        self.assertEqual(self.post_json('hosting_action', p.id, {'action': 'start'}).status_code, 409)
        self.assertEqual(self.post_json('hosting_action', p.id, {'action': 'rebuild'}).status_code, 409)
        self.assertEqual(self.post_json('hosting_action', p.id, {'action': 'delete'}).status_code, 200)
        # The administrator may still act on a blocked project.
        self.assertEqual(self.post_json('hosting_action', p.id, {'action': 'start'}, self.boss).status_code, 200)
        HostedProject.objects.filter(id=p.id).update(status=HostedProject.DELETING)
        response = self.post_json('hosting_action', p.id, {'action': 'stop'}, self.boss)
        self.assertEqual((response.status_code, response.json()['error']), (409, 'Проект удаляется'))

    def test_app_cannot_be_rebuilt(self):
        p = self.project(slug='base', kind=HostedProject.APP, status=HostedProject.RUNNING)
        self.assertEqual(self.post_json('hosting_action', p.id, {'action': 'rebuild'}, self.student).status_code, 409)
        self.assertEqual(self.post_json('hosting_action', p.id, {'action': 'restart'}).status_code, 200)

    def test_service_refusal(self):
        p = self.project(status=HostedProject.STOPPED)
        self.mocks['start'].side_effect = rules.HostingError('Агент не на связи')
        response = self.post_json('hosting_action', p.id, {'action': 'start'}, self.student)
        self.assertEqual((response.status_code, response.json()['error']), (400, 'Агент не на связи'))


class TeacherTest(Base):
    def hand_in(self, project):
        course = make_course(self.teacher, title='Веб')
        block = add_block(add_lesson(course), type=CourseBlock.ASSIGNMENT)
        enrollment = CourseEnrollment.objects.create(course=course, profile=project.owner)
        work = CourseWork.objects.create(enrollment=enrollment, block=block, text='')
        return HostedSubmission.objects.create(project=project, work=work, commit='d' * 40)

    def test_teacher_reads_and_restarts_only(self):
        p = self.project(status=HostedProject.RUNNING)
        self.as_user(self.teacher)
        self.assertEqual(self.client.get(reverse('hosting_view', args=[p.id])).status_code, 404)
        self.hand_in(p)
        page = self.client.get(reverse('hosting_view', args=[p.id])).content.decode()
        self.assertIn('Сдано', page)
        self.assertIn('Веб', page)
        self.assertIn('<code>ddddddd</code>', page)
        self.assertNotIn('data-tab="settings"', page)
        self.assertNotIn('data-tab="env"', page)
        self.assertIn('href="%s"' % reverse('hosting_teacher'), page)
        self.assertEqual(self.post_json('hosting_action', p.id, {'action': 'restart'}).status_code, 200)
        self.mocks['restart'].assert_called_once_with(p, by=self.teacher.profile)
        for action in ('stop', 'delete', 'rebuild', 'rename', 'rollback'):
            with self.subTest(action=action):
                self.assertEqual(self.post_json('hosting_action', p.id, {'action': action}).status_code, 403)
        self.assertEqual(self.post_json('hosting_settings', p.id, {'slug': 'x-y'}).status_code, 403)
        self.assertEqual(self.client.get(reverse('hosting_env', args=[p.id])).status_code, 404)
        for name in ('hosting_state', 'hosting_logs', 'hosting_builds'):
            self.assertEqual(self.client.get(reverse(name, args=[p.id])).status_code, 200)

    def test_owner_does_not_see_the_submission_box(self):
        p = self.project()
        self.hand_in(p)
        page = self.as_user(self.student).get(reverse('hosting_view', args=[p.id])).content.decode()
        self.assertNotIn('hs-submitted', page)


class InFlightTest(Base):
    def test_state_is_changing_until_the_agent_does_the_order(self):
        from judge.models import AgentCommand
        p = self.project(status=HostedProject.STOPPED)
        self.assertFalse(student.state_json(p)['changing'])
        cmd = AgentCommand.objects.create(project=p, kind='start', payload={})
        self.assertTrue(student.state_json(p)['changing'])
        cmd.done = timezone.now()
        cmd.save()
        self.assertFalse(student.state_json(p)['changing'])
        AgentCommand.objects.create(project=p, kind='apply', payload={})
        self.assertFalse(student.state_json(p)['changing'])


class EnvTest(Base):
    def test_list_set_replace_delete(self):
        p = self.project()
        url = reverse('hosting_env', args=[p.id])
        response, data = self.get_json(url, self.student)
        self.assertEqual(data['items'], [])
        self.assertEqual((data['max'], data['max_value']), (rules.MAX_ENV, rules.MAX_ENV_VALUE))
        response = self.post_json('hosting_env', p.id, {'op': 'set', 'key': 'SECRET_KEY', 'value': 'hush'})
        data = response.json()
        self.assertTrue(data['ok'])
        self.assertEqual([i['key'] for i in data['items']], ['SECRET_KEY'])
        self.assertNotIn('hush', response.content.decode())
        self.mocks['set_env'].assert_called_with(p, 'SECRET_KEY', 'hush')
        self.mocks['apply'].assert_called_with(p)
        self.post_json('hosting_env', p.id, {'op': 'set', 'key': 'SECRET_KEY', 'value': 'other'})
        self.assertEqual(ProjectEnv.objects.get(project=p).value, 'other')
        response, data = self.get_json(url)
        self.assertNotIn('other', json.dumps(data))
        data = self.post_json('hosting_env', p.id, {'op': 'delete', 'key': 'SECRET_KEY'}).json()
        self.assertEqual(data['items'], [])
        self.mocks['delete_env'].assert_called_once_with(p, 'SECRET_KEY')
        self.assertEqual(self.mocks['apply'].call_count, 3)

    def test_refusals(self):
        p = self.project()
        self.as_user(self.student)
        for data, error in (({'op': 'set', 'key': '1BAD', 'value': ''}, 'Имя переменной'),
                            ({'op': 'set', 'key': 'DATABASE_URL', 'value': 'x'}, 'задаёт платформа'),
                            ({'op': 'set', 'key': 'OLYMP_X', 'value': 'x'}, 'задаёт платформа'),
                            ({'op': 'set', 'key': 'BIG', 'value': 'x' * (rules.MAX_ENV_VALUE + 1)},
                             'до %d' % rules.MAX_ENV_VALUE),
                            ({'op': 'zap', 'key': 'OK'}, 'Неизвестное действие')):
            with self.subTest(data=data['key']):
                response = self.post_json('hosting_env', p.id, data)
                self.assertEqual(response.status_code, 400)
                self.assertIn(error, response.json()['error'])
        for n in range(rules.MAX_ENV):
            ProjectEnv.objects.create(project=p, key='K%d' % n, value='v')
        response = self.post_json('hosting_env', p.id, {'op': 'set', 'key': 'ONE_MORE', 'value': 'x'})
        self.assertIn('Не больше', response.json()['error'])
        self.assertEqual(self.post_json('hosting_env', p.id, {'op': 'set', 'key': 'K1', 'value': 'y'}).status_code, 200)
        self.assertFalse(self.mocks['apply'].call_count > 1)

    def test_frontend_variable_rebuilds_a_built_react_project(self):
        p = self.project(status=HostedProject.RUNNING, stack=HostedProject.REACT)
        self.as_user(self.student)
        url_ok = self.post_json('hosting_env', p.id, {'op': 'set', 'key': 'VITE_GREETING', 'value': 'hi'}).json()
        self.assertNotIn('rebuilding', url_ok)    # never built yet: the first build takes it anyway
        build = HostedBuild.objects.create(project=p, number=1, status=HostedBuild.SUCCESS)
        HostedProject.objects.filter(pk=p.pk).update(current_build=build)
        with mock.patch.object(service, 'queue_build') as queue:
            data = self.post_json('hosting_env', p.id, {'op': 'set', 'key': 'VITE_GREETING', 'value': 'hey'}).json()
            self.assertTrue(data['rebuilding'])
            self.assertEqual(queue.call_args.kwargs['trigger'], HostedBuild.SETTINGS)
            self.assertIn('state', data)
            data = self.post_json('hosting_env', p.id, {'op': 'set', 'key': 'SECRET_KEY', 'value': 'x'}).json()
            self.assertNotIn('rebuilding', data)
            self.assertEqual(queue.call_count, 1)
            queue.side_effect = rules.HostingError('Подключите GitHub')
            data = self.post_json('hosting_env', p.id, {'op': 'delete', 'key': 'VITE_GREETING'}).json()
            self.assertTrue(data['ok'])
            self.assertNotIn('rebuilding', data)

    def test_app_has_no_variables(self):
        p = self.project(slug='base', kind=HostedProject.APP)
        response, data = self.get_json(reverse('hosting_env', args=[p.id]), self.student)
        self.assertEqual(response.status_code, 409)


class SettingsTest(Base):
    def test_build_settings_rebuild(self):
        p = self.project(status=HostedProject.RUNNING)
        account = self.connect()
        with mock.patch.object(github, 'branches', return_value=['main', 'dev']) as found:
            data = {'branch': 'dev', 'stack': 'django', 'root_dir': 'app', 'slug': 'site'}
            response = self.post_json('hosting_settings', p.id, data, self.student)
        found.assert_called_once_with(account, 'stud/site')
        data = response.json()
        self.assertEqual(sorted(data['changed']), ['branch', 'root_dir', 'stack'])
        p.refresh_from_db()
        self.assertEqual((p.branch, p.stack, p.root_dir, p.slug), ('dev', 'django', 'app', 'site'))
        self.mocks['queue_build'].assert_called_once_with(p, trigger=HostedBuild.SETTINGS, by=self.student.profile)
        self.assertFalse(self.mocks['apply'].called)

    def test_address_change_applies(self):
        p = self.project(status=HostedProject.RUNNING)
        data = self.post_json('hosting_settings', p.id, {'slug': 'New-Name'}, self.student).json()
        self.assertEqual(data['changed'], ['slug'])
        self.assertEqual(data['state']['url'], 'https://new-name.oshsu.xyz/')
        self.mocks['apply'].assert_called_once()
        self.assertFalse(self.mocks['queue_build'].called)
        data = self.post_json('hosting_settings', p.id, {'slug': 'new-name'}).json()
        self.assertEqual(data['changed'], [])

    def test_refusals(self):
        p = self.project(status=HostedProject.RUNNING)
        self.project(user=self.other, slug='taken')
        self.connect()
        self.as_user(self.student)
        with mock.patch.object(github, 'branches', return_value=['main']):
            for data, error in (({'slug': 'taken'}, 'занят'), ({'branch': 'ghost'}, 'Нет такой ветки'),
                                ({'branch': ''}, 'Выберите ветку'), ({'stack': 'cobol'}, 'Неизвестный стек'),
                                ({'root_dir': 'a/../b'}, 'Неверная папка')):
                with self.subTest(data=data):
                    response = self.post_json('hosting_settings', p.id, data)
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(error, response.json()['error'])
        p.refresh_from_db()
        self.assertEqual(p.slug, 'site')
        self.assertFalse(self.mocks['queue_build'].called)

    def test_app_only_changes_the_address(self):
        p = self.project(slug='base', kind=HostedProject.APP, stack=HostedProject.POCKETBASE)
        data = self.post_json('hosting_settings', p.id, {'slug': 'base2', 'stack': 'php', 'branch': 'x'},
                              self.student).json()
        self.assertEqual(data['changed'], ['slug'])
        p.refresh_from_db()
        self.assertEqual(p.stack, HostedProject.POCKETBASE)

    def test_archived_cannot_change(self):
        p = self.project(status=HostedProject.ARCHIVED)
        self.assertEqual(self.post_json('hosting_settings', p.id, {'slug': 'zz'}, self.student).status_code, 409)


class StatsTest(Base):
    def test_series(self):
        p = self.project()
        series = {'t': ['2026-12-29T10:00:00+00:00'], 'visits': [3], 'cpu': [1.5], 'mem': [40]}
        with mock.patch.object(stats, 'project_series', return_value=series) as found:
            response, data = self.get_json(reverse('hosting_stats', args=[p.id]), self.student, period='week')
        found.assert_called_once_with(p, 'week')
        self.assertEqual(data, {'period': 'week', 'series': series})
        with mock.patch.object(stats, 'project_series', return_value=None):
            response, data = self.get_json(reverse('hosting_stats', args=[p.id]))
        self.assertEqual(data, {'period': 'day', 'series': {}})
        response, data = self.get_json(reverse('hosting_stats', args=[p.id]), period='year')
        self.assertEqual(response.status_code, 400)


class PlatformDataHiddenTest(Base):
    """The VM's address, the agent's code and fingerprint are seen on the owner's pages only."""
    SECRETS = ('10.20.30.40', 'vm-0123456789abcdef', 'f1e2d3c4b5a69788', '7.7.7')

    def setUp(self):
        super().setUp()
        from judge.models import HostingAgent
        HostingAgent.objects.create(agent_id=self.SECRETS[1], status=HostingAgent.ACTIVE, address=self.SECRETS[0],
                                    fingerprint=self.SECRETS[2], version=self.SECRETS[3],
                                    info={'address': self.SECRETS[0], 'host': 'projects'},
                                    last_seen=timezone.now())

    def check(self, response, where):
        text = response.content.decode(errors='replace')
        for secret in self.SECRETS + ('vm.oshsu.kg', 'tail000000'):
            self.assertNotIn(secret, text, where)

    def test_nobody_but_the_owner(self):
        project = self.project(status=HostedProject.ERROR, status_detail='exited with code 1')
        self.build(project, status=HostedBuild.FAILED, error='build failed', log='==> failed')
        pages = [reverse('hosting_index'), reverse('hosting_view', args=[project.pk]),
                 reverse('hosting_state', args=[project.pk]), reverse('hosting_builds', args=[project.pk]),
                 reverse('hosting_logs', args=[project.pk]), reverse('hosting_teacher')]
        admin = ['hosting_admin', 'hosting_admin_metrics', 'hosting_admin_projects', 'hosting_admin_users',
                 'hosting_admin_queue', 'hosting_admin_settings', 'hosting_admin_agent']
        superuser = create_user(username='super')
        superuser.is_superuser = superuser.is_staff = True
        superuser.save()
        for who in (None, self.student, self.other, self.teacher, superuser):
            self.client.logout()
            if who:
                self.client.force_login(who)
            for url in pages:
                self.check(self.client.get(url), (who, url))
            for name in admin:
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 404, (who, name))
                self.check(response, (who, name))
            for name in ('hosting_agent_vm_report', 'hosting_agent_sync', 'hosting_agent_pair'):
                self.check(self.client.get(reverse(name)), (who, name))
