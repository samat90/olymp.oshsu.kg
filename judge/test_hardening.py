"""Settings and limits added after the December 2026 security review (docs/SECURITY-2026-12.md)."""
import os
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.models import MiscConfig, Organization
from judge.test_signin import SecretsMixin
from judge.utils import institution_search, quiz_ai, site_secrets

SETTINGS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dmoj', 'settings.py')


class SettingsTests(SimpleTestCase):
    def load(self, local):
        """dmoj/settings.py read with the given local_settings.py next to it."""
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        shutil.copy(SETTINGS, os.path.join(directory, 'settings.py'))
        with open(os.path.join(directory, 'local_settings.py'), 'w', encoding='utf-8') as f:
            f.write(local)
        return subprocess.run([sys.executable, '-c', 'import runpy, sys; s = runpy.run_path(sys.argv[1]); '
                               'print([v.get("OPTIONS") for v in s["AUTH_PASSWORD_VALIDATORS"]])',
                               os.path.join(directory, 'settings.py')], capture_output=True, text=True)

    def test_production_needs_its_own_key(self):
        result = self.load('DEBUG = False\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('SECRET_KEY is the public one', result.stderr)
        self.assertEqual(self.load('DEBUG = False\nSECRET_KEY = "own-key-0123456789"\n').returncode, 0)
        self.assertEqual(self.load('').returncode, 0)  # a developer's machine

    def test_short_passwords_whatever_local_settings_say(self):
        result = self.load('SECRET_KEY = "own"\nDEBUG = False\nAUTH_PASSWORD_VALIDATORS = []\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("'min_length': 8", result.stdout)
        own = ("SECRET_KEY = 'own'\nAUTH_PASSWORD_VALIDATORS = [{'NAME': "
               "'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 10}}]\n")
        self.assertIn("[{'min_length': 10}]", self.load(own).stdout)

    def test_validator_is_on_here(self):
        with override_settings(AUTH_PASSWORD_VALIDATORS=[
                v for v in self.settings_validators() if v['NAME'].endswith('.MinimumLengthValidator')]):
            with self.assertRaises(ValidationError):
                validate_password('short7')
            validate_password('long enough 8')

    @staticmethod
    def settings_validators():
        from django.conf import settings
        return settings.AUTH_PASSWORD_VALIDATORS


class AIKeysTests(SecretsMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.account('samat1', 'boss@example.com', is_superuser=True, is_staff=True)
        self.url = reverse('admin_integrations')

    def test_only_developers_open_the_page(self):
        self.account('boss', 'other@example.com', is_superuser=True, is_staff=True)
        self.client.login(username='boss', password='pass-word-1')
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_the_proxy_is_saved_in_the_file_and_never_shown(self):
        self.client.login(username='samat1', password='pass-word-1')
        response = self.client.post(self.url, {'action': 'ai', 'ai_proxy': 'http://user:hidden-55@proxy:3128'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(site_secrets.load()['ai_proxy'], 'http://user:hidden-55@proxy:3128')
        self.assertFalse(MiscConfig.objects.filter(key='ai_proxy').exists())
        page = self.client.get(self.url)
        self.assertNotContains(page, 'hidden-55')
        self.assertNotContains(page, 'ai_gemini_key')   # the keys are in the list of AI keys
        self.assertContains(page, reverse('admin:judge_aikey_changelist'))
        with override_settings(QUIZ_AI_PROXY=None):
            self.assertEqual(quiz_ai.config('QUIZ_AI_PROXY', 'ai_proxy'), 'http://user:hidden-55@proxy:3128')
        self.client.post(self.url, {'action': 'ai', 'ai_proxy': '', 'forget_ai_proxy': '1'})
        self.assertNotIn('ai_proxy', site_secrets.load())

    def test_old_keys_in_the_database_still_work(self):
        MiscConfig.objects.create(key='ai_groq_key', value='groq-old-1')
        with override_settings(QUIZ_AI_GROQ_KEY=None):
            os.environ.pop('QUIZ_AI_GROQ_KEY', None)
            self.assertEqual(quiz_ai.config('QUIZ_AI_GROQ_KEY', 'ai_groq_key'), 'groq-old-1')

    def test_admin_does_not_take_keys_into_the_database(self):
        from judge.admin.interface import MiscConfigForm
        self.assertFalse(MiscConfigForm({'key': 'ai_gemini_key', 'value': 'x'}).is_valid())
        self.assertTrue(MiscConfigForm({'key': 'site_banner', 'value': 'x'}).is_valid())

    def migrate(self):
        from django.apps import apps
        from django.db import connection
        module = __import__('judge.migrations.0231_ai_keys_out_of_database', fromlist=['move_keys'])
        module.move_keys(apps, type('Editor', (), {'connection': connection})())

    def test_migration_moves_the_keys(self):
        site_secrets.save({'email_host': 'mail.example.com'})
        MiscConfig.objects.create(key='ai_gemini_key', value='gemini-db-1')
        MiscConfig.objects.create(key='ai_proxy', value='http://user:pw@proxy:3128')
        MiscConfig.objects.create(key='site_banner', value='stays')
        self.migrate()
        stored = site_secrets.load()
        self.assertEqual(stored['email_host'], 'mail.example.com')
        self.assertEqual(stored['ai_gemini_key'], 'gemini-db-1')
        self.assertEqual(stored['ai_proxy'], 'http://user:pw@proxy:3128')
        left = set(MiscConfig.objects.values_list('key', flat=True))
        self.assertIn('site_banner', left)
        self.assertFalse(left & {'ai_gemini_key', 'ai_proxy'})

    def test_migration_keeps_the_keys_when_the_file_is_damaged(self):
        with open(site_secrets.path(), 'w', encoding='utf-8') as f:
            f.write('{not json')
        MiscConfig.objects.create(key='ai_gemini_key', value='gemini-db-1')
        with patch('builtins.print'):
            self.migrate()
        self.assertTrue(MiscConfig.objects.filter(key='ai_gemini_key').exists())
        with open(site_secrets.path(), encoding='utf-8') as f:
            self.assertEqual(f.read(), '{not json')


class InstitutionListTests(TestCase):
    def setUp(self):
        institution_search.forget_institutions()
        self.addCleanup(institution_search.forget_institutions)

    def school(self, name):
        return Organization.objects.create(name=name, slug=name.lower().replace(' ', '-'), short_name=name[:20],
                                           kind=Organization.INSTITUTION_KINDS[0], is_open=True)

    def test_list_follows_changes(self):
        school = self.school('Школа Тестовая Звезда')
        self.assertIn(school, institution_search.search_institutions('Тестовая Звезда'))
        school.name = 'Школа Лунная Долина'
        school.save()
        self.assertIn(school, institution_search.search_institutions('Лунная Долина'))
        Organization.objects.filter(id=school.id).update(is_open=False)  # no signal: the count tells
        self.assertNotIn(school, institution_search.search_institutions('Лунная Долина'))

    def test_long_queries_are_cut(self):
        with patch.object(institution_search, 'search', return_value=[]) as search:
            institution_search.search_institutions('Тестовая Звезда ' + 'слово ' * 500)
            institution_search.search_institutions('я' * 5000)
        self.assertEqual(search.call_args_list[0].args[1], 'Тестовая Звезда слово слово слово слово')
        self.assertEqual(len(search.call_args_list[1].args[1]), institution_search.MAX_QUERY)


class CertificateCacheTests(SimpleTestCase):
    def test_second_request_is_not_drawn_again(self):
        from types import SimpleNamespace

        from judge.utils import course_certificate as module
        cache.clear()
        course = SimpleNamespace(language='ru', kind='course', title='Курс')
        enrollment = SimpleNamespace(course=course, certificate_code='OL26-000001-AA')
        with patch.object(module, 'render_certificate', return_value=b'%PDF-1') as draw, \
                patch.object(module, 'holder_name', return_value='Иванов Пётр'), \
                patch.object(module, 'completed_line', return_value='done'), \
                patch.object(module, 'grade_line', return_value=''), \
                patch.object(module, 'certificate_date', return_value='2026-12-15'), \
                patch.object(module, 'instructor_name', return_value='Учитель'):
            self.assertEqual(module.certificate_pdf(enrollment, 'https://x/c'), b'%PDF-1')
            self.assertEqual(module.certificate_pdf(enrollment, 'https://x/c'), b'%PDF-1')
            self.assertEqual(draw.call_count, 1)
            module.holder_name.return_value = 'Иванова Мария'  # a new name is drawn anew
            module.certificate_pdf(enrollment, 'https://x/c')
            self.assertEqual(draw.call_count, 2)
        cache.clear()
