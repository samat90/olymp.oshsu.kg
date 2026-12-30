"""«Проекты»: projects, builds and orders to the agent (judge.utils.hosting.service)."""
import datetime
from unittest import mock

from django.core.cache import cache
from django.test import RequestFactory
from django.utils.translation import gettext as _

from judge.models import ActivityLog, AgentCommand, HostedBuild, HostedDomain, HostedProject, HostingQuota, \
    ProjectEnv
from judge.test_hosting_github import GithubCase, Resp, repo_item
from judge.test_hosting_rules import make_profile
from judge.utils import activity
from judge.utils.hosting import config, protocol, rules, service, sync
from judge.utils.hosting.rules import HostingError

EXPIRES = datetime.date(2027, 1, 31)
SPEC_KEYS = {'project', 'slug', 'kind', 'stack', 'hosts', 'repo', 'clone_url', 'branch', 'commit', 'root_dir', 'env',
             'limits', 'always_on', 'blocked', 'build_minutes', 'database'}


class ServiceCase(GithubCase):
    def setUp(self):
        super().setUp()
        self.boss = make_profile('boss')
        self.student = make_profile('student')
        self.account = self.connected(self.student)
        self.gh.repo(repo_item(10, 'site', branch='main'))
        self.gh.repo(repo_item(11, 'forked', fork=True))
        self.gh.add('GET', '/repos/stud/site/commits/main', Resp(data={'sha': 'c' * 40,
                                                                       'commit': {'message': 'First\nbody'}}))
        self.gh.files['stud/site'] = {'manage.py': '', 'requirements.txt': 'django'}
        for name in ('expiry_for',):
            patcher = mock.patch('judge.utils.hosting.lifetime.%s' % name, return_value=EXPIRES)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.notices = {}
        for name in ('build_failed', 'build_fixed', 'blocked', 'slept_by_limit', 'expiring', 'archived'):
            patcher = mock.patch('judge.utils.hosting.notices.%s' % name)
            self.notices[name] = patcher.start()
            self.addCleanup(patcher.stop)

    def create(self, owner=None, **kw):
        fields = dict(name='Мой сайт', slug='site', kind='web', repo_full_name='stud/site')
        fields.update(kw)
        return service.create_project(owner or self.student, **fields)

    def commands(self, project=None, kind=None):
        rows = AgentCommand.objects.order_by('id')
        if project is not None:
            rows = rows.filter(project=project)
        if kind:
            rows = rows.filter(kind=kind)
        return list(rows)

    def built(self, project, n=1, image=None, **kw):
        build = HostedBuild.objects.create(project=project, number=100 + n, status=HostedBuild.SUCCESS,
                                           image=image or 'olymphost/p%d:b%d' % (project.id, n), commit='%d' % n, **kw)
        project.current_build = build
        project.status = HostedProject.RUNNING
        project.save()
        return build


class CreateTest(ServiceCase):
    def test_web_project_and_its_first_build(self):
        project = self.create(stack='auto', root_dir='/')
        self.assertEqual((project.repo_full_name, project.repo_id, project.branch), ('stud/site', 10, 'main'))
        self.assertEqual((project.status, project.expires, project.always_on), (HostedProject.QUEUED, EXPIRES, False))
        self.assertEqual(project.detected_stack, 'django')
        build = project.builds.get()
        self.assertEqual((build.number, build.trigger, build.status, build.commit, build.commit_message, build.by),
                         (1, HostedBuild.CREATE, HostedBuild.QUEUED, 'c' * 40, 'First', self.student))
        deploy = self.commands(project)[0]
        self.assertEqual(deploy.kind, 'deploy')
        self.assertEqual(deploy.payload['build'], build.id)
        spec = deploy.payload['spec']
        self.assertEqual(set(spec), SPEC_KEYS)
        self.assertEqual((spec['clone_url'], spec['commit'], spec['database'], spec['stack']),
                         ('', 'c' * 40, 'postgres', 'auto'))
        self.assertNotIn('_check', deploy.payload)       # checked just now
        self.assertEqual(deploy.payload['_was'], HostedProject.NEW)

    def test_owner_projects_are_always_on(self):
        self.connected(self.boss, github_id=5001 + 1)
        self.gh.repo(repo_item(12, 'mine', owner=5002))
        self.gh.add('GET', '/repos/stud/mine/commits/main', Resp(data={'sha': 'd' * 40, 'commit': {'message': 'x'}}))
        project = self.create(owner=self.boss, slug='boss-site', repo_full_name='stud/mine', stack='static')
        self.assertTrue(project.always_on)
        self.assertEqual(service.spec(project)['limits'], {'memory_mb': None, 'cpus': None, 'disk_mb': None})

    def test_refusals(self):
        for kw in (dict(repo_full_name='stud/forked'), dict(slug='admin'), dict(name='  '), dict(name='x' * 61),
                   dict(kind='zip'), dict(stack='cobol'), dict(stack='pocketbase'), dict(root_dir='../x')):
            with self.assertRaises(HostingError, msg=kw) as e:
                self.create(**kw)
            self.assertTrue(str(e.exception))
        with self.assertRaises(HostingError) as e:
            self.create(repo_full_name='stud/forked')
        self.assertEqual(str(e.exception), _('Форки не принимаются'))
        self.assertFalse(HostedProject.objects.exists())
        self.assertFalse(AgentCommand.objects.exists())

    def test_github_needed_and_quota(self):
        other = make_profile('other')
        with self.assertRaises(HostingError):
            self.create(owner=other)
        self.create()
        with self.assertRaises(HostingError) as e:
            self.create(slug='second')
        self.assertEqual(str(e.exception), rules.can_create(self.student))

    def test_branch_missing_rolls_back(self):
        with self.assertRaises(HostingError):
            self.create(branch='nope')
        self.assertFalse(HostedProject.objects.exists())

    def test_app_for_mobile(self):
        project = self.create(owner=make_profile('nogit'), kind='app', slug='mobile', repo_full_name='')
        self.assertEqual((project.stack, project.repo_full_name), (HostedProject.POCKETBASE, ''))
        deploy = self.commands(project)[0]
        spec = deploy.payload['spec']
        self.assertEqual((spec['stack'], spec['database'], spec['repo'], spec['kind']), ('pocketbase', '', '', 'app'))
        self.assertEqual(project.builds.get().stack, 'pocketbase')
        self.assertEqual(spec['limits']['memory_mb'], config.get_config().app_memory_mb)
        self.assertFalse(any('/repos/' in c[1] for c in self.gh.calls))

    def test_admin_action_is_logged(self):
        request = RequestFactory().post('/projects/admin/action')
        request.user = self.boss.user
        token = activity._request.set(request)
        try:
            self.create(by=self.boss)
            project = HostedProject.objects.get()
            service.stop(project, by=self.boss)
            service.stop(project, by=self.student)      # the owner's own: not logged
        finally:
            activity._request.reset(token)
        rows = list(ActivityLog.objects.filter(model='HostedProject').order_by('id'))
        self.assertEqual([r.object_repr for r in rows], ['site: create', 'site: stop'])


class BuildTest(ServiceCase):
    def test_queued_build_is_replaced(self):
        project = self.create()
        first = project.builds.get()
        second = service.queue_build(project, trigger=HostedBuild.MANUAL, by=self.student)
        first.refresh_from_db()
        self.assertEqual((first.status, first.error), (HostedBuild.CANCELLED, 'newer build'))
        self.assertEqual(second.number, 2)
        old, new = self.commands(project, 'deploy')
        self.assertEqual((old.ok, old.error), (False, 'newer build'))
        self.assertIsNone(new.done)
        self.assertEqual(new.payload['_was'], HostedProject.NEW)        # the status before the first build

    def test_a_sent_build_is_left_to_the_agent(self):
        project = self.create()
        AgentCommand.objects.update(sent=datetime.datetime(2026, 12, 29, tzinfo=datetime.timezone.utc))
        service.queue_build(project, trigger=HostedBuild.MANUAL)
        old = self.commands(project, 'deploy')[0]
        self.assertIsNone(old.done)          # the agent cancels it itself ("newer build")

    def test_repository_is_checked_at_every_build(self):
        project = self.create()
        self.gh.repo(repo_item(10, 'site', owner=42))
        with self.assertRaises(HostingError):
            service.queue_build(project, trigger=HostedBuild.MANUAL)
        self.assertEqual(project.builds.count(), 1)
        self.gh.repo(dict(repo_item(10, 'renamed'), full_name='stud/renamed'))
        self.gh.add('GET', '/repos/stud/renamed/commits/main', Resp(data={'sha': 'e' * 40, 'commit': {'message': ''}}))
        service.queue_build(project, trigger=HostedBuild.MANUAL)
        project.refresh_from_db()
        self.assertEqual(project.repo_full_name, 'stud/renamed')

    def test_no_builds_when_archived_blocked_or_deleting(self):
        project = self.create()
        for status in (HostedProject.ARCHIVED, HostedProject.BLOCKED, HostedProject.DELETING):
            HostedProject.objects.filter(pk=project.pk).update(status=status)
            project.refresh_from_db()
            with self.assertRaises(HostingError):
                service.queue_build(project, trigger=HostedBuild.MANUAL)

    def test_on_push(self):
        project = self.create()
        HostedBuild.objects.update(status=HostedBuild.SUCCESS)
        other = make_profile('other2')
        self.connected(other, github_id=7, installation=78)
        HostedProject.objects.create(owner=other, name='b', slug='blocked1', repo_id=10, branch='main',
                                     status=HostedProject.BLOCKED, blocked_reason='x')
        HostedProject.objects.create(owner=other, name='a', slug='archived1', repo_id=10, branch='main',
                                     status=HostedProject.ARCHIVED)
        HostedProject.objects.create(owner=other, name='d', slug='dev1', repo_id=10, branch='dev')
        calls = len(self.gh.calls)
        self.assertEqual(service.on_push(10, 'main', 'f' * 40, 'Push'), 1)
        self.assertEqual(len(self.gh.calls), calls)            # quick: GitHub is asked when the agent takes it
        build = project.builds.order_by('-id').first()
        self.assertEqual((build.trigger, build.commit, build.commit_message), (HostedBuild.PUSH, 'f' * 40, 'Push'))
        deploy = self.commands(project, 'deploy')[-1]
        self.assertTrue(deploy.payload['_check'])
        self.assertEqual(service.on_push(10, 'nowhere', 'f' * 40, ''), 0)


class SpecTest(ServiceCase):
    def test_spec(self):
        project = self.create(stack='php', root_dir='web/')
        ProjectEnv.objects.create(project=project, key='SECRET', value='s3')
        HostedDomain.objects.create(project=project, domain='shop.example.com')
        conf = config.get_config()
        conf.old_domain = 'old.xyz'
        conf.save()
        config.forget()
        spec = service.spec(project)
        self.assertEqual(set(spec), SPEC_KEYS)
        self.assertEqual(spec['hosts'], ['site.oshsu.xyz', 'site.old.xyz', 'shop.example.com'])
        self.assertEqual((spec['env'], spec['database'], spec['root_dir'], spec['branch']),
                         ({'SECRET': 's3'}, 'mariadb', 'web', 'main'))
        self.assertEqual(spec['limits'], rules.limits(project))
        self.assertEqual((spec['blocked'], spec['always_on'], spec['build_minutes']), (False, False, 15))
        self.assertEqual(service.spec(project, with_token=True)['clone_url'],
                         'https://x-access-token:ghs_install@github.com/stud/site.git')
        project.blocked_reason = 'x'
        self.assertTrue(service.spec(project)['blocked'])


class ActionsTest(ServiceCase):
    def setUp(self):
        super().setUp()
        self.project = self.create()
        AgentCommand.objects.update(done=datetime.datetime(2026, 12, 29, tzinfo=datetime.timezone.utc))

    def test_apply_is_brought_up_to_date(self):
        first = service.apply(self.project)
        ProjectEnv.objects.create(project=self.project, key='A', value='1')
        again = service.apply(self.project)
        self.assertEqual(first.id, again.id)
        self.assertEqual(again.payload['spec']['env'], {'A': '1'})
        AgentCommand.objects.filter(pk=first.pk).update(sent=first.created)
        self.assertNotEqual(service.apply(self.project).id, first.id)

    def test_start_stop_restart(self):
        with self.assertRaises(HostingError):
            service.start(self.project)
        self.built(self.project)
        service.stop(self.project)
        self.assertEqual(self.project.status, HostedProject.STOPPED)
        service.start(self.project)
        service.restart(self.project)
        self.assertEqual([c.kind for c in self.commands(self.project) if c.done is None], ['stop', 'start', 'restart'])
        self.project.blocked_reason = 'x'
        with self.assertRaises(HostingError):
            service.restart(self.project)

    def test_stop_needs_a_build(self):
        HostedBuild.objects.all().delete()
        with self.assertRaises(HostingError):
            service.stop(self.project)

    def test_rollback(self):
        with self.assertRaises(HostingError):
            service.rollback(self.project)
        b1 = self.built(self.project, 1)
        with self.assertRaises(HostingError):
            service.rollback(self.project)
        self.built(self.project, 2)
        target = service.rollback(self.project)
        self.assertEqual(target, b1)
        cmd = self.commands(self.project, 'rollback')[0]
        self.assertEqual((cmd.payload['build'], cmd.payload['image']), (b1.id, b1.image))
        self.assertEqual(set(cmd.payload['spec']), SPEC_KEYS)
        # Only the three newest images are kept by the agent.
        for n in range(3, 6):
            self.built(self.project, n)
        self.assertEqual(service.rollback_target(self.project).commit, '4')
        # The same image again (a rebuild that changed nothing) is no rollback.
        self.built(self.project, 6, image='olymphost/p%d:b5' % self.project.id)
        self.assertEqual(service.rollback_target(self.project).commit, '4')

    def test_delete(self):
        service.queue_build(self.project, trigger=HostedBuild.MANUAL)
        service.delete_project(self.project)
        self.assertEqual(self.project.status, HostedProject.DELETING)
        pending = [c for c in self.commands(self.project) if c.done is None]
        self.assertEqual([c.kind for c in pending], ['delete'])
        self.assertEqual(self.project.builds.order_by('-id').first().status, HostedBuild.CANCELLED)
        self.assertIsNone(rules.can_create(self.student))     # a project being deleted is not counted
        self.assertIsNone(service.apply(self.project))
        with self.assertRaises(HostingError):
            service.set_env(self.project, 'A', '1')

    def test_block_and_unblock(self):
        self.built(self.project)
        service.block(self.project, '  спам  ')
        self.assertEqual((self.project.status, self.project.blocked_reason), (HostedProject.BLOCKED, 'спам'))
        self.notices['blocked'].assert_called_once_with(self.project, 'спам')
        apply = self.commands(self.project, 'apply')[-1]
        self.assertTrue(apply.payload['spec']['blocked'])
        service.unblock(self.project)
        self.assertEqual((self.project.status, self.project.blocked_reason), (HostedProject.SLEEPING, ''))
        self.assertFalse(self.commands(self.project, 'apply')[-1].payload['spec']['blocked'])
        service.block(self.project, '')
        self.assertEqual(self.project.blocked_reason, _('Заблокирован администратором'))

    def test_variables(self):
        service.set_env(self.project, 'API_KEY', 'v1')
        service.set_env(self.project, 'API_KEY', 'v2')
        self.assertEqual(ProjectEnv.objects.get(project=self.project).value, 'v2')
        self.assertEqual(self.commands(self.project, 'apply')[-1].payload['spec']['env'], {'API_KEY': 'v2'})
        for key, value in (('PORT', '1'), ('1BAD', '1'), ('OLYMP_X', '1'), ('OK', 'x' * (rules.MAX_ENV_VALUE + 1)),
                           ('OK', 'a\x00b')):
            with self.assertRaises(HostingError):
                service.set_env(self.project, key, value)
        for n in range(rules.MAX_ENV - 1):
            ProjectEnv.objects.create(project=self.project, key='K%d' % n, value='')
        with self.assertRaises(HostingError):
            service.set_env(self.project, 'ONE_MORE', '1')
        service.set_env(self.project, 'API_KEY', 'v3')       # replacing is fine at the limit
        self.assertTrue(service.delete_env(self.project, 'API_KEY'))
        self.assertFalse(service.delete_env(self.project, 'API_KEY'))
        self.assertNotIn('API_KEY', self.commands(self.project, 'apply')[-1].payload['spec']['env'])

    def test_running_log(self):
        service.watch_logs(self.project)
        self.assertEqual(sync.watched(), [self.project.id])
        sync.append_log(self.project.id, 'one\n')
        sync.append_log(self.project.id, 'two\n')
        self.assertEqual(service.runtime_log(self.project), ('one\ntwo\n', 8))
        self.assertEqual(service.runtime_log(self.project, 4), ('two\n', 8))
        self.assertEqual(service.runtime_log(self.project, 8), ('', 8))
        self.assertEqual(service.runtime_log(self.project, 999), ('one\ntwo\n', 8))

    def test_push_config(self):
        self.built(self.project)
        cache.delete(service.DOMAINS_KEY)
        self.assertEqual(service.push_config(), 1)
        self.assertEqual(service.push_config(), 0)          # the same domains: nothing to re-send
        conf = config.get_config()
        conf.domain = 'new.xyz'
        conf.save()
        self.assertEqual(service.push_config(), 1)
        self.assertEqual(self.commands(self.project, 'apply')[-1].payload['spec']['hosts'], ['site.new.xyz'])

    def test_data_and_archive(self):
        self.built(self.project)
        self.assertEqual(service.backup(self.project).kind, 'backup')
        with self.assertRaises(HostingError):
            service.restore_db(self.project)
        self.project.backup_at = datetime.datetime(2026, 12, 29, tzinfo=datetime.timezone.utc)
        self.assertEqual(service.restore_db(self.project).kind, 'restore_db')
        with self.assertRaises(HostingError):
            service.unarchive(self.project)
        self.assertEqual(service.archive(self.project).kind, 'archive')
        HostedProject.objects.filter(pk=self.project.pk).update(status=HostedProject.ARCHIVED)
        self.project.refresh_from_db()
        self.assertIsNone(service.archive(self.project))
        with self.assertRaises(HostingError):
            service.backup(self.project)
        cmd = service.unarchive(self.project)
        self.assertEqual((cmd.kind, set(cmd.payload['spec'])), ('unarchive', SPEC_KEYS))
        self.assertEqual((self.project.status, self.project.expires), (HostedProject.QUEUED, EXPIRES))

    def test_commands_are_known(self):
        with self.assertRaises(ValueError):
            service.command(self.project, 'explode')
        for kind in protocol.COMMANDS:
            service.command(self.project, kind)

    def test_personal_limits(self):
        HostingQuota.objects.create(profile=self.student, memory_mb=128)
        self.assertEqual(service.spec(self.project)['limits']['memory_mb'], 128)
