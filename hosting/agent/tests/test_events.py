import unittest

import fakes  # noqa: F401
from olymphost import events


class EventsTest(unittest.TestCase):
    def test_build_logs_merge(self):
        q = events.EventQueue()
        q.add({'type': 'build', 'build': 1, 'status': 'building', 'log': 'a'})
        q.add({'type': 'build', 'build': 1, 'status': 'building', 'log': 'b', 'stack': 'react'})
        q.add({'type': 'build', 'build': 1, 'status': 'success', 'log': '', 'image': 'x'})
        batch = q.take()
        self.assertEqual(len(batch), 2)
        self.assertEqual(batch[0]['log'], 'ab')
        self.assertEqual(batch[0]['stack'], 'react')
        self.assertEqual(batch[1]['status'], 'success')

    def test_logs_merge_and_metrics_newest(self):
        q = events.EventQueue()
        q.add({'type': 'logs', 'project': 1, 'lines': 'a\n'})
        q.add({'type': 'logs', 'project': 1, 'lines': 'b\n'})
        q.add({'type': 'metrics', 'vm': {'cpu': 1}, 'projects': {}}, urgent=False)
        q.add({'type': 'ack', 'id': 1, 'ok': True, 'error': ''})
        q.add({'type': 'metrics', 'vm': {'cpu': 2}, 'projects': {}}, urgent=False)
        batch = q.take()
        self.assertEqual([e['type'] for e in batch], ['logs', 'ack', 'metrics'])
        self.assertEqual(batch[0]['lines'], 'a\nb\n')
        self.assertEqual(batch[2]['vm']['cpu'], 2)

    def test_news_flag(self):
        q = events.EventQueue()
        q.add({'type': 'metrics'}, urgent=False)
        self.assertFalse(q.news.is_set())
        q.add({'type': 'state', 'project': 1, 'status': 'running', 'detail': ''})
        self.assertTrue(q.news.is_set())
        q.take()
        self.assertFalse(q.news.is_set())

    def test_give_back_keeps_order(self):
        q = events.EventQueue()
        q.add({'type': 'ack', 'id': 1, 'ok': True, 'error': ''})
        batch = q.take()
        q.add({'type': 'ack', 'id': 2, 'ok': True, 'error': ''})
        q.give_back(batch)
        self.assertEqual([e['id'] for e in q.take()], [1, 2])

    def test_batch_size(self):
        q = events.EventQueue()
        for i in range(5):
            q.add({'type': 'build', 'build': i, 'status': 'building', 'log': 'x' * 400000})
        first = q.take()
        self.assertEqual(len(first), 2)
        self.assertTrue(q.news.is_set())
        self.assertEqual(len(q.take()), 2)

    def test_shrink_keeps_newest_state(self):
        q = events.EventQueue()
        old = events.MAX_PENDING
        events.MAX_PENDING = 5
        try:
            for i in range(4):
                q.add({'type': 'state', 'project': 1, 'status': 's%d' % i, 'detail': ''})
                q.add({'type': 'visit', 'project': 1})
            batch = q.take()
        finally:
            events.MAX_PENDING = old
        self.assertEqual([e.get('status') for e in batch if e['type'] == 'state'][-1], 's3')
        self.assertLessEqual(len(batch), 5)


if __name__ == '__main__':
    unittest.main()
