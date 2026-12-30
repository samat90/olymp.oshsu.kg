"""The catch-all behind Traefik: every request that no awake project took comes here.

A sleeping project is started and the visitor sees a small page that reloads itself; other states get their own
short page. The domain itself shows a minimal landing, /.well-known/olymp-agent the agent's fingerprint while it
waits to be allowed."""
import html
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger('olymphost.waker')

ERROR_PATH = '/.olymphost/unavailable'

STYLE = ('body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;'
         'font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:#fff;color:#1f2933}'
         'main{text-align:center;padding:24px}p{margin:4px 0}.ky{color:#6b7280}'
         '.dot{width:10px;height:10px;border-radius:50%;background:#2f7de1;display:inline-block;margin-bottom:16px;'
         'animation:b 1s ease-in-out infinite alternate}@keyframes b{from{opacity:.25}to{opacity:1}}'
         '@media (prefers-color-scheme:dark){body{background:#111418;color:#e5e7eb}.ky{color:#9aa1ab}}')

# status -> (http code, Russian, Kyrgyz, seconds until the page reloads itself or None). No page says more than its
# words: no address, port, path, version or reason (those are on the project's page for its owner). 5xx pages are
# 503: Cloudflare shows its own page with the server's details for 502 and 504.
PAGES = {
    'waking': (503, 'Проект запускается…', 'Долбоор ишке кирүүдө…', 2),
    'building': (503, 'Собирается', 'Чогултулууда', 5),
    'stopped': (503, 'Проект остановлен', 'Долбоор токтотулган', None),
    'blocked': (403, 'Проект заблокирован', 'Долбоор бөгөттөлгөн', None),
    'error': (503, 'Ошибка проекта', 'Долбоордо ката', None),
    'unavailable': (503, 'Проект временно недоступен', 'Долбоор убактылуу жеткиликсиз', 10),
    'archived': (410, 'Проект в архиве', 'Долбоор архивде', None),
    'unknown': (404, 'Проект не найден', 'Долбоор табылган жок', None),
    'landing': (200, 'Проекты студентов ОшГУ', 'ОшМУнун студенттеринин долбоорлору', None),
}


def page(kind, title=''):
    code, ru, ky, reload = PAGES[kind]
    head = '<meta http-equiv="refresh" content="%d">' % reload if reload else ''
    dot = '<span class="dot"></span>' if reload else ''
    text = ('<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light dark">%s<title>%s</title><style>%s</style></head>'
            '<body><main>%s<p>%s</p><p class="ky">%s</p></main></body></html>'
            % (head, html.escape(title or ru), STYLE, dot, html.escape(ru), html.escape(ky)))
    return code, text.encode(), reload


def decide(runtime, store, host, path):
    """(kind, project or None) for a request that reached the waker."""
    host = (host or '').split(':')[0].strip().lower().rstrip('.')
    if path.split('?')[0] == ERROR_PATH:
        # Traefik's errors middleware: the project's container did not answer (502, 504).
        return 'unavailable', runtime.by_host(host)
    config = store.config
    roots = [d.strip().lower() for d in (config.get('domain'), config.get('old_domain')) if d]
    if host in roots or host in ['www.' + d for d in roots]:
        if path.split('?')[0] == '/.well-known/olymp-agent':
            # Only while the agent waits for the administrator (the site compares it then); nothing to see later.
            return ('unknown' if store.agent.get('paired') else 'fingerprint'), None
        return 'landing', None
    p = runtime.by_host(host)
    if p is None:
        return 'unknown', None
    spec = p.get('spec') or {}
    status = p['status']
    if spec.get('blocked') or status == 'blocked':
        return 'blocked', p
    if status == 'archived':
        return 'archived', p
    if status == 'sleeping' and p.get('image'):
        return 'wake', p
    if status == 'running':
        # Awake, Traefik has not read the new routes yet.
        return 'waking', p
    if status in ('new',) or (p.get('activity') and not p.get('image')):
        return 'building', p
    if status == 'stopped':
        return 'stopped', p
    if status == 'error':
        return 'error', p
    return 'building' if p.get('activity') else 'unknown', p


class Waker:
    def __init__(self, runtime, store, fingerprint, port):
        self.runtime = runtime
        self.store = store
        self.fingerprint = fingerprint
        self.port = port
        self.server = None

    def respond(self, host, path):
        """(code, headers, body) of a request."""
        kind, p = decide(self.runtime, self.store, host, path)
        if kind == 'fingerprint':
            return 200, {'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store'}, \
                (self.fingerprint + '\n').encode()
        if kind == 'wake':
            self.runtime.wake(p)
            kind = 'waking'
        code, body, reload = page(kind)
        headers = {'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store',
                   'X-Robots-Tag': 'noindex'}
        if reload:
            headers['Retry-After'] = str(reload)
        return code, headers, body

    def handler(self):
        waker = self

        class Handler(BaseHTTPRequestHandler):
            server_version = 'olymphost'
            sys_version = ''

            def _serve(self, body=True):
                try:
                    code, headers, data = waker.respond(self.headers.get('Host', ''), self.path)
                except Exception:
                    log.exception('waker')
                    code, headers, data = 500, {'Content-Type': 'text/plain'}, b'error\n'
                self.send_response(code)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                if body:
                    self.wfile.write(data)

            def do_GET(self):
                self._serve()

            def do_HEAD(self):
                self._serve(body=False)

            do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_GET

            def log_message(self, format, *args):
                pass

        return Handler

    def start(self):
        self.server = ThreadingHTTPServer(('0.0.0.0', self.port), self.handler())
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, name='waker', daemon=True).start()

    def stop(self):
        if self.server:
            self.server.shutdown()
