"""A stand-in for olymp.oshsu.kg in the integration test: pairs the agent at once, signs answers like the site,
hands out the commands put in by the test and keeps every event the agent sends.

    python3 fake_site.py PORT
    POST /control/command   {"kind": ..., "project": ..., ...}  -> {"id": n}
    POST /control/config    CONFIG
    GET  /control/events    every event so far
"""
import hashlib
import hmac
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

lock = threading.Lock()
state = {'key': '', 'agent': '', 'commands': [], 'acked': set(), 'events': [], 'next_id': 1, 'config': None,
         'last_time': 0}


def sign(key, stamp, path, body):
    message = '%s\n%s\n%s' % (stamp, path, hashlib.sha256(body).hexdigest())
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()


class Handler(BaseHTTPRequestHandler):
    def body(self):
        return self.rfile.read(int(self.headers.get('Content-Length') or 0))

    def answer(self, code, data, signed_path=None):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        if signed_path:
            stamp = int(time.time() * 1000)
            self.send_header('X-Time', str(stamp))
            self.send_header('X-Sign', sign(state['key'], stamp, signed_path, raw))
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == '/control/events':
            with lock:
                return self.answer(200, {'events': state['events'], 'agent': state['agent']})
        self.answer(404, {})

    def do_POST(self):
        raw = self.body()
        if self.path == '/projects/agent/pair':
            data = json.loads(raw)
            with lock:
                state['key'], state['agent'] = data['key'], data['agent']
            return self.answer(200, {'status': 'active'})
        if self.path == '/projects/agent/sync':
            with lock:
                stamp = self.headers.get('X-Time') or '0'
                good = hmac.compare_digest(sign(state['key'], stamp, self.path, raw), self.headers.get('X-Sign') or '')
                if not good or int(stamp) <= state['last_time'] or self.headers.get('X-Agent') != state['agent']:
                    return self.answer(403, {'error': 'bad signature'})
                state['last_time'] = int(stamp)
                data = json.loads(raw)
                for event in data.get('events') or []:
                    state['events'].append(event)
                    if event.get('type') == 'ack':
                        state['acked'].add(event['id'])
                commands = [c for c in state['commands'] if c['id'] not in state['acked']]
                config, state['config'] = state['config'], None
            return self.answer(200, {'commands': commands, 'watch': [], 'config': config, 'next': 1},
                               signed_path=self.path)
        if self.path == '/control/command':
            command = json.loads(raw)
            with lock:
                command['id'] = state['next_id']
                state['next_id'] += 1
                state['commands'].append(command)
            return self.answer(200, {'id': command['id']})
        if self.path == '/control/config':
            with lock:
                state['config'] = json.loads(raw)
            return self.answer(200, {})
        self.answer(404, {})

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    server = ThreadingHTTPServer(('0.0.0.0', int(sys.argv[1]) if len(sys.argv) > 1 else 8000), Handler)
    server.serve_forever()
