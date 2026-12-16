import re
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.conf import settings
from django.db import connection
from django.test import Client, TestCase
from django.urls import reverse

from judge.models import Solution
from judge.models.tests.util import create_problem, create_user

migration = import_module('judge.migrations.0237_archive_editorial_drafts')
publishing = import_module('judge.migrations.0240_publish_archive_editorials')
SCHEMA = SimpleNamespace(connection=connection)


class EditorialDraftsTests(TestCase):
    def setUp(self):
        self.drafts = list(migration.drafts())

    def test_fifty_drafts_with_clean_text(self):
        self.assertEqual(len(self.drafts), 50)
        banned = re.compile(r'claude|anthropic|нейросет|chatgpt|\bии\b|\bai\b', re.I)
        for code, name, content in self.drafts:
            self.assertRegex(code, r'^\d{6}$')
            self.assertTrue(content.strip(), code)
            self.assertLess(len(content), 1500, code)
            self.assertFalse(set(content) & settings.DMOJ_PROBLEM_STATEMENT_DISALLOWED_CHARACTERS, code)
            self.assertNotIn('~', content, code)
            self.assertIsNone(banned.search(content), code)
            self.assertEqual(content.count('```') % 2, 0, code)

    def test_drafts_are_added_hidden_and_only_once(self):
        problem = create_problem(code='001029', name='A + B', is_public=True)
        create_problem(code='001049', name='Торт', is_public=True)
        migration.add(apps, SCHEMA)
        migration.add(apps, SCHEMA)
        self.assertEqual(Solution.objects.filter(problem__code__in=['001029', '001049']).count(), 2)
        solution = Solution.objects.get(problem=problem)
        self.assertFalse(solution.is_public)
        self.assertIn('long long', solution.content)

    def test_existing_editorial_and_other_problem_left_alone(self):
        own = create_problem(code='001036', name='Неглухой телефон', is_public=True)
        Solution.objects.create(problem=own, is_public=True, publish_on='2026-01-01T00:00:00Z', content='свой разбор')
        create_problem(code='001037', name='Совсем другая задача', is_public=True)
        migration.add(apps, SCHEMA)
        self.assertEqual(Solution.objects.get(problem=own).content, 'свой разбор')
        self.assertFalse(Solution.objects.filter(problem__code='001037').exists())

    def test_reverse_removes_only_untouched_drafts(self):
        a = create_problem(code='001041', name='Эния', is_public=True)
        b = create_problem(code='001042', name='Гулливер', is_public=True)
        migration.add(apps, SCHEMA)
        Solution.objects.filter(problem=b).update(content='поправил')
        migration.remove(apps, SCHEMA)
        self.assertFalse(Solution.objects.filter(problem=a).exists())
        self.assertTrue(Solution.objects.filter(problem=b).exists())

    def test_hidden_draft_not_shown_to_students(self):
        create_problem(code='001045', name='Игра', is_public=True)
        migration.add(apps, SCHEMA)
        url = reverse('problem_editorial', args=['001045'])
        student = create_user(username='student_ed')
        client = Client()
        client.force_login(student)
        self.assertEqual(client.get(url).status_code, 404)
        admin = create_user(username="admin_ed", is_superuser=True, is_staff=True)
        client.force_login(admin)
        page = client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '99')


class PublishEditorialsTests(TestCase):
    def test_untouched_drafts_become_public_and_students_see_them(self):
        create_problem(code='001045', name='Игра', is_public=True)
        edited = create_problem(code='001049', name='Торт', is_public=True)
        migration.add(apps, SCHEMA)
        Solution.objects.filter(problem=edited).update(content='свой вариант')
        publishing.publish(apps, SCHEMA)
        self.assertTrue(Solution.objects.get(problem__code='001045').is_public)
        self.assertFalse(Solution.objects.get(problem=edited).is_public)
        student = create_user(username='student_pub')
        client = Client()
        client.force_login(student)
        page = client.get(reverse('problem_editorial', args=['001045']))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '495')

    def test_hand_written_editorial_keeps_its_visibility(self):
        own = create_problem(code='001036', name='Неглухой телефон', is_public=True)
        Solution.objects.create(problem=own, is_public=False, publish_on='2026-01-01T00:00:00Z', content='черновик')
        publishing.publish(apps, SCHEMA)
        self.assertFalse(Solution.objects.get(problem=own).is_public)

    def test_hide_reverts_only_drafts(self):
        create_problem(code='001041', name='Эния', is_public=True)
        migration.add(apps, SCHEMA)
        publishing.publish(apps, SCHEMA)
        publishing.hide(apps, SCHEMA)
        self.assertFalse(Solution.objects.get(problem__code='001041').is_public)
