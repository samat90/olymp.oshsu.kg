"""Rust everywhere: every problem, the compiler and the editors (migration 0262), the code runner, and the
judge executor scripts/judge/RUST.py (with stand-ins for the judge-server, which is not installed with the site;
the real sandbox is checked on the judge by scripts/judge/test_rust_executor.py)."""
import importlib.util
import os
import sys
import types
from importlib import import_module
from unittest import mock

from django.apps import apps
from django.conf import settings
from django.db import connection
from django.test import SimpleTestCase, TestCase

from judge.models import Language, Problem, ProblemGroup
from judge.utils.languages import problem_languages
from judge.views.workspace import editor_language_info, language_for_name

migration = import_module('judge.migrations.0262_rust_language')


class RustLanguageTest(TestCase):
    def test_rust_is_a_language_of_every_problem(self):
        group = ProblemGroup.objects.create(name='g', full_name='g')
        old = Problem.objects.create(code='rustold', name='old', group=group, description='x', time_limit=1,
                                     memory_limit=65536, points=1)
        Language.objects.filter(key='RUST').update(name='Rust', template='#[macro_use] extern crate dmoj;')
        migration.forward(apps, connection.schema_editor())
        rust = Language.objects.get(key='RUST')
        self.assertEqual((rust.name, rust.short_name, rust.ace, rust.pygments, rust.extension),
                         ('Rust 1.100', 'Rust', 'rust', 'rust', 'rs'))
        self.assertNotIn('dmoj', rust.template)
        self.assertIn(rust, old.allowed_languages.all())
        self.assertIn(rust, problem_languages())
        migration.forward(apps, connection.schema_editor())  # twice: nothing doubles
        self.assertEqual(old.allowed_languages.filter(key='RUST').count(), 1)

    def test_the_editors_know_rust(self):
        migration.forward(apps, connection.schema_editor())
        languages = list(problem_languages())
        info = {lang['key']: lang for lang in editor_language_info(languages)}
        self.assertEqual((info['RUST']['ace'], info['RUST']['ext'], info['RUST']['file']), ('rust', 'rs', False))
        self.assertEqual(language_for_name('main.rs', languages), 'RUST')


def load_runner_exec():
    folder = os.path.join(settings.BASE_DIR, 'runner')
    with mock.patch.object(sys, 'path', [folder] + sys.path):
        spec = importlib.util.spec_from_file_location('olymp_runner_exec', os.path.join(folder, 'runner_exec.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class RunnerRustTest(SimpleTestCase):
    def test_modules_next_to_the_program_are_passed(self):
        runner_exec = load_runner_exec()
        extra = {'util.rs': b'pub fn f() {}', 'notes.txt': b'x', 'Main.java': b'class Main {}'}
        self.assertEqual(runner_exec.helper_files('RUST', extra), {'util.rs': b'pub fn f() {}'})


class FakeCompiledExecutor:
    runtime_dict = {}
    _dir = '/tmp/sub'
    _code = '/tmp/sub/aplusb.rs'

    def get_compiler_read_fs(self):
        return ['base']

    def get_compiled_file(self):
        return '/tmp/sub/aplusb'


def load_rust():
    stubs = {name: types.ModuleType(name) for name in (
        'dmoj', 'dmoj.cptbox', 'dmoj.cptbox.filesystem_policies', 'dmoj.executors', 'dmoj.executors.compiled_executor')}
    stubs['dmoj.cptbox.filesystem_policies'].RecursiveDir = lambda path: ('dir', path)
    stubs['dmoj.executors.compiled_executor'].CompiledExecutor = FakeCompiledExecutor
    with mock.patch.dict(sys.modules, stubs):
        path = os.path.join(settings.BASE_DIR, 'scripts', 'judge', 'RUST.py')
        spec = importlib.util.spec_from_file_location('olymp_judge_rust', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


rust = load_rust()


class RustExecutorTest(SimpleTestCase):
    def setUp(self):
        rust.Executor.runtime_dict = {}

    def test_the_toolchain_of_install_rust_is_found_without_a_runtime_line(self):
        with mock.patch.object(rust.os.path, 'isfile', side_effect=lambda p: p == rust.DEFAULT_RUSTC):
            self.assertEqual(rust.Executor.get_command(), '/home/admin/toolchains/rust-1.100.1/bin/rustc')
        with mock.patch.object(rust.os.path, 'isfile', return_value=False):
            self.assertIsNone(rust.Executor.get_command())

    def test_a_runtime_line_takes_precedence(self):
        rust.Executor.runtime_dict = {'rustc': '/opt/rust/bin/rustc'}
        self.assertEqual(rust.Executor.get_command(), '/opt/rust/bin/rustc')
        self.assertEqual(rust.Executor().get_compiler_read_fs(), ['base', ('dir', '/opt/rust')])

    def test_the_default_toolchain_is_readable_by_the_compiler(self):
        self.assertEqual(rust.Executor.compiler_read_fs, [('dir', rust.DEFAULT_HOME)])
        with mock.patch.object(rust.os.path, 'isfile', return_value=True), \
                mock.patch.object(rust.os.path, 'realpath', side_effect=lambda p: p):
            self.assertEqual(rust.Executor().get_compiler_read_fs(), ['base'])

    def test_compile_command(self):
        rust.Executor.runtime_dict = {'rustc': '/opt/rust/bin/rustc'}
        args = rust.Executor().get_compile_args()
        self.assertEqual(args[:4], ['/opt/rust/bin/rustc', '--edition', '2024', '-O'])
        self.assertIn('ONLINE_JUDGE', args)
        # The file is named without its folder, so error messages say nothing about the judge's layout.
        self.assertEqual(args[-3:], ['-o', '/tmp/sub/aplusb', 'aplusb.rs'])

    def test_the_install_script_and_the_executor_agree_on_the_version(self):
        with open(os.path.join(settings.BASE_DIR, 'scripts', 'judge', 'install_rust.sh')) as f:
            script = f.read()
        self.assertIn('VERSION=%s\n' % rust.VERSION, script)
        self.assertIn('/home/admin/toolchains/rust-$VERSION', script)
