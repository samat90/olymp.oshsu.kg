"""Limits of the code runner (runner/server.py) that keep guests from taking it over."""
import importlib.util
import os
import sys
import types
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase


def load_runner():
    folder = os.path.join(settings.BASE_DIR, 'runner')
    stub = types.ModuleType('runner_exec')
    stub.RunnerError = type('RunnerError', (Exception,), {})
    stub.clean_files = stub.run_job = lambda *args, **kwargs: None
    with mock.patch.dict(sys.modules, {'runner_exec': stub}), mock.patch.object(sys, 'path', [folder] + sys.path):
        spec = importlib.util.spec_from_file_location('olymp_runner_server', os.path.join(folder, 'server.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


runner = load_runner()


class RunnerLimitsTest(SimpleTestCase):
    def test_guests_get_half_of_the_runner(self):
        server = types.SimpleNamespace(workers=4, queue=16)
        self.assertEqual(runner.guest_slots(server), 10)
        self.assertEqual(runner.guest_slots(types.SimpleNamespace(workers=1, queue=0)), 1)
        self.assertTrue(runner.is_guest('guest-abc'))
        self.assertFalse(runner.is_guest(42))

    def test_one_off_users_are_forgotten(self):
        limiter = runner.Limiter(20)
        with mock.patch.object(runner.time, 'monotonic', return_value=1000.0):
            for n in range(2001):
                self.assertIsNone(limiter.acquire('guest-%d' % n))
                limiter.release('guest-%d' % n)
        self.assertEqual(len(limiter.history), 2001)
        with mock.patch.object(runner.time, 'monotonic', return_value=1100.0):
            self.assertIsNone(limiter.acquire('user'))
        self.assertEqual(list(limiter.history), ['user'])
        self.assertEqual(dict(limiter.active), {'user': 1})

    def test_per_minute_and_one_at_a_time(self):
        limiter = runner.Limiter(2)
        self.assertIsNone(limiter.acquire('u'))
        self.assertIsNotNone(limiter.acquire('u'))
        limiter.release('u')
        self.assertIsNone(limiter.acquire('u'))
        limiter.release('u')
        self.assertIsNotNone(limiter.acquire('u'))
