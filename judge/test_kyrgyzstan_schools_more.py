import importlib
from collections import Counter

from django.apps import apps
from django.db import connection
from django.test import TestCase

from judge.models import Organization
from judge.models.tests.util import create_user

migration = importlib.import_module('judge.migrations.0241_kyrgyzstan_schools_more')
first = importlib.import_module('judge.migrations.0239_kyrgyzstan_schools')


class KyrgyzstanSchoolsMoreTest(TestCase):
    def test_list_is_loaded(self):
        rows = list(migration.institutions())
        self.assertGreater(len(rows), 600)
        kinds = Counter(kind for kind, city, name, aliases in rows)
        self.assertEqual(kinds['university'], 3)
        for kind, city, name, aliases in rows:
            self.assertIn(kind, first.KIND_TEXT)
            self.assertTrue(0 < len(name) <= 128, name)
            self.assertLessEqual(len(city), 64)
            self.assertLessEqual(len(aliases), 255)
            self.assertTrue(Organization.objects.filter(name=name, city=city, kind=kind).exists(), name)
        self.assertGreater(Organization.objects.filter(kind='school', city__endswith='Сузакский р-н').count(), 80)
        self.assertGreater(Organization.objects.filter(kind='school', city__endswith='Чаткальский р-н').count(), 10)

    def test_no_repeats_with_the_first_list(self):
        first_rows = {(name.lower(), city.lower()) for kind, city, name, aliases in first.institutions()}
        rows = [(name.lower(), city.lower()) for kind, city, name, aliases in migration.institutions()]
        self.assertEqual(len(rows), len(set(rows)))
        self.assertEqual(set(rows) & first_rows, set())
        pairs = Counter((name.lower(), city.lower()) for name, city in Organization.objects.values_list('name', 'city'))
        self.assertEqual([pair for pair, count in pairs.items() if count > 1], [])
        slugs = Counter(Organization.objects.values_list('slug', flat=True))
        self.assertEqual([slug for slug, count in slugs.items() if count > 1], [])
        shorts = Organization.objects.values_list('short_name', flat=True)
        self.assertTrue(all(0 < len(short) <= 20 for short in shorts))

    def test_first_list_kept(self):
        for kind, city, name, aliases in first.institutions():
            self.assertTrue(Organization.objects.filter(name=name).exists(), name)

    def test_running_again_adds_nothing_and_keeps_existing(self):
        name = 'Средняя школа им. А. Тажибаева'
        Organization.objects.filter(name=name).update(about='Своё описание')
        before = Organization.objects.count()
        migration.add(apps, connection.schema_editor())
        self.assertEqual(Organization.objects.count(), before)
        self.assertEqual(set(Organization.objects.filter(name=name).values_list('about', flat=True)), {'Своё описание'})

    def test_remove_keeps_schools_with_members(self):
        org = Organization.objects.get(name='Средняя школа им. А. Тажибаева')
        org.admins.add(create_user(username='school-admin').profile)
        migration.remove(apps, connection.schema_editor())
        self.assertTrue(Organization.objects.filter(pk=org.pk).exists())
        self.assertFalse(Organization.objects.filter(name='Средняя школа №84', city='Бишкек').exists())
