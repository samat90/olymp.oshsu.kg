"""The C#/F# executor for the judge (scripts/judge/CSHARP.py): the .NET host must be able to find itself.

The judge-server is not installed with the site, so its modules are replaced with small stand-ins here.
The real sandbox is checked on the judge by scripts/judge/test_csharp_executor.py.
"""
import importlib.util
import os
import sys
import types
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase


class FakeTracer:
    def __init__(self):
        self.checked = []

    def _access_check(self, debugger, file, fs_jail):
        self.checked.append(file)


class FakeCompiledExecutor:
    def get_security(self, launch_kwargs=None, extra_fs=None):
        return FakeTracer()

    def get_compiler_security(self):
        return FakeTracer()


def load_csharp():
    stubs = {}
    for name in ('dmoj', 'dmoj.cptbox', 'dmoj.cptbox.filesystem_policies', 'dmoj.cptbox.handlers',
                 'dmoj.executors', 'dmoj.executors.compiled_executor'):
        stubs[name] = types.ModuleType(name)
    stubs['dmoj.cptbox.filesystem_policies'].ExactFile = lambda path: path
    stubs['dmoj.cptbox.handlers'].ACCESS_EPERM = lambda debugger: False
    stubs['dmoj.executors.compiled_executor'].CompiledExecutor = FakeCompiledExecutor
    with mock.patch.dict(sys.modules, stubs):
        path = os.path.join(settings.BASE_DIR, 'scripts', 'judge', 'CSHARP.py')
        spec = importlib.util.spec_from_file_location('olymp_judge_csharp', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


csharp = load_csharp()
debugger = types.SimpleNamespace(pid=4242, tid=4243)


class DotnetOwnPathTest(SimpleTestCase):
    def check(self, tracer, path):
        tracer._access_check(debugger, path, None)
        return tracer.checked[-1]

    def test_own_proc_folder_is_checked_as_proc_self(self):
        for tracer in (csharp.Executor().get_security(), csharp.Executor().get_compiler_security()):
            self.assertEqual(self.check(tracer, '/proc/4242'), '/proc/self')
            self.assertEqual(self.check(tracer, '/proc/4243'), '/proc/self')
            self.assertEqual(self.check(tracer, '/proc/4242/'), '/proc/self')

    def test_other_paths_are_left_alone(self):
        tracer = csharp.Executor().get_security()
        for path in ('/proc/1', '/proc/42420', '/proc/self/exe', '/proc/4242/exe', '/home/admin/judge.yml',
                     '/proc/4242/../1'):
            self.assertEqual(self.check(tracer, path), path)
