"""What leaves the VM for the site (build logs, the projects' logs, errors) never shows the inside of the platform:
private and tailnet addresses, the agent's folders and docker's, access tokens. The owner of a project still sees
everything about the project itself."""
import ipaddress
import re

HIDDEN = '***'

IPV4_RE = re.compile(r'(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])')
NETWORKS = [ipaddress.ip_network(n) for n in
            ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10', '169.254.0.0/16')]
PATTERNS = [
    # Access tokens of GitHub (installation, user, OAuth) and secrets in addresses.
    (re.compile(r'\bgh[opsur]_[A-Za-z0-9]{20,}\b'), HIDDEN),
    (re.compile(r'\bgithub_pat_[A-Za-z0-9_]{20,}\b'), HIDDEN),
    (re.compile(r'(://[^/@\s:]*:)[^@\s/]+@'), r'\1' + HIDDEN + '@'),
    (re.compile(r'(?i)(\bpassword\s*[=:]?\s*)\'[^\']*\''), r"\1'" + HIDDEN + "'"),
    # Names inside the tailnet and the university network.
    (re.compile(r'(?i)\b[\w.-]*\.ts\.net\b'), HIDDEN),
    (re.compile(r'(?i)\b[\w.-]+\.(?:lan|local|internal|oshsu\.kg)\b(?<!olymp\.oshsu\.kg)'), HIDDEN),
    # The agent's working folders and docker's own.
    (re.compile(r'/tmp/olymphost/b?[\w-]+/(?:src/?)?'), '/'),
    (re.compile(r'/(?:var/lib/docker|host/volumes|opt/olymphost|secrets/|state/(?:buildx|buildkitd|agent|ca-)|'
                r'backups/(?:nightly|archive))[^\s\'"]*'), HIDDEN),
    (re.compile(r'buildx_buildkit_\w+'), 'builder'),
    (re.compile(r'#0 building with "[^"]*" instance using [\w-]+ driver\n?'), ''),
]


def _address(m):
    try:
        ip = ipaddress.ip_address(m.group(1))
    except ValueError:
        return m.group(0)
    if any(ip in n for n in NETWORKS):
        return HIDDEN
    return m.group(0)


def text(value):
    if not value or not isinstance(value, str):
        return value
    for pattern, replacement in PATTERNS:
        value = pattern.sub(replacement, value)
    return IPV4_RE.sub(_address, value)


# Fields of the events (judge/utils/hosting/protocol.py) that carry text from builds, containers and errors.
FIELDS = ('log', 'error', 'detail', 'lines', 'reason')


def event(item):
    """The event with its text fields cleaned (a copy)."""
    item = dict(item)
    for key in FIELDS:
        if isinstance(item.get(key), str):
            item[key] = text(item[key])
    return item
