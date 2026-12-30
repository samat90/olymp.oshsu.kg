import threading
import unittest
import urllib.error
import urllib.request

import fakes
from olymphost import waker


class WakerTest(unittest.TestCase):
    def setUp(self):
        self.agent, self.docker, _ = fakes.make_agent()
        self.runtime = self.agent.runtime
        self.waker = self.agent.waker

    def project(self, status, image='olymphost/p1:b1', activity=None, **spec):
        p = self.runtime.ensure(1, fakes.spec(1, **spec))
        p['status'], p['image'], p['activity'] = status, image, activity
        return p

    def code(self, host='app1.oshsu.xyz', path='/'):
        code, headers, body = self.waker.respond(host, path)
        return code, body.decode()

    def test_pages(self):
        cases = [('stopped', {}, 503, 'Проект остановлен'), ('error', {}, 503, 'Ошибка проекта'),
                 ('archived', {}, 410, 'Проект в архиве'), ('blocked', {}, 403, 'Проект заблокирован'),
                 ('running', {}, 503, 'Проект запускается'), ('new', {'image': ''}, 503, 'Собирается')]
        for status, extra, expected, text in cases:
            self.project(status, **extra)
            code, body = self.code()
            self.assertEqual(code, expected, status)
            self.assertIn(text, body)
        self.project('sleeping', blocked=True)
        self.assertEqual(self.code()[0], 403)

    def test_unknown_landing_fingerprint(self):
        code, body = self.code('nobody.oshsu.xyz')
        self.assertEqual(code, 404)
        self.assertIn('Долбоор табылган жок', body)
        code, body = self.code('oshsu.xyz')
        self.assertEqual(code, 200)
        self.assertIn('Проекты студентов', body)
        code, body = self.code('oshsu.xyz', '/.well-known/olymp-agent')
        self.assertEqual(body.strip(), self.agent.fingerprint)
        code, body = self.code('app1.oshsu.xyz', '/.well-known/olymp-agent')
        self.assertNotEqual(body.strip(), self.agent.fingerprint)
        self.agent.store.agent['paired'] = True
        code, body = self.code('oshsu.xyz', '/.well-known/olymp-agent')
        self.assertEqual(code, 404)
        self.assertNotIn(self.agent.fingerprint, body)

    def test_sleeping_is_woken(self):
        p = self.project('sleeping')
        self.docker.images_[p['image']] = {}
        code, headers, body = self.waker.respond('APP1.oshsu.xyz:443', '/x')
        self.assertEqual(code, 503)
        self.assertEqual(headers['Retry-After'], '2')
        self.assertIn('http-equiv="refresh" content="2"', body.decode())
        self.assertIn('Долбоор ишке кирүүдө', body.decode())
        for t in threading.enumerate():
            if t.name == 'wake-1':
                t.join(5)
        self.assertEqual(p['status'], 'running')

    def test_page_style(self):
        code, body, reload = waker.page('stopped')
        text = body.decode()
        self.assertIn('prefers-color-scheme:dark', text)
        self.assertIn('lang="ru"', text)
        self.assertIsNone(reload)
        self.assertNotIn('refresh', text)

    def test_http_server(self):
        self.waker.port = 0
        self.waker.start()
        port = self.waker.server.server_address[1]
        try:
            request = urllib.request.Request('http://127.0.0.1:%d/.well-known/olymp-agent' % port,
                                             headers={'Host': 'oshsu.xyz'})
            with urllib.request.urlopen(request, timeout=5) as r:
                self.assertEqual(r.read().decode().strip(), self.agent.fingerprint)
            request = urllib.request.Request('http://127.0.0.1:%d/' % port, headers={'Host': 'none.oshsu.xyz'},
                                             method='POST', data=b'x')
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(request, timeout=5)
            self.assertEqual(e.exception.code, 404)
            e.exception.close()
        finally:
            self.waker.stop()
            self.waker.server.server_close()


if __name__ == '__main__':
    unittest.main()
