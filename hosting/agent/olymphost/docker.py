"""The docker CLI, as the agent uses it. Every call goes through `_run`, so tests replace the whole class."""
import json
import logging
import os
import re
import subprocess
import threading
import time

log = logging.getLogger('olymphost.docker')

SIZE_RE = re.compile(r'([\d.]+)\s*([kKMGT]?i?B)')
UNITS = {'B': 1, 'kB': 1e3, 'KB': 1e3, 'KiB': 1024, 'MB': 1e6, 'MiB': 1024 ** 2, 'GB': 1e9, 'GiB': 1024 ** 3,
         'TB': 1e12, 'TiB': 1024 ** 4}


class DockerError(Exception):
    pass


# Every project's container: the default seccomp and AppArmor profiles of docker, no new privileges (setuid files do
# nothing), only the capabilities a web server needs to start as root and drop to its user (no raw sockets, devices,
# chroot, namespaces or anything of the host), file and core limits, logs capped.
CAPABILITIES = ('CHOWN', 'DAC_OVERRIDE', 'FOWNER', 'FSETID', 'KILL', 'SETGID', 'SETUID', 'NET_BIND_SERVICE')
RUN_LIMITS = ['--security-opt', 'no-new-privileges', '--cap-drop', 'ALL'] + \
    [a for cap in CAPABILITIES for a in ('--cap-add', cap)] + \
    ['--ulimit', 'nofile=8192:8192', '--ulimit', 'core=0',
     '--log-driver', 'json-file', '--log-opt', 'max-size=5m', '--log-opt', 'max-file=2']


def parse_size(text):
    """'12.5MiB' -> bytes."""
    m = SIZE_RE.search(text or '')
    if not m:
        return 0
    return int(float(m.group(1)) * UNITS.get(m.group(2), 1))


def parse_percent(text):
    try:
        return float((text or '0').strip().rstrip('%') or 0)
    except ValueError:
        return 0.0


class Docker:
    def __init__(self, binary='docker'):
        self.binary = binary

    def _run(self, args, input=None, timeout=120, env=None, check=True):
        full_env = None
        if env:
            full_env = dict(os.environ)
            full_env.update(env)
        try:
            p = subprocess.run([self.binary] + list(args), input=input, capture_output=True, timeout=timeout,
                               env=full_env)
        except subprocess.TimeoutExpired:
            raise DockerError('docker %s: timed out' % args[0])
        except OSError as e:
            raise DockerError('docker: %s' % e)
        if check and p.returncode != 0:
            raise DockerError((p.stderr or p.stdout or b'').decode(errors='replace').strip()[-500:] or
                              'docker %s failed' % args[0])
        return p

    def available(self):
        try:
            return self._run(['info', '--format', '{{.ServerVersion}}'], timeout=20).stdout.decode().strip()
        except DockerError:
            return ''

    # --- containers ---
    def container(self, name):
        """{"running", "status", "exit_code", "started", "image"} or None when there is no such container."""
        p = self._run(['container', 'inspect', name], check=False, timeout=30)
        if p.returncode != 0:
            return None
        try:
            data = json.loads(p.stdout.decode())[0]
        except (ValueError, IndexError):
            return None
        state = data.get('State') or {}
        return {'running': bool(state.get('Running')), 'status': state.get('Status', ''),
                'exit_code': state.get('ExitCode', 0), 'started': state.get('StartedAt', ''),
                'image': (data.get('Config') or {}).get('Image', ''), 'oom': bool(state.get('OOMKilled'))}

    def containers(self, prefix):
        """Names of all containers whose names start with `prefix`, with their running flag."""
        p = self._run(['ps', '-a', '--filter', 'name=^/' + prefix, '--format', '{{.Names}}\t{{.State}}'],
                      check=False, timeout=30)
        found = {}
        for line in p.stdout.decode().splitlines():
            name, _, state = line.partition('\t')
            if name.startswith(prefix):
                found[name] = state == 'running'
        return found

    def run_container(self, name, image, env, mounts, network, memory_mb=None, cpus=None, pids=512, dns=(),
                      labels=None, hostname=None, entrypoint=None, command=()):
        args = ['run', '-d', '--name', name, '--network', network, '--restart', 'no'] + RUN_LIMITS + \
            ['--pids-limit', str(pids)]
        if hostname:
            args += ['--hostname', hostname]
        if memory_mb:
            args += ['--memory', '%dm' % int(memory_mb), '--memory-swap', '%dm' % int(memory_mb)]
        if cpus:
            args += ['--cpus', '%g' % float(cpus)]
        for server in dns:
            args += ['--dns', server]
        for key, value in (labels or {}).items():
            args += ['--label', '%s=%s' % (key, value)]
        for source, target in mounts:
            args += ['--mount', 'type=volume,src=%s,dst=%s' % (source, target)]
        # Values travel in the environment of the docker CLI, never on its command line.
        for key in env:
            args += ['-e', key]
        if entrypoint:
            args += ['--entrypoint', entrypoint]
        args.append(image)
        args += list(command)
        self._run(args, env={k: str(v) for k, v in env.items()}, timeout=120)

    def start(self, name):
        self._run(['start', name], timeout=60)

    def stop(self, name, timeout=10):
        self._run(['stop', '-t', str(timeout), name], check=False, timeout=timeout + 30)

    def remove(self, name):
        # -v: the anonymous volumes of the image's VOLUME lines go with it (named ones stay).
        self._run(['rm', '-f', '-v', name], check=False, timeout=60)

    def volumes_of(self, name):
        """Names of the docker volumes mounted in a container."""
        p = self._run(['container', 'inspect', '--format', '{{json .Mounts}}', name], check=False, timeout=30)
        try:
            mounts = json.loads(p.stdout.decode() or 'null') or []
        except ValueError:
            return []
        return [m.get('Name') for m in mounts if m.get('Type') == 'volume' and m.get('Name')]

    def logs(self, name, since=None, tail=None):
        args = ['logs', '--timestamps']
        if since:
            args += ['--since', since]
        if tail is not None:
            args += ['--tail', str(tail)]
        p = self._run(args + [name], check=False, timeout=30)
        return (p.stdout + p.stderr).decode(errors='replace') if p.returncode == 0 else ''

    def stats(self, names):
        """{name: (cpu percent of one core, memory bytes)} of running containers."""
        if not names:
            return {}
        p = self._run(['stats', '--no-stream', '--format', '{{json .}}'] + list(names), check=False, timeout=60)
        found = {}
        for line in p.stdout.decode().splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            found[row.get('Name', '')] = (parse_percent(row.get('CPUPerc')),
                                          parse_size((row.get('MemUsage') or '').split('/')[0]))
        return found

    def sizes(self, prefix):
        """{name: bytes written by the container itself}."""
        p = self._run(['ps', '-a', '--size', '--filter', 'name=^/' + prefix, '--format', '{{.Names}}\t{{.Size}}'],
                      check=False, timeout=120)
        found = {}
        for line in p.stdout.decode().splitlines():
            name, _, size = line.partition('\t')
            found[name] = parse_size(size.split('(')[0])
        return found

    def exec(self, name, command, input=None, env=None, timeout=600):
        args = ['exec', '-i'] if input is not None else ['exec']
        for key in env or {}:
            args += ['-e', key]
        p = self._run(args + [name] + list(command), input=input, env=env, timeout=timeout, check=False)
        return p.returncode, p.stdout, p.stderr

    def exec_to_file(self, name, command, path, timeout=3600):
        """Runs a command in a container with its output going to a file; True when it ended well."""
        with open(path, 'wb') as out:
            try:
                p = subprocess.run([self.binary, 'exec', name] + list(command), stdout=out,
                                   stderr=subprocess.PIPE, timeout=timeout)
            except (subprocess.TimeoutExpired, OSError) as e:
                raise DockerError(str(e))
        if p.returncode != 0:
            raise DockerError(p.stderr.decode(errors='replace').strip()[-300:] or 'failed')

    def exec_from_file(self, name, command, path, timeout=3600):
        with open(path, 'rb') as src:
            try:
                p = subprocess.run([self.binary, 'exec', '-i', name] + list(command), stdin=src,
                                   capture_output=True, timeout=timeout)
            except (subprocess.TimeoutExpired, OSError) as e:
                raise DockerError(str(e))
        if p.returncode != 0:
            raise DockerError(p.stderr.decode(errors='replace').strip()[-300:] or 'failed')

    # --- volumes ---
    def volume_create(self, name, labels=None):
        args = ['volume', 'create']
        for key, value in (labels or {}).items():
            args += ['--label', '%s=%s' % (key, value)]
        self._run(args + [name], timeout=60)

    def volume_remove(self, name):
        self._run(['volume', 'rm', '-f', name], check=False, timeout=60)

    def prune_anonymous_volumes(self):
        """Unnamed volumes no container uses (left by an image's VOLUME); named ones keep the projects' data."""
        p = self._run(['volume', 'ls', '-q', '--filter', 'dangling=true'], check=False, timeout=60)
        for name in (p.stdout or b'').decode(errors='replace').split():
            if re.fullmatch(r'[0-9a-f]{64}', name):
                self._run(['volume', 'rm', name], check=False, timeout=60)

    def volume_exists(self, name):
        return self._run(['volume', 'inspect', name], check=False, timeout=30).returncode == 0

    def volume_to_file(self, volume, path, image, timeout=3600):
        """A tar.gz of a volume, made by a short-lived helper container."""
        with open(path, 'wb') as out:
            try:
                p = subprocess.run([self.binary, 'run', '--rm', '--network', 'none', '--entrypoint', 'tar',
                                    '-v', '%s:/v:ro' % volume, image, 'czf', '-', '-C', '/v', '.'],
                                   stdout=out, stderr=subprocess.PIPE, timeout=timeout)
            except (subprocess.TimeoutExpired, OSError) as e:
                raise DockerError(str(e))
        if p.returncode != 0:
            raise DockerError(p.stderr.decode(errors='replace').strip()[-300:] or 'tar failed')

    def file_to_volume(self, path, volume, image, timeout=3600):
        with open(path, 'rb') as src:
            try:
                p = subprocess.run([self.binary, 'run', '--rm', '-i', '--network', 'none', '--entrypoint', 'sh',
                                    '-v', '%s:/v' % volume, image, '-c',
                                    'find /v -mindepth 1 -delete && tar xzf - -C /v'],
                                   stdin=src, capture_output=True, timeout=timeout)
            except (subprocess.TimeoutExpired, OSError) as e:
                raise DockerError(str(e))
        if p.returncode != 0:
            raise DockerError(p.stderr.decode(errors='replace').strip()[-300:] or 'tar failed')

    # --- images ---
    def image_exists(self, tag):
        return self._run(['image', 'inspect', tag], check=False, timeout=30).returncode == 0

    def image_ports(self, tag):
        p = self._run(['image', 'inspect', '--format', '{{json .Config.ExposedPorts}}', tag], check=False, timeout=30)
        try:
            ports = json.loads(p.stdout.decode() or 'null') or {}
        except ValueError:
            return []
        found = []
        for key in ports:
            number, _, proto = key.partition('/')
            if number.isdigit() and proto in ('', 'tcp'):
                found.append(int(number))
        return sorted(found)

    def image_config(self, tag):
        """{'env': names of the variables the image sets itself (ENV in its Dockerfile), 'labels': {...}}."""
        p = self._run(['image', 'inspect', '--format', '{{json .Config}}', tag], check=False, timeout=30)
        try:
            config = json.loads(p.stdout.decode() or 'null') or {}
        except ValueError:
            config = {}
        return {'env': {str(item).partition('=')[0] for item in config.get('Env') or [] if item},
                'labels': dict(config.get('Labels') or {})}

    def image_size(self, tag):
        p = self._run(['image', 'inspect', '--format', '{{.Size}}', tag], check=False, timeout=30)
        try:
            return int(p.stdout.decode().strip() or 0)
        except ValueError:
            return 0

    def remove_image(self, tag):
        self._run(['image', 'rm', tag], check=False, timeout=120)

    def images(self, label):
        """[(tag, labels)] of images that carry `label`."""
        p = self._run(['image', 'ls', '--filter', 'label=' + label, '--format', '{{.Repository}}:{{.Tag}}'],
                      check=False, timeout=60)
        return [line.strip() for line in p.stdout.decode().splitlines() if line.strip() and '<none>' not in line]

    def prune_dangling(self):
        self._run(['image', 'prune', '-f'], check=False, timeout=600)

    # --- builds ---
    def ensure_builder(self, name, network, image, memory, cpus, config_path=None, ca_file=None, pids=4096):
        if not name:
            return
        if self._run(['buildx', 'inspect', name], check=False, timeout=60).returncode == 0:
            self._run(['buildx', 'inspect', '--bootstrap', name], timeout=600)
            self.harden_builder(name, pids)
            return
        args = ['buildx', 'create', '--name', name, '--driver', 'docker-container',
                '--driver-opt', 'network=' + network, '--driver-opt', 'image=' + image,
                '--driver-opt', 'memory=' + memory, '--driver-opt', 'cpu-period=100000',
                '--driver-opt', 'cpu-quota=%d' % int(cpus * 100000), '--driver-opt', 'restart-policy=unless-stopped']
        if config_path:
            args += ['--buildkitd-config', config_path]
        if ca_file:
            # buildx copies the registry certificates into /etc/buildkit/certs/<registry>/; the token servers of
            # the registries need them as well.
            args += ['--driver-opt', 'env.SSL_CERT_FILE=/etc/buildkit/certs/docker.io/' + os.path.basename(ca_file)]
        if self._run(args, check=False, timeout=120).returncode != 0:
            # Left from a lost buildx config: the container goes, its cache volume stays.
            self._run(['rm', '-f', 'buildx_buildkit_%s0' % name], check=False, timeout=60)
            self._run(args, timeout=120)
        self._run(['buildx', 'inspect', '--bootstrap', name], timeout=600)
        self.harden_builder(name, pids)

    def harden_builder(self, name, pids=4096):
        """A pids limit on the build container (buildx has no option for it): a fork bomb in a build step stops
        there. The steps of the builds run inside it, so the limit counts for all of them together."""
        if name:
            self._run(['update', '--pids-limit', str(int(pids)), 'buildx_buildkit_%s0' % name], check=False,
                      timeout=60)

    def remove_builder(self, name):
        if name:
            self._run(['buildx', 'rm', '--force', name], check=False, timeout=120)

    def builder_prune(self, name, keep_gb):
        args = ['buildx', 'prune', '-f']
        if name:
            args += ['--builder', name]
        p = self._run(args + ['--max-used-space', '%dgb' % keep_gb], check=False, timeout=1800)
        if p.returncode != 0 and b'unknown flag' in p.stderr:
            self._run(args + ['--keep-storage', '%dgb' % keep_gb], check=False, timeout=1800)

    def builder_prune_all(self, name):
        """The whole build cache: what a deleted project's builds left there can't be told apart from the rest."""
        args = ['buildx', 'prune', '-af']
        if name:
            args += ['--builder', name]
        self._run(args, check=False, timeout=1800)

    def builder_prune_stale(self, name, hours=24):
        """Build cache nobody used in the last `hours` and every copy of a build context (each build has its own)."""
        args = ['buildx', 'prune', '-f']
        if name:
            args += ['--builder', name]
        self._run(args + ['--filter', 'type=source.local'], check=False, timeout=1800)
        self._run(args + ['--filter', 'until=%dh' % int(hours)], check=False, timeout=1800)

    def build(self, context, dockerfile, tag, builder='', contexts=None, args=None, labels=None, timeout=900,
              output=None, cancel=None, env=None, low_disk=None):
        """Builds an image; `output(text)` gets the log as it comes. Returns '' or the reason of the failure
        ('cancelled', 'timeout', 'disk' when `low_disk()` said the VM's disk is almost full, 'build failed')."""
        cmd = [self.binary, 'buildx', 'build', '--progress', 'plain', '--load', '-t', tag, '-f', dockerfile]
        if builder:
            cmd += ['--builder', builder]
        for name, path in (contexts or {}).items():
            cmd += ['--build-context', '%s=%s' % (name, path)]
        for key in args or {}:
            cmd += ['--build-arg', key]
        for key, value in (labels or {}).items():
            cmd += ['--label', '%s=%s' % (key, value)]
        cmd.append(context)
        full_env = dict(os.environ)
        full_env.update({k: str(v) for k, v in (args or {}).items()})
        full_env.update(env or {})
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=full_env,
                                 start_new_session=True)
        except OSError as e:
            return str(e)
        deadline = time.monotonic() + timeout
        reason = ['']

        def watch():
            checked = 0
            while p.poll() is None:
                if cancel is not None and cancel.is_set():
                    reason[0] = 'cancelled'
                elif time.monotonic() > deadline:
                    reason[0] = 'timeout'
                elif low_disk is not None and time.monotonic() - checked >= 5:
                    checked = time.monotonic()
                    if low_disk():
                        reason[0] = 'disk'
                if reason[0]:
                    try:
                        os.killpg(p.pid, 15)
                        time.sleep(3)
                        os.killpg(p.pid, 9)
                    except OSError:
                        pass
                    return
                time.sleep(0.5)

        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        for line in iter(p.stdout.readline, b''):
            if output:
                output(line.decode(errors='replace'))
        p.wait()
        watcher.join(5)
        if reason[0]:
            return reason[0]
        return '' if p.returncode == 0 else 'build failed'
