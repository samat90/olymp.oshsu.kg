"""Events waiting to go to the site. Consecutive log text of one build or one project is merged into one event."""
import json
import threading

from . import redact

MAX_BATCH = 900 * 1024
MAX_PENDING = 4000


class EventQueue:
    def __init__(self):
        self.lock = threading.Lock()
        self.items = []
        self.news = threading.Event()

    def __len__(self):
        with self.lock:
            return len(self.items)

    def add(self, event, urgent=True):
        event = redact.event(event)
        with self.lock:
            last = self.items[-1] if self.items else None
            if last is not None and self._merge(last, event):
                pass
            else:
                if event.get('type') == 'metrics':
                    # Only the newest figures matter.
                    self.items = [e for e in self.items if e.get('type') != 'metrics']
                self.items.append(dict(event))
                if len(self.items) > MAX_PENDING:
                    self._shrink()
        if urgent:
            self.news.set()

    @staticmethod
    def _merge(last, event):
        kind = event.get('type')
        if kind != last.get('type'):
            return False
        if kind == 'build' and last.get('build') == event.get('build') and last.get('status') == 'building' and \
                event.get('status') == 'building':
            last['log'] = (last.get('log') or '') + (event.get('log') or '')
            for key in ('stack', 'image', 'commit', 'message', 'error'):
                if event.get(key):
                    last[key] = event[key]
            return True
        if kind == 'logs' and last.get('project') == event.get('project'):
            last['lines'] = (last.get('lines') or '') + (event.get('lines') or '')
            return True
        return False

    def _shrink(self):
        # Without the site for a long time: keep acks, builds and the newest state of every project.
        newest_state = {}
        for i, e in enumerate(self.items):
            if e.get('type') == 'state':
                newest_state[e.get('project')] = i
        kept = []
        for i, e in enumerate(self.items):
            kind = e.get('type')
            if kind == 'state' and newest_state.get(e.get('project')) != i:
                continue
            if kind in ('logs', 'visit'):
                continue
            kept.append(e)
        self.items = kept[-MAX_PENDING:]

    def take(self):
        """Events for one request, oldest first, at most MAX_BATCH bytes of JSON."""
        with self.lock:
            self.news.clear()
            batch, size = [], 0
            while self.items:
                cost = len(json.dumps(self.items[0], ensure_ascii=False).encode())
                if batch and size + cost > MAX_BATCH:
                    self.news.set()
                    break
                batch.append(self.items.pop(0))
                size += cost
            return batch

    def give_back(self, batch):
        """The request failed: the events go back in front, in their order."""
        with self.lock:
            fresh = self.items
            self.items = []
            for event in batch + fresh:
                if not self.items or not self._merge(self.items[-1], event):
                    self.items.append(event)
            if len(self.items) > MAX_PENDING:
                self._shrink()
