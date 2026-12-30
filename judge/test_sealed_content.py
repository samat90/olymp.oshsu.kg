"""Sealed content (judge/utils/sealed_content.py, manage.py unseal_content, scripts/dev/seal.py) and what the
repository keeps in the clear."""
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from judge.models import MiscConfig
from judge.utils import sealed_content as sealed

ROOT = Path(settings.BASE_DIR)


def make_set(root, name='monthly209901'):
    folder = os.path.join(root, name)
    os.makedirs(os.path.join(folder, 'apples', 'samples'))
    os.makedirs(os.path.join(folder, 'apples', 'img'))
    os.makedirs(os.path.join(folder, 'build', 'apples', 'tests'))
    files = {
        'build.py': 'print("build")\n',
        'README.md': '# Секретная олимпиада\n',
        'apples/problem.json': json.dumps({'name': 'Яблоки', 'contest': name, 'order': 1, 'contest_size': 1}),
        'apples/statement.md': 'Сколько яблок?\n',
        'apples/statement.ky.md': 'Канча алма?\n',
        'apples/sol.cpp': 'int main(){}\n',
        'apples/editorial.md': 'Разбор\n',
        'apples/samples/1.in': '3\n',
    }
    for rel, text in files.items():
        with open(os.path.join(folder, *rel.split('/')), 'w', encoding='utf-8') as f:
            f.write(text)
    with open(os.path.join(folder, 'apples', 'img', 'tree.png'), 'wb') as f:
        f.write(bytes(range(256)) * 4)
    with open(os.path.join(folder, 'build', 'apples', 'tests', '01.in'), 'w') as f:
        f.write('build output is not sealed\n')
    return folder, files


def tree(folder):
    out = {}
    for current, _, names in os.walk(folder):
        for n in names:
            path = os.path.join(current, n)
            out[os.path.relpath(path, folder).replace(os.sep, '/')] = open(path, 'rb').read()
    return out


class SealTest(SimpleTestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.private = sealed.generate_private_key()
        self.public = sealed.public_key_line(self.private)

    def test_round_trip_keeps_every_file_but_the_build_output(self):
        folder, files = make_set(self.tmp)
        blob = sealed.seal(folder, self.public)
        dest = os.path.join(self.tmp, 'opened')
        sealed.unseal_into(blob, self.private, dest)
        got = tree(dest)
        self.assertNotIn('build/apples/tests/01.in', got)
        self.assertEqual(set(got), set(files) | {'apples/img/tree.png'})
        self.assertEqual(got['apples/statement.md'].decode(), 'Сколько яблок?\n')
        self.assertEqual(got['apples/img/tree.png'], bytes(range(256)) * 4)

    def test_nothing_readable_in_the_sealed_file(self):
        folder, _ = make_set(self.tmp)
        blob = sealed.seal(folder, self.public)
        for word in ('Яблоки', 'apples', 'statement', 'int main', 'monthly209901'):
            self.assertNotIn(word.encode(), blob)
        self.assertTrue(blob.startswith(sealed.MAGIC))
        # Every sealing is different, even of the same folder.
        self.assertNotEqual(blob, sealed.seal(folder, self.public))

    def test_another_key_cannot_open_it(self):
        folder, _ = make_set(self.tmp)
        blob = sealed.seal(folder, self.public)
        with self.assertRaisesRegex(sealed.SealError, 'another key'):
            sealed.open_sealed(blob, sealed.generate_private_key())

    def test_a_changed_byte_is_noticed(self):
        folder, _ = make_set(self.tmp)
        blob = bytearray(sealed.seal(folder, self.public))
        blob[-20] ^= 1
        with self.assertRaisesRegex(sealed.SealError, 'damaged'):
            sealed.open_sealed(bytes(blob), self.private)
        header = bytearray(sealed.seal(folder, self.public))
        header[20] ^= 1  # the ephemeral key is part of the authenticated header
        with self.assertRaises(sealed.SealError):
            sealed.open_sealed(bytes(header), self.private)

    def test_a_failed_opening_keeps_the_old_folder(self):
        folder, _ = make_set(self.tmp)
        dest = os.path.join(self.tmp, 'opened')
        sealed.unseal_into(sealed.seal(folder, self.public), self.private, dest)
        with self.assertRaises(sealed.SealError):
            sealed.unseal_into(b'garbage', self.private, dest)
        self.assertIn('apples/statement.md', tree(dest))
        self.assertEqual([n for n in os.listdir(self.tmp) if n.startswith('.unseal-')], [])

    def test_paths_outside_the_folder_and_links_are_refused(self):
        for name, kind in (('../evil', tarfile.REGTYPE), ('/etc/evil', tarfile.REGTYPE),
                           ('a/../../evil', tarfile.REGTYPE), ('link', tarfile.SYMTYPE)):
            data = io.BytesIO()
            with tarfile.open(fileobj=data, mode='w:gz') as tar:
                info = tarfile.TarInfo(name)
                info.type = kind
                if kind == tarfile.SYMTYPE:
                    info.linkname = '/etc/passwd'
                    tar.addfile(info)
                else:
                    info.size = 1
                    tar.addfile(info, io.BytesIO(b'x'))
            with self.assertRaises(sealed.SealError, msg=name):
                sealed.unpack(data.getvalue(), os.path.join(self.tmp, 'x' + str(abs(hash(name)))))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.tmp), 'evil')))

    def test_public_key_line(self):
        raw = sealed.parse_public_key('# comment\n' + self.public + '\n')
        self.assertEqual(len(raw), 32)
        self.assertEqual(len(sealed.fingerprint(raw)), 16)
        for bad in ('', 'ssh-ed25519 AAAA', sealed.KEY_PREFIX + ' !!!', sealed.KEY_PREFIX + ' QUJD'):
            with self.assertRaises(sealed.SealError):
                sealed.parse_public_key(bad)


class UnsealCommandTest(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.key = os.path.join(self.tmp, 'key', 'private.pem')
        self.sealed_root = os.path.join(self.tmp, 'content')
        self.sealed_dir = os.path.join(self.sealed_root, 'problemsets')
        self.private_root = os.path.join(self.tmp, 'private')
        self.private_dir = os.path.join(self.private_root, 'problemsets')
        os.makedirs(self.sealed_dir)

    def run_command(self, *extra):
        out = io.StringIO()
        call_command('unseal_content', self.sealed_root, self.private_root, '--key', self.key, *extra, stdout=out)
        return out.getvalue()

    def test_key_is_made_once_and_published(self):
        self.assertEqual(self.client.get('/content-key.pub').status_code, 404)
        out = self.run_command('--ensure-key')
        self.assertIn('new key', out)
        self.assertEqual(stat.S_IMODE(os.stat(self.key).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(self.key)).st_mode) & 0o077, 0)
        line = sealed.public_key_line(open(self.key, 'rb').read())
        response = self.client.get('/content-key.pub')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode().strip(), line)
        self.assertNotIn(b'PRIVATE', response.content)
        pem = open(self.key, 'rb').read()
        self.assertNotIn('new key', self.run_command('--ensure-key'))
        self.assertEqual(open(self.key, 'rb').read(), pem)
        self.assertEqual(MiscConfig.objects.filter(key='content_public_key').count(), 1)

    def test_without_a_key_and_without_ensure_nothing_is_made(self):
        with self.assertRaises(CommandError):
            self.run_command()
        self.assertFalse(os.path.exists(self.key))

    def test_sets_are_opened_kept_and_removed(self):
        self.run_command('--ensure-key')
        public = self.client.get('/content-key.pub').content.decode()
        folder, files = make_set(os.path.join(self.tmp, 'src'))
        with open(os.path.join(self.sealed_dir, 'monthly209901.sealed'), 'wb') as f:
            f.write(sealed.seal(folder, public))
        self.assertIn('opened problemsets/monthly209901', self.run_command())
        opened = os.path.join(self.private_dir, 'monthly209901')
        self.assertEqual(tree(opened)['apples/statement.ky.md'].decode(), files['apples/statement.ky.md'])
        self.assertEqual(stat.S_IMODE(os.stat(self.private_root).st_mode) & 0o077, 0)
        self.assertIn('same problemsets/monthly209901', self.run_command())

        # A new sealing of the set (a problem replaced) is opened again.
        with open(os.path.join(folder, 'apples', 'statement.md'), 'w', encoding='utf-8') as f:
            f.write('Новое условие\n')
        with open(os.path.join(self.sealed_dir, 'monthly209901.sealed'), 'wb') as f:
            f.write(sealed.seal(folder, public))
        self.assertIn('opened problemsets/monthly209901', self.run_command())
        self.assertEqual(tree(opened)['apples/statement.md'].decode(), 'Новое условие\n')

        # A set sealed for another server is reported, the others still open.
        with open(os.path.join(self.sealed_dir, 'other.sealed'), 'wb') as f:
            f.write(sealed.seal(folder, sealed.public_key_line(sealed.generate_private_key())))
        with self.assertRaises(CommandError):
            self.run_command()
        os.remove(os.path.join(self.sealed_dir, 'other.sealed'))

        # Published after the olympiad: the sealed file is gone, so is the private copy.
        os.remove(os.path.join(self.sealed_dir, 'monthly209901.sealed'))
        self.assertIn('removed problemsets/monthly209901', self.run_command())
        self.assertEqual(os.listdir(self.private_dir), [])


class SealScriptTest(SimpleTestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.private = sealed.generate_private_key()
        self.key = os.path.join(self.tmp, 'problemset_key.pub')
        with open(self.key, 'w') as f:
            f.write('# test\n' + sealed.public_key_line(self.private) + '\n')

    def seal(self, folder, out):
        return subprocess.run([sys.executable, str(ROOT / 'scripts' / 'dev' / 'seal.py'), 'problemsets', folder,
                               '--key', self.key, '--out', out], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True)

    def test_seals_a_set_that_only_the_key_owner_opens(self):
        folder, files = make_set(self.tmp)
        out = os.path.join(self.tmp, 'monthly209901.sealed')
        res = self.seal(folder, out)
        self.assertEqual(res.returncode, 0, res.stderr)
        dest = os.path.join(self.tmp, 'opened')
        sealed.unseal_into(open(out, 'rb').read(), self.private, dest)
        self.assertEqual(tree(dest)['apples/sol.cpp'].decode(), files['apples/sol.cpp'])

    def test_refuses_a_set_that_is_already_open_in_the_repository(self):
        folder = os.path.join(self.tmp, 'mix2026')
        shutil.copytree(make_set(self.tmp, 'x')[0], folder)
        res = self.seal(folder, os.path.join(self.tmp, 'a.sealed'))
        self.assertNotEqual(res.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'a.sealed')))


class RepositoryTest(SimpleTestCase):
    # Everything the repository holds under the content folders; anything else goes to content/ sealed.
    PLAIN = {
        'problemsets': {'mix2026/README.md', 'mix2026/build.py', 'train2026/statement_math.py'},
        'scripts/content': {'courses/_dsl.py'},
    }
    PLAIN_PROBLEMS = {'mix2026/shyrdak', 'mix2026/tandyr'}

    def tracked(self, folder):
        out = subprocess.run(['git', '-C', str(ROOT), 'ls-files', '--', folder], stdout=subprocess.PIPE,
                             check=False).stdout.decode()
        return [line[len(folder) + 1:] for line in out.splitlines() if line]

    def test_content_folders_hold_only_the_known_files(self):
        if not (ROOT / '.git').exists():
            self.skipTest('not a git checkout')
        for folder, allowed in self.PLAIN.items():
            extra = sorted(f for f in self.tracked(folder) if f not in allowed and not f.startswith('cosmos/') and
                           not any(f.startswith(p + '/') for p in self.PLAIN_PROBLEMS))
            self.assertEqual(extra, [], folder)

    def test_content_folder_holds_only_sealed_files(self):
        for path in sorted((ROOT / 'content').rglob('*')):
            if path.is_dir():
                continue
            self.assertTrue(path.name.endswith(sealed.SUFFIX), path)
            self.assertIn(path.parent.name, ('problemsets', 'courses', 'quizzes', 'files', 'pages'), path)
            self.assertTrue(path.read_bytes().startswith(sealed.MAGIC), path)
            self.assertEqual(sealed.blob_fingerprint(path.read_bytes()), sealed.fingerprint(
                sealed.parse_public_key((ROOT / 'server-config' / 'content_key.pub').read_text())), path)

    def test_no_data_files_beside_the_migrations(self):
        extra = sorted(p.name for p in (ROOT / 'judge' / 'migrations').iterdir()
                       if p.suffix not in ('.py', '.tsv') and p.name != '__pycache__')
        self.assertEqual(extra, [])

    def test_no_page_texts_in_the_repository(self):
        # The guide's texts are sealed as content/pages/guide; only its frame stays in templates/guide.
        self.assertEqual(sorted(p.name for p in (ROOT / 'templates' / 'guide').iterdir()), ['base.html', 'empty.html'])

    def test_no_editorial_texts_in_the_repository(self):
        self.assertFalse((ROOT / 'judge' / 'editorial_drafts').exists())

    def test_unpacked_copies_are_ignored_by_git(self):
        self.assertIn('/content-private/', (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines())

    def test_the_server_unpacks_before_adding(self):
        autodeploy = (ROOT / 'scripts' / 'server' / 'autodeploy.sh').read_text(encoding='utf-8')
        self.assertLess(autodeploy.index('unseal_content.sh'), autodeploy.index('import_problemsets.sh" $sets'))
        self.assertIn('$sealed_sets', autodeploy)
        deploy = (ROOT / 'scripts' / 'deploy.sh').read_text(encoding='utf-8')
        self.assertLess(deploy.index('unseal_content.sh'), deploy.index('load_quizzes'))
        importer = (ROOT / 'scripts' / 'server' / 'import_problemsets.sh').read_text(encoding='utf-8')
        # The unpacked copy comes first: deploy.sh leaves files removed from git where they were.
        self.assertIn('src=$PRIVATE/$set', importer)
        self.assertIn('[ -d "$src" ] || src=$APP/problemsets/$set', importer)
        self.assertLess(importer.index('src=$PRIVATE/$set'), importer.index('src=$APP/problemsets/$set'))
        self.assertIn('[ -d "$dir" ] || dir=$APP/problemsets/$set', autodeploy)
        self.assertLess(autodeploy.index('dir=$private/$set'), autodeploy.index('dir=$APP/problemsets/$set'))
        unseal = (ROOT / 'scripts' / 'server' / 'unseal_content.sh').read_text(encoding='utf-8')
        self.assertIn('--ensure-key', unseal)
        self.assertNotIn('/var/www', unseal.split('KEY=')[1].split('\n')[0])


class LoaderDirsTest(TestCase):
    """The loaders read the unpacked content too; a course there can use the shared helpers and its files."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_course_and_quiz_from_the_unpacked_content(self):
        from django.test import override_settings
        from judge.models import Course, Quiz
        from judge.models.tests.util import create_user
        create_user(username='owner1')
        course = os.path.join(self.tmp, 'courses', 'sealedcourse')
        os.makedirs(course)
        with open(os.path.join(course, 'course.py'), 'w', encoding='utf-8') as f:
            f.write("META = {'key': 'sealedcourse', 'title': 'Курс', 'version': 1}\n")
        with open(os.path.join(course, 'm01.py'), 'w', encoding='utf-8') as f:
            f.write("MODULE = {'title': 'Модуль', 'lessons': [{'title': 'Урок', 'required': True, "
                    "'blocks': [{'type': 'text', 'text': 'Текст'}, {'type': 'file', 'title': 'Файл', "
                    "'path': 'books/a.txt'}]}]}\n")
        os.makedirs(os.path.join(self.tmp, 'files', 'books'))
        with open(os.path.join(self.tmp, 'files', 'books', 'a.txt'), 'w') as f:
            f.write('книга')
        quiz = os.path.join(self.tmp, 'quizzes', 'sealedquiz')
        os.makedirs(quiz)
        with open(os.path.join(quiz, 'quiz.json'), 'w', encoding='utf-8') as f:
            json.dump({'key': 'sealedquiz', 'title': 'Викторина', 'questions': [
                {'text': 'Два плюс два?', 'type': 'single', 'time_limit': 20,
                 'options': [{'text': '3', 'is_correct': False}, {'text': '4', 'is_correct': True}]}]}, f)
        with override_settings(OLYMP_CONTENT_PRIVATE=self.tmp):
            call_command('load_courses', only='sealedcourse', stdout=io.StringIO())
            call_command('load_quizzes', stdout=io.StringIO())
        self.assertTrue(Course.objects.filter(key='sealedcourse').exists())
        self.assertTrue(Quiz.objects.filter(key='sealedquiz').exists())


class OlympiadProblemSetsMigrationTest(TestCase):
    """Migration 0277: the olympiads of January–June 2027 that have not started lose their old problems."""

    def test_old_problems_leave_coming_olympiads_and_stay_hidden(self):
        import importlib
        from datetime import timedelta

        from django.apps import apps
        from django.utils import timezone

        from judge.models import Contest, ContestProblem
        from judge.models.tests.util import create_problem
        migration = importlib.import_module('judge.migrations.0277_olympiad_problem_sets')
        now = timezone.now()
        coming, _ = Contest.objects.update_or_create(key='monthly202702', defaults=dict(
            name='Февраль', start_time=now + timedelta(days=50), end_time=now + timedelta(days=50, hours=3)))
        held, _ = Contest.objects.update_or_create(key='monthly202701', defaults=dict(
            name='Январь', start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=2)))
        old = create_problem(code='009001', name='Старая задача', is_public=True)
        kept = create_problem(code='009002', name='Задача идущей олимпиады', is_public=False)
        ContestProblem.objects.create(contest=coming, problem=old, order=1, points=100)
        ContestProblem.objects.create(contest=held, problem=kept, order=1, points=100)
        migration.forward(apps, None, now=now)
        self.assertFalse(ContestProblem.objects.filter(contest=coming).exists())
        old.refresh_from_db()
        self.assertFalse(old.is_public)
        self.assertTrue(ContestProblem.objects.filter(contest=held, problem=kept).exists())
