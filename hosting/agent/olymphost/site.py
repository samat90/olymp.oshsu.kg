"""Requests to the site: pairing (unsigned) and signed sync requests, trying the site's addresses in order."""
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request

from . import VERSION, protocol

log = logging.getLogger('olymphost.site')


class SiteError(Exception):
    pass


class Refused(SiteError):
    """The site does not take our key (not allowed yet or switched off)."""


class SiteClient:
    TIMEOUT = 20

    def __init__(self, agent_id, key, urls, opener=None):
        self.agent_id = agent_id
        self.key = key
        self.urls = list(urls)
        self.preferred = 0
        self.preferred_since = 0
        self.opener = opener or urllib.request.build_opener()

    def set_urls(self, urls):
        urls = [u.rstrip('/') for u in urls if isinstance(u, str) and u.startswith(('http://', 'https://'))]
        if urls and urls != self.urls:
            self.urls = urls
            self.preferred = 0

    def _order(self):
        # The address that answered last goes first; every ten minutes the first one is tried again.
        if time.time() - self.preferred_since > 600:
            self.preferred = 0
        n = len(self.urls)
        return [self.urls[(self.preferred + i) % n] for i in range(n)] if n else []

    def _post(self, path, body, signed):
        errors, refused = [], None
        for base in self._order():
            url = base.rstrip('/') + path
            full_path = urllib.parse.urlsplit(url).path
            headers = {'Content-Type': 'application/json', 'User-Agent': 'olymphost/' + VERSION}
            if signed:
                stamp = protocol.now_ms()
                headers[protocol.HEADER_AGENT] = self.agent_id
                headers[protocol.HEADER_TIME] = str(stamp)
                headers[protocol.HEADER_SIGN] = protocol.sign(self.key, stamp, full_path, body)
            request = urllib.request.Request(url, data=body, headers=headers, method='POST')
            try:
                with self.opener.open(request, timeout=self.TIMEOUT) as response:
                    data = response.read()
                    answer_headers = response.headers
                    status = response.status
            except urllib.error.HTTPError as e:
                errors.append('%s: HTTP %d' % (base, e.code))
                if e.code in (401, 403):
                    refused = errors[-1]
                continue
            except (urllib.error.URLError, OSError, ValueError) as e:
                errors.append('%s: %s' % (base, getattr(e, 'reason', e)))
                continue
            index = self.urls.index(base)
            if index != self.preferred:
                self.preferred = index
                self.preferred_since = time.time()
            if signed:
                stamp = answer_headers.get(protocol.HEADER_TIME)
                if not protocol.verify(self.key, stamp, full_path, data, answer_headers.get(protocol.HEADER_SIGN)):
                    raise SiteError('%s: the answer is not signed by the site' % base)
                if abs(protocol.now_ms() - int(stamp)) > protocol.SKEW_MS:
                    raise SiteError('%s: the clock of the site is too far from ours' % base)
            try:
                return status, json.loads(data.decode() or '{}')
            except ValueError:
                raise SiteError('%s: the answer is not JSON' % base)
        if refused:
            raise Refused(refused)
        raise SiteError('; '.join(errors) or 'no site address')

    def pair(self, info):
        body = json.dumps({'agent': self.agent_id, 'key': self.key, 'version': VERSION, 'info': info}).encode()
        _, answer = self._post(protocol.PAIR_PATH, body, signed=False)
        return answer.get('status') or 'pending'

    def sync(self, events):
        body = json.dumps({'version': VERSION, 'events': events}, ensure_ascii=False).encode()
        _, answer = self._post(protocol.SYNC_PATH, body, signed=True)
        if not isinstance(answer, dict):
            raise SiteError('bad answer')
        return answer
