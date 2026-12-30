"""The agent's signing must match the site's (judge/utils/hosting/protocol.py and judge/test_hosting_protocol.py)."""
import unittest

import fakes  # noqa: F401
from olymphost import protocol


class ProtocolTest(unittest.TestCase):
    KEY = 'k' * 64

    def test_example(self):
        self.assertEqual(protocol.sign(self.KEY, 1767000000000, '/projects/agent/sync', b'{"events": []}'),
                         'c86bdd6def9f6e3f1458de0974a220b2125f5214d0949f69865f33745652a8d9')
        self.assertEqual(protocol.sign(self.KEY, '1767000000000', '/projects/agent/sync', b'{"events": []}'),
                         'c86bdd6def9f6e3f1458de0974a220b2125f5214d0949f69865f33745652a8d9')
        self.assertEqual(protocol.fingerprint(self.KEY), '2519b49bcf69feac')

    def test_verify(self):
        good = protocol.sign(self.KEY, 5, '/p', b'x')
        self.assertTrue(protocol.verify(self.KEY, 5, '/p', b'x', good))
        self.assertFalse(protocol.verify(self.KEY, 5, '/p', b'y', good))
        self.assertFalse(protocol.verify(self.KEY, 6, '/p', b'x', good))
        self.assertFalse(protocol.verify('', 5, '/p', b'x', good))
        self.assertFalse(protocol.verify(self.KEY, 5, '/p', b'x', ''))

    def test_fresh(self):
        now = 1767000000000
        self.assertTrue(protocol.fresh(now - 1000, now - 2000, now))
        self.assertFalse(protocol.fresh(now - 1000, now - 1000, now))
        self.assertFalse(protocol.fresh(now - protocol.SKEW_MS - 1, 0, now))
        self.assertFalse(protocol.fresh('x', 0, now))

    def test_same_lists_as_the_site(self):
        self.assertIn('restore_db', protocol.COMMANDS)
        self.assertEqual(protocol.EVENTS, ('ack', 'build', 'state', 'logs', 'metrics', 'visit', 'abuse', 'backup'))


if __name__ == '__main__':
    unittest.main()
