"""python3 -m olymphost [run | init-secrets DIR | fingerprint | selftest [--no-builds]]"""
import logging
import os
import secrets
import signal
import sys

from . import protocol
from .settings import Settings
from .state import Store


def init_secrets(folder):
    """The superuser passwords of the shared databases, made once; the files stay as they are afterwards."""
    os.makedirs(folder, exist_ok=True)
    for name in ('postgres_password', 'mariadb_password'):
        path = os.path.join(folder, name)
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            continue
        # The volume is mounted only into the database containers and the agent; their servers run as their own
        # users and read the file at their first start.
        fd = os.open(path + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        with os.fdopen(fd, 'w') as f:
            f.write(secrets.token_hex(24))
        os.chmod(path + '.tmp', 0o644)
        os.replace(path + '.tmp', path)
        print('created %s' % name)
    return 0


def main(argv):
    logging.basicConfig(level=os.environ.get('OLYMPHOST_LOG', 'INFO'),
                        format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    command = argv[1] if len(argv) > 1 else 'run'
    if command == 'init-secrets':
        return init_secrets(argv[2] if len(argv) > 2 else '/secrets')
    settings = Settings.from_env()
    if command == 'fingerprint':
        print(protocol.fingerprint(Store(settings.state_dir).agent['key']))
        return 0
    if command == 'selftest':
        from . import selftest
        from .docker import Docker
        bundle = os.path.join(settings.state_dir, 'ca-bundle.pem')
        if settings.extra_ca and os.path.isfile(bundle):
            # As the agent does (Agent.trust_extra_ca): the docker CLI fetches the registry tokens of the builds.
            os.environ['SSL_CERT_FILE'] = bundle
        report = selftest.run(settings, Docker(), builds='--no-builds' not in argv)
        print('\n'.join(report.lines))
        print('selftest: %s' % ('FAILED' if report.failed else 'passed'))
        return 1 if report.failed else 0
    if command != 'run':
        print(__doc__)
        return 2
    from .agent import Agent
    agent = Agent(settings)

    def stop(signum, frame):
        logging.getLogger('olymphost').info('stopping')
        agent.shutdown()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    agent.run()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
