import io
import re
from contextlib import redirect_stdout
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase

SCRIPTS = Path(settings.BASE_DIR) / 'scripts'


class ServerScriptShellTest(SimpleTestCase):
    """The server scripts read what "manage.py shell -c" prints (running olympiads, quiz games, judges online).
    Since Django 5.2 the shell first prints how many objects it imported, unless it runs with -v 0."""

    def test_shell_with_v0_prints_only_the_command_output(self):
        out = io.StringIO()
        with redirect_stdout(out):
            call_command('shell', command="print('monthly202612')", verbosity=0, stdout=out)
        self.assertEqual(out.getvalue(), 'monthly202612\n')

    def test_every_scripted_shell_call_is_quiet(self):
        files = [SCRIPTS / 'deploy.sh', *sorted((SCRIPTS / 'server').glob('*.sh'))]
        calls = []
        for path in files:
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                if re.search(r'manage\.py shell\b', line) and not line.lstrip().startswith('#'):
                    calls.append((path.name, number, line))
        self.assertTrue(any(name == 'autodeploy.sh' for name, _, _ in calls))
        loud = ['%s:%d' % (name, number) for name, number, line in calls if 'manage.py shell -v 0 -c' not in line]
        self.assertEqual(loud, [])
