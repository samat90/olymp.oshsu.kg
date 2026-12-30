"""Traefik's dynamic configuration: a router per awake project and the catch-all router to the agent's waker.

The file is JSON, which Traefik's YAML file provider reads as it is; it is replaced atomically, so Traefik never
sees half of it."""
import json
import os
import re

from .state import write_text

ERROR_PATH = '/.olymphost/unavailable'

HOST_RE = re.compile(r'^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$')
FILE = 'routes.yml'


def clean_hosts(hosts):
    found = []
    for host in hosts or ():
        host = (host or '').strip().lower().rstrip('.')
        if HOST_RE.match(host) and host not in found:
            found.append(host)
    return found


def rule(hosts):
    return ' || '.join('Host(`%s`)' % h for h in hosts)


def build(projects, waker_url, rate_limit, container_name):
    """The configuration for the awake projects: {id: (hosts, port)}."""
    rate = max(int(rate_limit or 50), 1)
    middlewares = {
        'limit': {'rateLimit': {'average': rate, 'period': '1s', 'burst': rate * 2,
                                'sourceCriterion': {'requestHost': True}}},
        # A container that does not answer: the waker's short page instead of Traefik's text (and Cloudflare's).
        'down': {'errors': {'status': ['502', '504'], 'service': 'waker', 'query': ERROR_PATH,
                            'statusRewrites': {'502': 503, '504': 503}}},
    }
    routers = {
        'waker': {'rule': 'PathPrefix(`/`)', 'priority': 1, 'entryPoints': ['web'], 'service': 'waker',
                  'middlewares': ['limit']},
    }
    services = {'waker': {'loadBalancer': {'servers': [{'url': waker_url}], 'passHostHeader': True}}}
    for pid in sorted(projects):
        hosts, port = projects[pid]
        hosts = clean_hosts(hosts)
        if not hosts:
            continue
        name = 'p%d' % pid
        routers[name] = {'rule': rule(hosts), 'priority': 1000, 'entryPoints': ['web'], 'service': name,
                         'middlewares': ['limit', 'down']}
        services[name] = {'loadBalancer': {'servers': [{'url': 'http://%s:%d' % (container_name(pid), port)}],
                                           'passHostHeader': True}}
    return {'http': {'routers': routers, 'services': services, 'middlewares': middlewares}}


def write(directory, config):
    """Writes the file when it differs from the one there; True when it changed."""
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, FILE)
    text = json.dumps(config, indent=1, sort_keys=True) + '\n'
    try:
        with open(path) as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    write_text(path, text)
    return True
