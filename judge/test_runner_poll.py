"""The runner's interactive session over plain HTTP must not block on a large first message."""
import json
import os
import sys
import threading
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase

RUNNER = os.path.join(settings.BASE_DIR, 'runner')


@skipUnless(os.name == 'posix', 'the runner works on Linux only')
class PollSessionTests(SimpleTestCase):
    def setUp(self):
        sys.path.insert(0, RUNNER)
        self.addCleanup(sys.path.remove, RUNNER)
        import server
        self.runner = server

    def test_large_project_does_not_hang_the_start(self):
        received = threading.Event()
        sizes = []

        def serve(_server, sock):
            _opcode, raw = self.runner.ws.recv_frame(sock)
            sizes.append(len(json.loads(raw)['source']))
            received.set()

        with patch.object(self.runner, 'serve_session', serve), \
                patch.object(self.runner.ws, 'recv_frame', wraps=self.runner.ws.recv_frame):
            session = self.runner.PollSession()
            starter = threading.Thread(target=session.start, args=(None, {'source': 'x' * 600000}), daemon=True)
            starter.start()
            starter.join(10)
            self.assertFalse(starter.is_alive(), 'start() blocked')
            self.assertTrue(received.wait(10))
        self.assertEqual(sizes, [600000])
