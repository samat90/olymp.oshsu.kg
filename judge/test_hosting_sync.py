"""«Проекты»: pairing and signed sync of the agent (judge.utils.hosting.sync, judge.views.hosting.agent).

The requests are made exactly as the agent makes them (hosting/agent/olymphost/site.py): unsigned JSON to
/projects/agent/pair, signed JSON to /projects/agent/sync, the answer's signature checked with the request path.
The events are the ones the agent sends (builder.py, runtime.py, monitor.py, backups.py, agent.py).
"""
import datetime
import json
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from django.utils.translation import gettext as _

from judge.models import AgentCommand, HostedBuild, HostedProject, HostingAgent
from judge.test_bots import NGINX
from judge.test_hosting_github import repo_item
from judge.test_hosting_rules import EXAMPLE_BODY, EXAMPLE_KEY, EXAMPLE_PATH, EXAMPLE_SIGN, EXAMPLE_TIME
from judge.test_hosting_service import ServiceCase
from judge.utils.hosting import config, protocol, service, sync

KEY = 'ab' * 32
OTHER_KEY = 'cd' * 32
PAIR = '/projects/agent/pair'
SYNC = '/projects/agent/sync'


class AgentCase(ServiceCase):
    def setUp(self):
        super().setUp()
        self.stamp = protocol.now_ms()
        patcher = mock.patch('judge.utils.cosmos_busy.olympiad_running', return_value=False)
        self.olympiad = patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch('judge.utils.hosting.stats.ingest')
        self.ingest = patcher.start()
        self.addCleanup(patcher.stop)

    def pair(self, agent='vm-1', key=KEY, **extra):
        body = dict({'agent': agent, 'key': key, 'version': '1.0.0', 'info': {'hostname': 'projects'}}, **extra)
        return self.client.post(PAIR, json.dumps(body), content_type='application/json',
                                REMOTE_ADDR='10.20.30.40')

    def paired(self, agent='vm-1', key=KEY):
        self.pair(agent, key)
        return sync.approve(HostingAgent.objects.get(agent_id=agent))

    def signed(self, body, agent='vm-1', key=KEY, stamp=None, path=SYNC, raw=None, sign_path=None):
        raw = raw if raw is not None else json.dumps(body, ensure_ascii=False).encode()
        if stamp is None:
            self.stamp += 1
            stamp = self.stamp
        return self.client.post(path, raw, content_type='application/json', HTTP_X_AGENT=agent,
                                HTTP_X_TIME=str(stamp), HTTP_X_SIGN=protocol.sign(key, stamp, sign_path or path, raw))

    def sync(self, events=(), key=KEY, **kw):
        response = self.signed({'version': '1.0.0', 'events': list(events)}, key=key, **kw)
        self.assertEqual(response.status_code, 200, response.content)
        stamp = response[protocol.HEADER_TIME]
        self.assertTrue(protocol.verify(key, stamp, SYNC, response.content, response[protocol.HEADER_SIGN]))
        self.assertLess(abs(protocol.now_ms() - int(stamp)), protocol.SKEW_MS)
        return response.json()


class PairTest(AgentCase):
    def test_new_agent_waits(self):
        response = self.pair()
        self.assertEqual(response.json(), {'status': 'pending'})
        agent = HostingAgent.objects.get()
        self.assertEqual((agent.status, agent.pending_key, agent.fingerprint, agent.version, agent.address),
                         ('pending', KEY, protocol.fingerprint(KEY), '1.0.0', '10.20.30.40'))
        self.assertEqual(agent.info, {'hostname': 'projects'})
        self.assertEqual(self.pair(key=OTHER_KEY).json(), {'status': 'pending'})
        agent.refresh_from_db()
        self.assertEqual(agent.fingerprint, protocol.fingerprint(OTHER_KEY))
        self.assertEqual(config.secret(config.AGENT_KEY), '')

    def test_approve_and_pair_again(self):
        self.pair()
        agent = sync.approve(HostingAgent.objects.get(), fingerprint=protocol.fingerprint(KEY))
        self.assertEqual((agent.status, agent.pending_key), ('active', ''))
        self.assertEqual(config.secret(config.AGENT_KEY), KEY)
        self.assertEqual(self.pair().json(), {'status': 'active'})

    def test_active_key_is_never_replaced_by_pairing(self):
        self.paired()
        self.assertEqual(self.pair(key=OTHER_KEY).json(), {'status': 'pending'})
        agent = HostingAgent.objects.get()
        self.assertEqual((agent.status, agent.pending_key), ('active', OTHER_KEY))
        self.assertEqual(config.secret(config.AGENT_KEY), KEY)
        self.sync()                                        # the old key still works
        sync.approve(agent)
        self.assertEqual(config.secret(config.AGENT_KEY), OTHER_KEY)
        self.assertEqual(self.signed({'events': []}).status_code, 401)
        self.sync(key=OTHER_KEY)

    def test_approve_switches_the_others_off(self):
        first = self.paired('vm-1')
        self.pair('vm-2', OTHER_KEY)
        second = sync.approve(HostingAgent.objects.get(agent_id='vm-2'))
        first.refresh_from_db()
        self.assertEqual((first.status, second.status), ('revoked', 'active'))
        self.assertEqual(self.pair('vm-1').json(), {'status': 'revoked'})

    def test_approve_checks(self):
        self.paired()
        agent = HostingAgent.objects.get()
        with self.assertRaises(service.HostingError):
            sync.approve(agent)                             # nothing asked
        self.pair(key=OTHER_KEY)
        with self.assertRaises(service.HostingError):
            sync.approve(agent, fingerprint='0' * 16)

    def test_revoke(self):
        agent = self.paired()
        sync.revoke(agent)
        self.assertEqual(config.secret(config.AGENT_KEY), '')
        self.assertEqual(self.signed({'events': []}).status_code, 401)
        self.assertEqual(self.pair().json(), {'status': 'revoked'})

    def test_bad_requests(self):
        self.assertEqual(self.client.get(PAIR).status_code, 405)
        self.assertEqual(self.client.post(PAIR, 'nope', content_type='application/json').status_code, 400)
        self.assertEqual(self.pair(agent='bad id!').status_code, 400)
        self.assertEqual(self.pair(key='short').status_code, 400)
        self.assertEqual(self.client.post(PAIR, b'x' * (70 * 1024), content_type='application/json').status_code,
                         413)
        self.assertFalse(HostingAgent.objects.exists())

    def test_rate_limit_and_cap(self):
        for n in range(sync.PAIR_PER_MINUTE):
            self.pair(agent='vm-%d' % n)
        self.assertEqual(self.pair(agent='late').status_code, 429)
        self.assertEqual(HostingAgent.objects.count(), sync.MAX_PENDING_AGENTS)
        self.assertTrue(HostingAgent.objects.filter(agent_id='vm-%d' % (sync.PAIR_PER_MINUTE - 1)).exists())


class SignatureTest(AgentCase):
    def test_the_shared_example(self):
        # The agent signs with its own copy of this code; both match the same example.
        self.assertEqual(protocol.sign(EXAMPLE_KEY, EXAMPLE_TIME, EXAMPLE_PATH, EXAMPLE_BODY), EXAMPLE_SIGN)

    def test_sync_needs_a_good_fresh_signature(self):
        self.paired()
        self.assertEqual(self.client.get(SYNC).status_code, 405)
        self.assertEqual(self.client.post(SYNC, b'{}', content_type='application/json').status_code, 401)
        self.assertEqual(self.signed({'events': []}, key=OTHER_KEY).status_code, 401)
        self.assertEqual(self.signed({'events': []}, agent='vm-2').status_code, 401)
        self.assertEqual(self.signed({'events': []}, sign_path='/projects/agent/pair').status_code, 401)
        old = protocol.now_ms() - protocol.SKEW_MS - 1000
        self.assertEqual(self.signed({'events': []}, stamp=old).status_code, 401)
        stamp = protocol.now_ms()
        self.assertEqual(self.signed({'events': []}, stamp=stamp).status_code, 200)
        self.assertEqual(self.signed({'events': []}, stamp=stamp).status_code, 401)        # replayed
        self.assertEqual(self.signed({'events': []}, stamp=stamp - 5).status_code, 401)    # older
        agent = HostingAgent.objects.get()
        self.assertEqual(agent.last_time, stamp)
        self.assertIsNotNone(agent.last_seen)

    def test_bad_body_and_size(self):
        self.paired()
        self.assertEqual(self.signed(None, raw=b'[1, 2]').status_code, 400)
        big = b'{"events": [], "x": "' + b'y' * (2 * 1024 * 1024) + b'"}'
        self.assertEqual(self.signed(None, raw=big).status_code, 413)

    def test_errors_are_json(self):
        self.paired()
        with mock.patch('judge.utils.hosting.sync.handle', side_effect=RuntimeError('boom')):
            response = self.signed({'events': []})
        self.assertEqual((response.status_code, response.json()), (500, {'error': 'server error'}))


class SyncTest(AgentCase):
    def setUp(self):
        super().setUp()
        self.agent = self.paired()

    def test_idle_answer_and_config(self):
        answer = self.sync()
        self.assertEqual(answer['commands'], [])
        self.assertEqual((answer['watch'], answer['next']), ([], 3))
        self.assertEqual(answer['config'], {'domain': 'oshsu.xyz', 'old_domain': '', 'sleep_minutes': 20,
                                            'max_awake': 20, 'rate_limit': 50,
                                            'site_urls': ['https://olymp.oshsu.kg']})
        self.assertIsNone(self.sync()['config'])            # sent once
        service.push_config()
        self.assertIsNotNone(self.sync()['config'])
        conf = config.get_config()
        conf.sleep_minutes = 30
        conf.save()
        config.forget()
        self.assertEqual(self.sync()['config']['sleep_minutes'], 30)
        self.assertIsNone(self.sync()['config'])

    def test_olympiad_slows_the_agent_down(self):
        self.olympiad.return_value = True
        self.assertEqual(self.sync()['next'], 15)
        project = self.create()
        self.assertEqual(self.sync()['next'], 1)            # a build goes on anyway
        HostedBuild.objects.filter(project=project).update(status=HostedBuild.SUCCESS)
        service.watch_logs(project)
        self.assertEqual(self.sync()['next'], 15)
        self.olympiad.return_value = False
        self.assertEqual(self.sync()['next'], 1)            # logs watched

    def test_version_is_kept(self):
        self.signed({'version': '1.2.0', 'events': []})
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.version, '1.2.0')

    def test_deploy_gets_a_fresh_token_never_stored(self):
        project = self.create()
        answer = self.sync()
        self.assertEqual(len(answer['commands']), 1)
        command = answer['commands'][0]
        build = project.builds.get()
        self.assertEqual((command['kind'], command['project'], command['build']), ('deploy', project.id, build.id))
        self.assertNotIn('_was', command)
        spec = command['spec']
        self.assertEqual(spec['clone_url'], 'https://x-access-token:ghs_install@github.com/stud/site.git')
        self.assertEqual(spec['commit'], 'c' * 40)
        row = AgentCommand.objects.get()
        self.assertEqual(row.payload['spec']['clone_url'], '')
        self.assertNotIn('ghs_install', json.dumps(row.payload))
        self.assertEqual(row.attempts, 1)
        self.assertEqual(self.sync()['commands'], [])         # sent, waiting for the ack

    def test_resend_after_a_minute(self):
        self.create()
        self.sync()
        past = timezone.now() - datetime.timedelta(seconds=protocol.RESEND_SECONDS + 1)
        AgentCommand.objects.update(sent=past)
        answer = self.sync()
        self.assertEqual(len(answer['commands']), 1)
        self.assertEqual(AgentCommand.objects.get().attempts, 2)

    def test_github_down_keeps_the_command(self):
        project = self.create()
        service.stop(project)
        cache.clear()                     # no token kept
        self.gh.down = True
        answer = self.sync()
        self.assertEqual(answer['commands'], [])           # the stop waits behind the deploy of the same project
        self.assertEqual(answer['next'], 1)
        self.assertIsNone(AgentCommand.objects.filter(kind='deploy').get().sent)
        self.gh.down = False
        answer = self.sync()
        self.assertEqual([c['kind'] for c in answer['commands']], ['deploy', 'stop'])

    def test_push_build_checks_the_repository_when_taken(self):
        project = self.create()
        self.sync()
        AgentCommand.objects.update(done=timezone.now(), ok=True)
        HostedBuild.objects.update(status=HostedBuild.SUCCESS)
        service.on_push(10, 'main', 'f' * 40, 'Push')
        self.gh.repo(dict(repo_item(10, 'site'), fork=True))
        answer = self.sync()
        self.assertEqual(answer['commands'], [])
        build = project.builds.order_by('-id').first()
        self.assertEqual((build.status, build.error), (HostedBuild.FAILED, _('Форки не принимаются')))
        self.notices['build_failed'].assert_called_once_with(build)
        command = AgentCommand.objects.order_by('-id').first()
        self.assertEqual((command.ok, command.error), (False, _('Форки не принимаются')))
        project.refresh_from_db()
        self.assertEqual(project.status, HostedProject.ERROR)       # it never ran

    def test_disconnected_github_fails_the_build(self):
        project = self.create()
        self.account.delete()
        self.sync()
        build = project.builds.get()
        self.assertEqual(build.status, HostedBuild.FAILED)
        project.refresh_from_db()
        self.assertEqual((project.status, project.status_detail), (HostedProject.ERROR, build.error))

    def test_commands_in_batches(self):
        project = self.create()
        AgentCommand.objects.update(done=timezone.now())
        HostedBuild.objects.update(status=HostedBuild.SUCCESS)
        for _n in range(sync.COMMANDS_PER_SYNC + 5):
            service.command(project, 'backup')
        answer = self.sync()
        self.assertEqual((len(answer['commands']), answer['next']), (sync.COMMANDS_PER_SYNC, 1))
        self.assertEqual(len(self.sync()['commands']), 5)

    def test_watch_list(self):
        project = self.create()
        service.watch_logs(project)
        self.assertEqual(self.sync()['watch'], [project.id])
        later = timezone.now().timestamp() + sync.WATCH_SECONDS + 1
        self.assertEqual(sync.watched(now=later), [])


class EventsTest(AgentCase):
    """A whole life of a project with the events exactly as the agent sends them."""

    def setUp(self):
        super().setUp()
        self.agent = self.paired()
        self.project = self.create()
        answer = self.sync()
        self.deploy = answer['commands'][0]
        self.build = self.project.builds.get()

    def reload(self):
        self.project.refresh_from_db()
        self.build.refresh_from_db()

    def test_build_round_trip(self):
        b = self.build.id
        self.sync([{'type': 'ack', 'id': self.deploy['id'], 'ok': True, 'error': ''},
                   {'type': 'state', 'project': self.project.id, 'status': 'queued', 'detail': ''},
                   {'type': 'state', 'project': self.project.id, 'status': 'building', 'detail': ''},
                   {'type': 'build', 'build': b, 'status': 'building', 'log': '==> cloning\n'},
                   {'type': 'build', 'build': b, 'status': 'building', 'log': '#1 building\n#2 done\n',
                    'stack': 'django'}])
        self.reload()
        self.assertEqual((self.build.status, self.project.status), ('building', 'building'))
        self.assertEqual(self.build.log, '==> cloning\n#1 building\n#2 done\n')
        self.assertIsNotNone(self.build.started)
        self.assertIsNotNone(AgentCommand.objects.get(pk=self.deploy['id']).done)
        self.sync([{'type': 'build', 'build': b, 'status': 'building', 'log': '==> starting\n==> running\n'},
                   {'type': 'build', 'build': b, 'status': 'success', 'log': '', 'error': '',
                    'image': 'olymphost/p%d:b%d' % (self.project.id, b), 'stack': 'django',
                    'commit': 'c' * 40, 'message': 'First'},
                   {'type': 'state', 'project': self.project.id, 'status': 'running', 'detail': ''}])
        self.reload()
        self.assertEqual((self.build.status, self.build.image, self.build.stack),
                         ('success', 'olymphost/p%d:b%d' % (self.project.id, b), 'django'))
        self.assertIsNotNone(self.build.finished)
        self.assertEqual((self.project.status, self.project.current_build, self.project.detected_stack,
                          self.project.last_commit, self.project.last_commit_message),
                         ('running', self.build, 'django', 'c' * 40, 'First'))
        self.notices['build_failed'].assert_not_called()
        self.notices['build_fixed'].assert_not_called()
        # Late or repeated news change nothing.
        self.sync([{'type': 'build', 'build': b, 'status': 'building', 'log': 'late\n'},
                   {'type': 'ack', 'id': self.deploy['id'], 'ok': False, 'error': 'again'}])
        self.reload()
        self.assertNotIn('late', self.build.log)
        self.assertTrue(AgentCommand.objects.get(pk=self.deploy['id']).ok)

    def test_failed_then_fixed(self):
        b = self.build.id
        self.sync([{'type': 'build', 'build': b, 'status': 'failed', 'log': '', 'error': 'the application did not '
                    'start: exit 1', 'image': '', 'stack': '', 'commit': '', 'message': ''},
                   {'type': 'state', 'project': self.project.id, 'status': 'error', 'detail': 'exit 1'}])
        self.reload()
        self.assertEqual((self.build.status, self.project.status, self.project.status_detail),
                         ('failed', 'error', 'exit 1'))
        self.notices['build_failed'].assert_called_once_with(self.build)
        second = service.queue_build(self.project, trigger=HostedBuild.MANUAL)
        self.sync([{'type': 'build', 'build': second.id, 'status': 'success', 'log': '', 'error': '',
                    'image': 'img2', 'stack': 'django', 'commit': 'c' * 40, 'message': 'First'}])
        second.refresh_from_db()
        self.notices['build_fixed'].assert_called_once_with(second)

    def test_cancelled_by_a_newer_build(self):
        self.sync([{'type': 'build', 'build': self.build.id, 'status': 'cancelled', 'log': '', 'error': 'newer build'}])
        self.reload()
        self.assertEqual((self.build.status, self.build.error), ('cancelled', 'newer build'))
        self.notices['build_failed'].assert_not_called()

    def test_deploy_refused_by_the_agent(self):
        self.sync([{'type': 'ack', 'id': self.deploy['id'], 'ok': False, 'error': 'no project or build'}])
        self.reload()
        self.assertEqual((self.build.status, self.build.error), ('failed', 'no project or build'))
        self.assertEqual(self.project.status, 'error')

    def test_log_is_capped(self):
        chunk = 'x' * (100 * 1024)
        for _n in range(4):
            self.sync([{'type': 'build', 'build': self.build.id, 'status': 'building', 'log': chunk}])
        self.reload()
        self.assertLessEqual(len(self.build.log), HostedBuild.LOG_LIMIT + 10)

    def running(self):
        self.sync([{'type': 'build', 'build': self.build.id, 'status': 'success', 'log': '', 'error': '',
                    'image': 'img1', 'stack': 'django', 'commit': 'c' * 40, 'message': 'First'},
                   {'type': 'ack', 'id': self.deploy['id'], 'ok': True, 'error': ''}])
        self.reload()

    def test_running_project_events(self):
        self.running()
        p = self.project.id
        metrics = {'type': 'metrics', 'vm': {'cpu': 12.5, 'mem_used': 2048, 'mem_total': 7900, 'disk_used': 30000,
                                             'disk_total': 120000, 'awake': 1, 'sleeping': 0},
                   'projects': {str(p): {'cpu': 3.1, 'mem': 120, 'disk': 50, 'visits': 4}}}
        service.watch_logs(self.project)
        answer = self.sync([{'type': 'logs', 'project': p, 'lines': 'GET / 200\n'}, metrics,
                            {'type': 'visit', 'project': p},
                            {'type': 'backup', 'project': p, 'ok': True, 'size': 4096, 'error': ''},
                            {'type': 'state', 'project': p, 'status': 'sleeping', 'detail': 'limit'}])
        self.assertEqual(answer['watch'], [p])
        self.assertEqual(service.runtime_log(self.project), ('GET / 200\n', 10))
        self.ingest.assert_called_once_with(mock.ANY, metrics)
        self.assertEqual(self.ingest.call_args[0][0].pk, self.agent.pk)
        self.reload()
        self.assertIsNotNone(self.project.last_visit)
        self.assertEqual((self.project.backup_size, self.project.status, self.project.status_detail),
                         (4096, 'sleeping', 'limit'))
        self.assertIsNotNone(self.project.backup_at)
        self.notices['slept_by_limit'].assert_called_once()
        self.sync([{'type': 'state', 'project': p, 'status': 'sleeping', 'detail': 'limit'}])
        self.notices['slept_by_limit'].assert_called_once()

    def test_abuse_blocks_the_project(self):
        self.running()
        p = self.project.id
        answer = self.sync([{'type': 'state', 'project': p, 'status': 'stopped', 'detail': 'mining'},
                            {'type': 'abuse', 'project': p, 'reason': 'mining'}])
        self.reload()
        self.assertEqual(self.project.status, 'blocked')
        self.assertEqual(self.project.blocked_reason, _(sync.ABUSE['mining']))
        self.notices['blocked'].assert_called_once()
        apply = [c for c in answer['commands'] if c['kind'] == 'apply']
        self.assertTrue(apply and apply[0]['spec']['blocked'])
        self.sync([{'type': 'abuse', 'project': p, 'reason': 'disk'}])
        self.reload()
        self.assertEqual(self.project.blocked_reason, _(sync.ABUSE['disk']))

    def test_a_broken_event_does_not_stop_the_others(self):
        self.ingest.side_effect = RuntimeError('broken')
        self.sync([{'type': 'metrics', 'vm': {}, 'projects': {}}, 'junk', {'type': 'nope'},
                   {'type': 'state', 'project': 'x', 'status': 'running'},
                   {'type': 'state', 'project': self.project.id, 'status': 'flying'},
                   {'type': 'build', 'build': 999999, 'status': 'success'},
                   {'type': 'visit', 'project': self.project.id}])
        self.reload()
        self.assertIsNotNone(self.project.last_visit)

    def test_rollback_ack(self):
        self.running()
        second = service.queue_build(self.project, trigger=HostedBuild.MANUAL)
        self.sync([{'type': 'build', 'build': second.id, 'status': 'success', 'log': '', 'error': '',
                    'image': 'img2', 'stack': 'django', 'commit': 'd' * 40, 'message': 'Second'}])
        self.reload()
        target = service.rollback(self.project)
        self.assertEqual(target, self.build)
        command = [c for c in self.sync()['commands'] if c['kind'] == 'rollback'][0]
        self.assertEqual(command['image'], 'img1')
        self.assertTrue(command['spec']['clone_url'].startswith('https://x-access-token:'))
        self.sync([{'type': 'ack', 'id': command['id'], 'ok': True, 'error': ''}])
        self.reload()
        self.assertEqual((self.project.current_build, self.project.last_commit), (self.build, 'c' * 40))

    def test_archive_unarchive_delete(self):
        self.running()
        service.archive(self.project)
        command = self.sync()['commands'][0]
        self.sync([{'type': 'state', 'project': self.project.id, 'status': 'archived', 'detail': ''},
                   {'type': 'ack', 'id': command['id'], 'ok': True, 'error': ''}])
        self.reload()
        self.assertEqual(self.project.status, 'archived')
        self.assertIsNotNone(self.project.archived_at)
        service.unarchive(self.project)
        command = self.sync()['commands'][0]
        self.assertEqual(command['kind'], 'unarchive')
        self.assertTrue(command['spec']['clone_url'])
        self.sync([{'type': 'ack', 'id': command['id'], 'ok': False, 'error': 'the application did not start'}])
        self.reload()
        self.assertEqual((self.project.status, self.project.status_detail),
                         ('archived', 'the application did not start'))
        service.unarchive(self.project)
        command = self.sync()['commands'][0]
        self.sync([{'type': 'state', 'project': self.project.id, 'status': 'running', 'detail': ''},
                   {'type': 'ack', 'id': command['id'], 'ok': True, 'error': ''}])
        self.reload()
        self.assertEqual((self.project.status, self.project.archived_at), ('running', None))
        service.delete_project(self.project)
        command = self.sync()['commands'][0]
        self.sync([{'type': 'state', 'project': self.project.id, 'status': 'stopped', 'detail': ''}])
        self.reload()
        self.assertEqual(self.project.status, 'deleting')        # the agent's news do not bring it back
        self.sync([{'type': 'ack', 'id': command['id'], 'ok': True, 'error': ''}])
        self.assertFalse(HostedProject.objects.filter(pk=self.project.pk).exists())

    def test_delete_again_and_own_domains(self):
        from judge.models import HostedDomain
        self.running()
        HostedDomain.objects.create(project=self.project, domain='shop.example.kg')
        service.delete_project(self.project)
        command = self.sync()['commands'][0]
        self.sync([{'type': 'ack', 'id': command['id'], 'ok': False, 'error': 'docker failed'}])
        self.reload()
        self.assertEqual((self.project.status, self.project.status_detail), ('deleting', 'docker failed'))
        service.delete_project(self.project)                       # pressed again: the command goes once more
        service.delete_project(self.project)                       # still pending: not twice
        commands = self.sync()['commands']
        self.assertEqual([c['kind'] for c in commands], ['delete'])
        with mock.patch('judge.utils.hosting.cloudflare.remove_custom_domain') as removed:
            with self.captureOnCommitCallbacks(execute=True):
                self.sync([{'type': 'ack', 'id': commands[0]['id'], 'ok': True, 'error': ''}])
        removed.assert_called_once_with('shop.example.kg')
        self.assertFalse(HostedProject.objects.filter(pk=self.project.pk).exists())
        self.assertFalse(HostedDomain.objects.exists())


@override_settings(OLYMP_DEVELOPERS=('boss',))
class LogBufferTest(AgentCase):
    def test_cap_and_positions(self):
        line = 'y' * 99 + '\n'
        for _n in range(3000):
            sync.append_log(1, line)
        text, end = sync.read_log(1)
        self.assertEqual(end, 300000)
        self.assertLessEqual(len(text), sync.LOG_LIMIT)
        self.assertTrue(text.startswith('y'))
        self.assertEqual(sync.read_log(1, end - 100), (line, end))
        self.assertEqual(sync.read_log(1, 'bad')[1], end)

    def test_a_new_watch_starts_a_new_part(self):
        project = HostedProject(id=5)
        sync.watch(project)
        sync.append_log(5, 'first 200 lines\n')
        self.assertEqual(sync.read_log(5), ('first 200 lines\n', 16))
        cache.set(sync.WATCH_KEY, {})                     # the page was closed for a while
        sync.watch(project)
        self.assertEqual(sync.read_log(5), ('', 16))
        sync.append_log(5, 'again\n')
        self.assertEqual(sync.read_log(5, 16), ('again\n', 22))


class NginxTest(SimpleTestCase):
    """server-config: the agent reaches the site by http://10.20.30.226 and through the proxy, without guest limits."""

    def test_locations(self):
        with open(NGINX) as f:
            text = f.read()
        main, plain = text.split('\nserver {')[1:3]
        for server in (main, plain):
            block = server[server.index('location ^~ /projects/agent/ {'):]
            block = block[:block.index('}')]
            self.assertIn('proxy_pass http://127.0.0.1:8000;', block)
            self.assertIn('proxy_set_header Host $host;', block)
            self.assertIn('proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;', block)
            self.assertNotIn('guest_', block)
        webhook = main[main.index('location = /projects/github/webhook {'):]
        self.assertIn('client_max_body_size 2m;', webhook[:webhook.index('}')])
        self.assertIn('allow 10.0.0.0/8;', plain)
        # Port 80 answers 404 to anything else, but not before the agent's location is chosen.
        self.assertNotIn('\n    return 404', plain)
        self.assertIn('location / {\n        return 404;', plain)
