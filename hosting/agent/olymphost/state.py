"""The agent's files in the state volume: its id and key, the site's settings, the done commands, one file per
project and the queue of builds. Every file is written to a temporary name and renamed, so a crash never leaves
half a file."""
import json
import os
import secrets
import threading

DEFAULT_CONFIG = {'domain': 'oshsu.xyz', 'old_domain': '', 'sleep_minutes': 20, 'max_awake': 20, 'rate_limit': 50,
                  'site_urls': []}
DONE_KEPT = 2000


def write_json(path, data, mode=0o600):
    tmp = '%s.tmp%d' % (path, threading.get_ident())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'w') as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_text(path, text, mode=0o644):
    tmp = '%s.tmp%d' % (path, threading.get_ident())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'w') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


class Store:
    def __init__(self, root):
        self.root = root
        self.lock = threading.RLock()
        os.makedirs(os.path.join(root, 'projects'), exist_ok=True)
        self.agent_path = os.path.join(root, 'agent.json')
        self.queue_path = os.path.join(root, 'queue.json')
        self.agent = read_json(self.agent_path, {}) or {}
        changed = False
        if not self.agent.get('id'):
            self.agent['id'] = 'vm-' + secrets.token_hex(8)
            changed = True
        if not self.agent.get('key'):
            self.agent['key'] = secrets.token_hex(32)
            changed = True
        self.agent.setdefault('config', dict(DEFAULT_CONFIG))
        self.agent.setdefault('done', {})
        self.agent.setdefault('paired', False)
        if changed:
            self.save_agent()

    # --- the agent ---
    def save_agent(self):
        with self.lock:
            write_json(self.agent_path, self.agent)

    @property
    def config(self):
        config = dict(DEFAULT_CONFIG)
        config.update(self.agent.get('config') or {})
        return config

    def set_config(self, config):
        with self.lock:
            merged = self.config
            for key, value in (config or {}).items():
                if value is not None:
                    merged[key] = value
            self.agent['config'] = merged
            self.save_agent()
            return merged

    def done(self, command_id):
        """[ok, error] of a command already done, or None."""
        return self.agent['done'].get(str(command_id))

    def mark_done(self, command_id, ok, error=''):
        with self.lock:
            done = self.agent['done']
            done[str(command_id)] = [bool(ok), error or '']
            if len(done) > DONE_KEPT:
                for key in sorted(done, key=lambda k: int(k) if k.lstrip('-').isdigit() else 0)[:len(done) - DONE_KEPT]:
                    del done[key]
            self.save_agent()

    # --- projects ---
    def project_path(self, pid):
        return os.path.join(self.root, 'projects', '%d.json' % int(pid))

    def load_projects(self):
        found = {}
        folder = os.path.join(self.root, 'projects')
        for name in os.listdir(folder):
            if name.endswith('.json') and name[:-5].isdigit():
                data = read_json(os.path.join(folder, name))
                if isinstance(data, dict) and data.get('id') is not None:
                    found[int(data['id'])] = data
        return found

    def save_project(self, project):
        data = dict(project)
        spec = dict(data.get('spec') or {})
        spec.pop('clone_url', None)  # tokens are never kept
        data['spec'] = spec
        data.pop('activity', None)
        with self.lock:
            write_json(self.project_path(project['id']), data)

    def remove_project(self, pid):
        try:
            os.unlink(self.project_path(pid))
        except FileNotFoundError:
            pass

    # --- the build queue (kept so that an update of the agent does not lose builds) ---
    def load_queue(self):
        return read_json(self.queue_path, []) or []

    def save_queue(self, items):
        with self.lock:
            write_json(self.queue_path, items)
