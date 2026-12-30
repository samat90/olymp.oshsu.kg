"""The agent's requests against a small site that signs like the real one."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import fakes  # noqa: F401
from olymphost import protocol
from olymphost.site import Refused, SiteClient, SiteError

KEY = 'a' * 64


class Site:
    def __init__(self, key=KEY, bad_sign=False, refuse=False):
        self.key = key
        self.bad_sign = bad_sign
        self.refuse = refuse
        self.requests = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
                site.requests.append((self.path, dict(self.headers), body))
                if self.path.endswith('/pair'):
                    return self.answer(200, {'status': 'pending'}, signed=False)
                ok = protocol.verify(site.key, self.headers.get('X-Time'), self.path, body,
                                     self.headers.get('X-Sign'))
                if site.refuse or not ok:
                    return self.answer(403, {'error': 'no'}, signed=False)
                self.answer(200, {'commands': [{'id': 1, 'kind': 'stop', 'project': 2}], 'watch': [],
                                  'config': None, 'next': 3})

            def answer(self, code, data, signed=True):
                raw = json.dumps(data).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                if signed:
                    stamp = protocol.now_ms()
                    self.send_header('X-Time', str(stamp))
                    good = protocol.sign(site.key, stamp, self.path, raw)
                    self.send_header('X-Sign', 'f' * 64 if site.bad_sign else good)
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = 'http://127.0.0.1:%d' % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class SiteClientTest(unittest.TestCase):
    def test_pair_and_sync(self):
        site = Site()
        try:
            client = SiteClient('vm-1', KEY, [site.url])
            self.assertEqual(client.pair({'hostname': 'x'}), 'pending')
            path, headers, body = site.requests[0]
            self.assertEqual(json.loads(body)['key'], KEY)
            answer = client.sync([{'type': 'visit', 'project': 2}])
            self.assertEqual(answer['commands'][0]['kind'], 'stop')
            path, headers, body = site.requests[1]
            self.assertEqual(path, '/projects/agent/sync')
            self.assertEqual(headers['X-Agent'], 'vm-1')
            self.assertEqual(json.loads(body)['events'], [{'type': 'visit', 'project': 2}])
        finally:
            site.close()

    def test_tries_the_next_address(self):
        site = Site()
        try:
            client = SiteClient('vm-1', KEY, ['http://127.0.0.1:9', site.url])
            self.assertEqual(client.sync([])['next'], 3)
            self.assertEqual(client.preferred, 1)
            client.sync([])
            self.assertEqual(len(site.requests), 2)
        finally:
            site.close()

    def test_bad_answer_signature(self):
        site = Site(bad_sign=True)
        try:
            with self.assertRaises(SiteError):
                SiteClient('vm-1', KEY, [site.url]).sync([])
        finally:
            site.close()

    def test_refused(self):
        site = Site(refuse=True)
        try:
            with self.assertRaises(Refused):
                SiteClient('vm-1', KEY, [site.url]).sync([])
        finally:
            site.close()

    def test_a_refusing_address_is_passed_over(self):
        other, site = Site(refuse=True), Site()
        try:
            self.assertEqual(SiteClient('vm-1', KEY, [other.url, site.url]).sync([])['next'], 3)
        finally:
            other.close()
            site.close()

    def test_nothing_answers(self):
        with self.assertRaises(SiteError):
            SiteClient('vm-1', KEY, ['http://127.0.0.1:9']).sync([])

    def test_set_urls(self):
        client = SiteClient('vm-1', KEY, ['http://a'])
        client.set_urls(['ftp://x', 'https://b/', 5])
        self.assertEqual(client.urls, ['https://b'])
        client.set_urls([])
        self.assertEqual(client.urls, ['https://b'])


if __name__ == '__main__':
    unittest.main()
