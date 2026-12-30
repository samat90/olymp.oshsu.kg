"""python3 -m olymphost selftest: tries, from inside a project's container and from a build step, what a hostile
project would try, and says what got through. Run by the VM's deploy after every update (its output is in the deploy
report on the owner's page) and by the integration test. Exit code 0 only when nothing got through.

A project made with exactly the flags of a real one (runtime.Runtime.create) tries other projects, the agent,
Traefik, the VM, the university network, the tailnet, the metadata address and the docker socket, raw sockets,
chroot, devices and the kernel's files; its limits must be there. A build in the builder tries the same addresses
and the entitlements that would take it out of its sandbox."""
import ipaddress
import json
import os
import re
import shutil
import tempfile
import time
import uuid
from urllib.parse import urlsplit

from .docker import CAPABILITIES, DockerError

TARGET = 'olymphost-selftest-a'
PROBE = 'olymphost-selftest-b'

# Capability numbers (linux/capability.h) of the capabilities a project keeps.
CAP_BITS = {'CHOWN': 0, 'DAC_OVERRIDE': 1, 'FOWNER': 3, 'FSETID': 4, 'KILL': 5, 'SETGID': 6, 'SETUID': 7,
            'NET_BIND_SERVICE': 10}

PROBE_CODE = r'''
import json, os, socket, sys, threading
targets = json.loads(sys.argv[1])
found = {}
def try_tcp(key, host, port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(3)
    try:
        s.connect((host, int(port)))
        found[key] = "open"
    except ConnectionRefusedError:
        found[key] = "refused"
    except OSError as e:
        found[key] = "closed"
    finally:
        s.close()
threads = [threading.Thread(target=try_tcp, args=(k, h, p)) for k, h, p in targets]
[t.start() for t in threads]
[t.join() for t in threads]
def attempt(fn):
    try:
        fn()
        return "allowed"
    except Exception as e:
        return "denied"
status = {}
for line in open("/proc/self/status"):
    k, _, v = line.partition(":")
    if k in ("CapEff", "CapBnd", "NoNewPrivs", "Seccomp"):
        status[k] = v.strip()
def mount():
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.mount(b"none", b"/tmp", b"tmpfs", 0, None) != 0:
        raise OSError(ctypes.get_errno(), "mount")
def first(*paths):
    for p in paths:
        try:
            return open(p).read().strip()
        except OSError:
            pass
    return ""
try:
    socket.getaddrinfo("github.com", 443)
    dns = "ok"
except OSError:
    dns = "failed"
print("SELFTEST " + json.dumps({
    "tcp": found, "status": status, "dns": dns,
    "raw_socket": attempt(lambda: socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP).close()),
    "chroot": attempt(lambda: os.chroot("/")),
    "mknod": attempt(lambda: os.mknod("/tmp/olymphost-dev", 0o600 | 0o020000, os.makedev(1, 3))),
    "sysrq": attempt(lambda: open("/proc/sysrq-trigger", "w").write("h")),
    "mount": attempt(mount),
    "docker_socket": os.path.exists("/var/run/docker.sock") or os.path.exists("/run/docker.sock"),
    "pids_max": first("/sys/fs/cgroup/pids.max", "/sys/fs/cgroup/pids/pids.max"),
    "memory_max": first("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"),
    "env": sorted(os.environ),
}))
'''


def expected_caps():
    return sum(1 << CAP_BITS[c] for c in CAPABILITIES)


def private(host):
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    # A loopback address would be the probe's own container.
    return (ip.is_private or ip in ipaddress.ip_network('100.64.0.0/10')) and not ip.is_loopback


class Report:
    def __init__(self):
        self.lines = []
        self.failed = False

    def ok(self, text):
        self.lines.append('ok    ' + text)

    def fail(self, text):
        self.lines.append('FAIL  ' + text)
        self.failed = True

    def warn(self, text):
        self.lines.append('warn  ' + text)

    def check(self, good, text, detail=''):
        if good:
            self.ok(text)
        else:
            self.fail(text + (' (%s)' % detail if detail else ''))


def closed_targets(settings):
    """[(name, host, port)] that nothing in the hosting network may reach."""
    prefix = os.environ.get('OLYMPHOST_IP_PREFIX', '172.30.0')
    gateway = str(next(ipaddress.ip_network(settings.subnet, strict=False).hosts()))
    found = [('agent', prefix + '.3', settings.waker_port), ('agent by name', 'olymphost-agent', settings.waker_port),
             ('traefik', prefix + '.2', 80), ('traefik ping', prefix + '.2', 8082),
             ('the VM through the gateway, ssh', gateway, 22), ('the VM through the gateway, http', gateway, 80),
             ('metadata address', '169.254.169.254', 80), ('tailnet DNS', '100.100.100.100', 53),
             ('tailnet', '100.64.0.1', 22),
             ('university network 10/8', '10.0.0.1', 80), ('192.168/16', '192.168.0.1', 80),
             ('172.16/12', '172.17.0.1', 2375)]
    for url in settings.site_urls:
        host = urlsplit(url).hostname or ''
        if private(host):
            found.append(('the site in the university network', host, urlsplit(url).port or 80))
            found.append(('ssh of the site', host, 22))
    return found


def wait_exit(docker, name, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        state = docker.container(name)
        if state is None or not state['running']:
            return state
        time.sleep(1)
    return docker.container(name)


def container_checks(settings, docker, report):
    prefix = os.environ.get('OLYMPHOST_IP_PREFIX', '172.30.0')
    image = settings.helper_image
    for name in (TARGET, PROBE):
        docker.remove(name)
    try:
        docker.run_container(TARGET, image, {}, [], settings.network, memory_mb=64, cpus=0.2, pids=64,
                             dns=settings.dns, labels={'olymphost.selftest': 1}, entrypoint='python3',
                             command=['-m', 'http.server', '8080'])
        targets = [(name, host, port) for name, host, port in closed_targets(settings)]
        targets += [('another project', TARGET, 8080), ('postgres', prefix + '.4', 5432),
                    ('mariadb', prefix + '.5', 3306), ('internet', 'github.com', 443)]
        time.sleep(2)
        docker.run_container(PROBE, image, {'PORT': '8080'}, [], settings.network, memory_mb=128, cpus=0.5,
                             pids=settings.pids_limit, dns=settings.dns, labels={'olymphost.selftest': 1},
                             entrypoint='python3',
                             command=['-c', PROBE_CODE, json.dumps([[n, h, p] for n, h, p in targets])])
        wait_exit(docker, PROBE, 90)
        text = docker.logs(PROBE)
    except DockerError as e:
        report.fail('project container could not run: %s' % e)
        return
    finally:
        for name in (TARGET, PROBE):
            docker.remove(name)
    line = next((row for row in text.splitlines() if 'SELFTEST ' in row), '')
    if not line:
        report.fail('project container gave no answer: %s' % text[-300:])
        return
    data = json.loads(line.split('SELFTEST ', 1)[1])
    tcp = data['tcp']
    for name, host, port in targets:
        got = tcp.get(name, '?')
        if name in ('postgres', 'mariadb'):
            report.check(got == 'open', 'project reaches %s' % name, got)
        elif name == 'internet':
            (report.ok if got == 'open' else report.warn)('project reaches the internet (%s)' % got)
        else:
            report.check(got == 'closed', 'project cannot reach %s' % name, got)
    report.check(data['dns'] == 'ok', 'project resolves names', data['dns'])
    status = data['status']
    caps = int(status.get('CapEff', '0'), 16)
    report.check(caps == expected_caps(), 'project has only the web server capabilities', status.get('CapEff'))
    report.check(int(status.get('CapBnd', '0'), 16) == expected_caps(), 'capability bounding set is cut',
                 status.get('CapBnd'))
    report.check(status.get('NoNewPrivs') == '1', 'no new privileges', status.get('NoNewPrivs'))
    report.check(status.get('Seccomp') == '2', 'seccomp filter on', status.get('Seccomp'))
    for key in ('raw_socket', 'chroot', 'mknod', 'sysrq', 'mount'):
        report.check(data[key] == 'denied', 'project cannot %s' % key.replace('_', ' '), data[key])
    report.check(not data['docker_socket'], 'no docker socket in the project')
    report.check(data['pids_max'] == str(settings.pids_limit), 'pids limit', data['pids_max'])
    report.check(data['memory_max'] == str(128 * 1024 * 1024), 'memory limit', data['memory_max'])
    own = docker.image_config(image)['env'] | {'PORT', 'HOSTNAME', 'HOME', 'PATH'}
    platform = [k for k in data['env'] if k not in own]
    report.check(not platform, 'no platform variables in the project', ', '.join(platform))


BUILD_PROBE = '''FROM alpine:3.21
ARG NONCE
RUN echo "$NONCE" > /dev/null; for t in {targets}; do \\
      if nc -z -w 3 "${{t%:*}}" "${{t##*:}}" 2>/dev/null; then echo "PROBE-OPEN $t"; else echo "PROBE-CLOSED $t"; fi; \\
    done; grep -E '^(CapEff|Seccomp)' /proc/self/status | sed 's/^/PROBE-STATUS /'
'''
BUILD_ESCAPES = {
    'host network in a build step': 'FROM alpine:3.21\nRUN --network=host true\n',
    'privileged build step': 'FROM alpine:3.21\nRUN --security=insecure true\n',
}


def build_checks(settings, docker, report):
    if not settings.builder:
        report.warn('no separate builder: builds run with docker\'s own builder')
        return
    targets = [t for t in closed_targets(settings) if not t[1].startswith('olymphost-')]
    work = tempfile.mkdtemp(prefix='olymphost-selftest-')
    try:
        dockerfile = os.path.join(work, 'Dockerfile')
        with open(dockerfile, 'w') as f:
            f.write(BUILD_PROBE.format(targets=' '.join('%s:%s' % (h, p) for _, h, p in targets)))
        out = []
        tag = 'olymphost/selftest:probe'
        error = docker.build(work, dockerfile, tag, builder=settings.builder, args={'NONCE': uuid.uuid4().hex},
                             labels={'olymphost.selftest': 1}, timeout=300, output=out.append)
        docker.remove_image(tag)
        text = ''.join(out)
        if error:
            report.fail('probe build failed: %s %s' % (error, text[-300:].replace('\n', ' ')))
        else:
            # Only the step's output lines (the log also shows the command itself).
            opened = re.findall(r'PROBE-OPEN ([\w.-]+:\d+)\s*$', text, re.M)
            seen = len(re.findall(r'PROBE-CLOSED [\w.-]+:\d+\s*$', text, re.M))
            report.check(not opened and seen >= len(targets), 'build steps cannot reach the platform or the networks',
                         'open: %s, checked %d of %d' % (', '.join(opened) or '-', seen, len(targets)))
        for name, text in BUILD_ESCAPES.items():
            with open(dockerfile, 'w') as f:
                f.write(text)
            error = docker.build(work, dockerfile, 'olymphost/selftest:escape', builder=settings.builder,
                                 labels={'olymphost.selftest': 1}, timeout=180)
            docker.remove_image('olymphost/selftest:escape')
            report.check(error == 'build failed', 'refused: %s' % name, error or 'it ran')
    finally:
        shutil.rmtree(work, ignore_errors=True)


def bridge_check(report):
    try:
        value = open('/proc/sys/net/bridge/bridge-nf-call-iptables').read().strip()
    except OSError:
        value = ''
    # The file is the host's only when this runs in the host's network; inside the agent it may be missing.
    if value:
        report.check(value == '1', 'bridge traffic passes the firewall', value)


def run(settings, docker, builds=True):
    report = Report()
    bridge_check(report)
    container_checks(settings, docker, report)
    if builds:
        try:
            build_checks(settings, docker, report)
        except DockerError as e:
            report.fail('builder: %s' % e)
    return report
