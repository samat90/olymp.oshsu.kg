import os
import time
import unittest

import fakes
from olymphost.runtime import container_name
from olymphost.site import Refused, SiteError


def wait_idle(agent, seconds=5):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if agent.queues.idle():
            return
        time.sleep(0.01)
    raise AssertionError('commands still running')


class CommandsTest(unittest.TestCase):
    def setUp(self):
        self.agent, self.docker, self.site = fakes.make_agent()
        self.runtime = self.agent.runtime

    def send(self, *commands):
        self.agent.receive(list(commands))
        wait_idle(self.agent)
        return [e for e in fakes.drain(self.agent) if e['type'] == 'ack']

    def running(self, pid=1, **spec):
        p = self.runtime.ensure(pid, fakes.spec(pid, **spec))
        p['image'] = 'olymphost/p%d:b1' % pid
        self.docker.images_[p['image']] = {'olymphost.project': pid}
        self.runtime.start(p)
        self.runtime.set_status(p, 'running')
        fakes.drain(self.agent)
        return p

    def test_deploy_is_acknowledged_at_once_and_once(self):
        command = {'id': 5, 'kind': 'deploy', 'project': 1, 'build': 9, 'spec': fakes.spec(1)}
        acks = self.send(command)
        self.assertEqual(acks, [{'type': 'ack', 'id': 5, 'ok': True, 'error': ''}])
        self.assertEqual([j['build'] for j in self.agent.builder.queue], [9])
        acks = self.send(command)               # sent again: the same answer, no second build
        self.assertEqual(acks, [{'type': 'ack', 'id': 5, 'ok': True, 'error': ''}])
        self.assertEqual(len(self.agent.builder.queue), 1)

    def test_unknown_and_bad(self):
        acks = self.send({'id': 1, 'kind': 'explode', 'project': 1}, {'id': 2, 'kind': 'stop', 'project': None},
                         {'id': 3, 'kind': 'deploy', 'project': 1})
        self.assertEqual([(a['id'], a['ok']) for a in acks], [(1, False), (2, False), (3, False)])

    def test_stop_start_restart(self):
        p = self.running()
        acks = self.send({'id': 1, 'kind': 'stop', 'project': 1})
        self.assertTrue(acks[0]['ok'])
        self.assertEqual(p['status'], 'stopped')
        self.assertFalse(self.docker.containers_[container_name(1)]['running'])
        self.send({'id': 2, 'kind': 'start', 'project': 1})
        self.assertEqual(p['status'], 'running')
        acks = self.send({'id': 3, 'kind': 'restart', 'project': 1})
        self.assertTrue(acks[0]['ok'])
        self.assertIn(('stop', container_name(1)), self.docker.calls)

    def test_start_failure_is_reported(self):
        p = self.running()
        self.runtime.stop(p)
        self.docker.start_fails.add(p['image'])
        acks = self.send({'id': 1, 'kind': 'start', 'project': 1})
        self.assertFalse(acks[0]['ok'])
        self.assertEqual(p['status'], 'error')

    def test_apply_recreates_with_new_settings(self):
        p = self.running()
        spec = fakes.spec(1, env={'NEW': '1'}, hosts=['app1.oshsu.xyz', 'shop.example.com'])
        self.send({'id': 1, 'kind': 'apply', 'project': 1, 'spec': spec})
        self.assertEqual(self.docker.containers_[container_name(1)]['env']['NEW'], '1')
        self.assertIn('shop.example.com', fakes.read(os.path.join(self.agent.settings.dynamic_dir, 'routes.yml')))
        self.assertEqual(p['status'], 'running')

    def test_apply_block_and_unblock(self):
        p = self.running()
        self.send({'id': 1, 'kind': 'apply', 'project': 1, 'spec': fakes.spec(1, blocked=True)})
        self.assertEqual(p['status'], 'blocked')
        acks = self.send({'id': 2, 'kind': 'start', 'project': 1})
        self.assertEqual((acks[0]['ok'], acks[0]['error']), (False, 'blocked'))
        self.send({'id': 3, 'kind': 'apply', 'project': 1, 'spec': fakes.spec(1, blocked=False)})
        self.assertEqual(p['status'], 'sleeping')

    def test_apply_always_on_wakes(self):
        p = self.running()
        self.runtime.sleep(p)
        self.send({'id': 1, 'kind': 'apply', 'project': 1, 'spec': fakes.spec(1, always_on=True)})
        for _ in range(200):
            if p['status'] == 'running':
                break
            time.sleep(0.01)
        self.assertEqual(p['status'], 'running')

    def test_delete(self):
        p = self.running(database='postgres')
        self.runtime.prepare(p)
        acks = self.send({'id': 1, 'kind': 'delete', 'project': 1})
        self.assertTrue(acks[0]['ok'])
        self.assertIsNone(self.runtime.get(1))
        self.assertNotIn(container_name(1), self.docker.containers_)
        self.assertNotIn('olymphost/p1:b1', self.docker.images_)
        self.assertNotIn('olymphost-data-1', self.docker.volumes)
        self.assertFalse(os.path.exists(self.agent.store.project_path(1)))
        self.assertTrue(any(b'DROP DATABASE IF EXISTS p1' in (c[2] or b'') for c in self.docker.exec_calls))
        self.assertIn(('builder_prune_all', self.agent.settings.builder), self.docker.calls)
        self.assertIn(('prune_volumes',), self.docker.calls)
        acks = self.send({'id': 2, 'kind': 'delete', 'project': 7})     # unknown: still fine
        self.assertTrue(acks[0]['ok'])

    def test_archive_and_unarchive(self):
        p = self.running(database='postgres')
        self.runtime.prepare(p)
        acks = self.send({'id': 1, 'kind': 'archive', 'project': 1})
        self.assertTrue(acks[0]['ok'], acks)
        self.assertEqual(p['status'], 'archived')
        folder = self.agent.backups.archive_dir(1)
        self.assertEqual(sorted(os.listdir(folder)), ['data.tar.gz', 'db.dump', 'project.json'])
        self.assertNotIn(container_name(1), self.docker.containers_)
        self.assertNotIn('olymphost-data-1', self.docker.volumes)
        acks = self.send({'id': 2, 'kind': 'unarchive', 'project': 1, 'spec': fakes.spec(1)})
        self.assertEqual(acks, [])                           # acknowledged after the build
        job = self.agent.builder.queue[0]
        self.assertTrue(job['unarchive'])
        self.assertEqual(job['ack'], 2)

    def test_backup_and_restore(self):
        p = self.running(database='postgres')
        self.runtime.prepare(p)
        acks = self.send({'id': 1, 'kind': 'restore_db', 'project': 1})
        self.assertEqual(acks[0]['error'], 'no backup')
        self.agent.receive([{'id': 2, 'kind': 'backup', 'project': 1}])
        wait_idle(self.agent)
        found = fakes.drain(self.agent)
        backup = [e for e in found if e['type'] == 'backup'][0]
        self.assertEqual((backup['project'], backup['ok'], backup['error']), (1, True, ''))
        self.assertGreater(backup['size'], 0)
        self.assertTrue([e for e in found if e['type'] == 'ack'][0]['ok'])
        acks = self.send({'id': 3, 'kind': 'restore_db', 'project': 1})
        self.assertTrue(acks[0]['ok'], acks)
        self.assertTrue(any(c[1][0] == 'pg_restore' for c in self.docker.exec_calls))

    def test_rollback(self):
        p = self.running()
        acks = self.send({'id': 1, 'kind': 'rollback', 'project': 1, 'build': 1, 'image': 'olymphost/p1:b0',
                          'spec': fakes.spec(1)})
        self.assertEqual((acks[0]['ok'], acks[0]['error']), (False, 'image gone'))
        self.docker.images_['olymphost/p1:b0'] = {}
        acks = self.send({'id': 2, 'kind': 'rollback', 'project': 1, 'build': 0, 'image': 'olymphost/p1:b0',
                          'spec': fakes.spec(1)})
        self.assertTrue(acks[0]['ok'])
        self.assertEqual(p['image'], 'olymphost/p1:b0')
        self.assertEqual(self.docker.containers_[container_name(1)]['image'], 'olymphost/p1:b0')

    def test_cancel_and_config(self):
        self.agent.receive([{'id': 1, 'kind': 'deploy', 'project': 1, 'build': 4, 'spec': fakes.spec(1)}])
        acks = self.send({'id': 2, 'kind': 'cancel', 'project': 1, 'build': 4},
                         {'id': 3, 'kind': 'config', 'project': None,
                          'config': {'max_awake': 7, 'site_urls': ['http://a', 'https://b'], 'junk': 1}})
        self.assertTrue(all(a['ok'] for a in acks))
        self.assertEqual(self.agent.store.config['max_awake'], 7)
        self.assertNotIn('junk', self.agent.store.config)
        self.assertEqual(self.site.urls, ['http://a', 'https://b'])


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.agent, self.docker, self.site = fakes.make_agent()

    def test_answer_is_applied(self):
        self.site.answers.append({'commands': [{'id': 1, 'kind': 'config', 'project': None, 'config': {}}],
                                  'watch': [3, 'x'], 'config': {'sleep_minutes': 30}, 'next': 1})
        self.agent.events.add({'type': 'visit', 'project': 1})
        self.agent.sync_once()
        self.assertEqual(self.site.sent, [{'type': 'visit', 'project': 1}])
        self.assertEqual(self.agent.store.config['sleep_minutes'], 30)
        self.assertEqual(self.agent.logwatch.watched, {3})
        self.assertEqual(self.agent.interval, 1)
        self.agent.sync_once()
        self.assertEqual(self.site.sent[-1], {'type': 'ack', 'id': 1, 'ok': True, 'error': ''})
        self.assertEqual(self.agent.interval, 3)

    def test_failed_request_keeps_events(self):
        self.site.answers.append(SiteError('down'))
        self.agent.events.add({'type': 'visit', 'project': 1})
        with self.assertRaises(SiteError):
            self.agent.sync_once()
        self.assertEqual(len(self.agent.events), 1)

    def test_refused_goes_back_to_pairing(self):
        self.site.answers.append(Refused('403'))
        self.site.pair_status = 'active'
        calls = []
        original = self.agent.pair

        def pair():
            calls.append(1)
            self.agent.stop_event.set()
            return original()
        self.agent.pair = pair
        self.agent.sync_loop()
        self.assertEqual(calls, [1])

    def test_info(self):
        info = self.agent.info()
        self.assertEqual(info['fingerprint'], self.agent.fingerprint)
        self.assertEqual(len(self.agent.store.agent['key']), 64)


if __name__ == '__main__':
    unittest.main()
