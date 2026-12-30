import os
import unittest

import fakes
from olymphost import backups


class BackupsTest(unittest.TestCase):
    def setUp(self):
        self.clock = fakes.Clock()
        self.agent, self.docker, _ = fakes.make_agent(clock=self.clock)
        self.runtime = self.agent.runtime
        self.backups = self.agent.backups

    def project(self, pid=1, **spec):
        p = self.runtime.ensure(pid, fakes.spec(pid, **spec))
        p['image'] = 'olymphost/p%d:b1' % pid
        p['status'] = 'running'
        self.runtime.prepare(p)
        return p

    def test_one_copy(self):
        p = self.project(database='mariadb')
        self.assertTrue(self.backups.backup(p))
        self.clock.advance(86400)
        self.assertTrue(self.backups.backup(p))
        folder = self.backups.nightly_dir(1)
        files = os.listdir(folder)
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].startswith('db-20251230') and files[0].endswith('.sql.gz'), files)
        event = [e for e in fakes.drain(self.agent) if e['type'] == 'backup'][-1]
        self.assertEqual(set(event), {'type', 'project', 'ok', 'size', 'error'})
        self.assertTrue(event['ok'])

    def test_pocketbase_data(self):
        p = self.project(3, kind='app', database='')
        p['stack'] = 'pocketbase'
        self.assertTrue(self.backups.backup(p))
        self.assertEqual([f[:5] for f in os.listdir(self.backups.nightly_dir(3))], ['data-'])
        self.assertEqual(self.backups.restore(p), '')
        self.assertTrue(any(c[0] == 'untar' and c[1] == 'olymphost-data-3' for c in self.docker.calls))

    def test_nothing_to_back_up(self):
        p = self.project(database='')
        self.assertIsNone(self.backups.backup(p))

    def test_failed_backup_keeps_the_old_copy(self):
        p = self.project(database='postgres')
        self.backups.backup(p)
        self.clock.advance(86400)

        def broken(*args, **kwargs):
            raise backups.DockerError('disk full')
        self.docker.exec_to_file = broken
        self.assertFalse(self.backups.backup(p))
        files = os.listdir(self.backups.nightly_dir(1))
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].startswith('db-20251229'))
        event = [e for e in fakes.drain(self.agent) if e['type'] == 'backup'][-1]
        self.assertEqual((event['ok'], event['error']), (False, 'disk full'))

    def test_prune_keeps_ours_and_never_base_images(self):
        p = self.project()
        p['images'] = [{'build': 3, 'image': 'olymphost/p1:b3'}, {'build': 2, 'image': 'olymphost/p1:b2'}]
        p['image'] = 'olymphost/p1:b1'
        for tag in ('olymphost/p1:b1', 'olymphost/p1:b2', 'olymphost/p1:b3', 'olymphost/p1:b0',
                    'olymphost/p9:b1'):
            self.docker.images_[tag] = {'olymphost.project': tag[11]}
        self.docker.images_['nginx:1.28-alpine'] = {}
        self.backups.prune()
        self.assertEqual(sorted(self.docker.images_), ['nginx:1.28-alpine', 'olymphost/p1:b1', 'olymphost/p1:b2',
                                                       'olymphost/p1:b3'])
        self.assertIn(('prune',), self.docker.calls)
        self.assertIn(('builder prune', 'olymphost', 6), self.docker.calls)

    def test_prune_spares_the_build_in_progress(self):
        self.docker.images_['olymphost/p4:b7'] = {'olymphost.project': 4}
        self.backups.busy = lambda pid: pid == 4
        self.backups.prune()
        self.assertIn('olymphost/p4:b7', self.docker.images_)

    def test_nothing_left_when_no_project_is(self):
        self.assertTrue(self.backups.prune_when_empty())
        self.assertIn(('builder_prune_all', 'olymphost'), self.docker.calls)
        self.assertIn(('prune_volumes',), self.docker.calls)
        self.docker.calls.clear()
        self.project()
        self.assertFalse(self.backups.prune_when_empty())
        self.assertNotIn(('builder_prune_all', 'olymphost'), self.docker.calls)

    def test_only_unnamed_volumes_go(self):
        from types import SimpleNamespace
        from olymphost.docker import Docker
        docker, ran = Docker(), []
        unnamed = 'ab' * 32

        def run(args, **kwargs):
            ran.append(args)
            out = ('%s\nolymphost-data-1\nmy-db\n' % unnamed).encode() if args[:2] == ['volume', 'ls'] else b''
            return SimpleNamespace(returncode=0, stdout=out, stderr=b'')
        docker._run = run
        docker.prune_anonymous_volumes()
        self.assertEqual([a for a in ran if a[:2] == ['volume', 'rm']], [['volume', 'rm', unnamed]])

    def test_truncate(self):
        path = self.agent.settings.access_log
        with open(path, 'w') as f:
            f.write('x' * 2048)
        self.assertFalse(self.backups.truncate_logs(1))
        self.assertTrue(self.backups.truncate_logs(0))
        self.assertEqual(os.path.getsize(path), 0)

    def test_nightly(self):
        a = self.project(1, database='postgres')
        b = self.project(2, database='postgres')
        b['status'] = 'archived'
        self.backups.nightly()
        self.assertTrue(os.listdir(self.backups.nightly_dir(1)))
        self.assertFalse(os.path.isdir(self.backups.nightly_dir(2)))
        self.assertTrue(a)


class DatabasesTest(unittest.TestCase):
    def setUp(self):
        self.agent, self.docker, _ = fakes.make_agent()
        self.dbs = self.agent.dbs

    def test_postgres_rights(self):
        self.docker.exec_results = [(0, b'', b''), (0, b'\n', b'')]
        db = self.dbs.ensure(5, 'postgres')
        sql = b'\n'.join(c[2] or b'' for c in self.docker.exec_calls).decode()
        self.assertIn('REVOKE CONNECT ON DATABASE postgres FROM PUBLIC', sql)
        self.assertIn('CREATE ROLE p5 LOGIN PASSWORD', sql)
        self.assertIn('CREATE DATABASE p5 OWNER p5', sql)
        self.assertIn('REVOKE CONNECT, TEMPORARY ON DATABASE p5 FROM PUBLIC', sql)
        self.assertEqual((db['name'], db['user'], db['port'], db['host']), ('p5', 'p5', 5432, 'olymphost-postgres'))
        self.assertEqual(len(db['password']), 32)
        again = self.dbs.ensure(5, 'postgres', db)
        self.assertEqual(again['password'], db['password'])

    def test_mariadb(self):
        db = self.dbs.ensure(6, 'mariadb')
        name, command, sql = self.docker.exec_calls[-1]
        self.assertEqual(name, 'olymphost-mariadb')
        self.assertNotIn(db['password'], ' '.join(command))
        self.assertIn(b"GRANT ALL PRIVILEGES ON `p6`.* TO 'p6'@'%'", sql)
        self.assertEqual(db['port'], 3306)
        self.assertTrue(backups.databases.url(db).startswith('mysql://p6:'))

    def test_none_and_errors(self):
        self.assertIsNone(self.dbs.ensure(1, ''))
        self.docker.exec_results = [(1, b'', b'FATAL: nope')]
        with self.assertRaises(backups.databases.DatabaseError):
            self.dbs.ensure(1, 'postgres')
        with self.assertRaises(backups.databases.DatabaseError):
            self.dbs.drop({'engine': 'postgres', 'name': 'x; DROP'})


if __name__ == '__main__':
    unittest.main()
