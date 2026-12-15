import importlib
from collections import Counter

from django.apps import apps
from django.db import connection
from django.test import TestCase

from judge.models import Organization

migration = importlib.import_module('judge.migrations.0239_kyrgyzstan_schools')
earlier = importlib.import_module('judge.migrations.0219_institution_list')


class KyrgyzstanSchoolsTest(TestCase):
    def test_list_is_loaded(self):
        rows = list(migration.institutions())
        self.assertGreater(len(rows), 1600)
        self.assertEqual(Counter(kind for kind, city, name, aliases in rows)['university'], 7)
        for kind, city, name, aliases in rows:
            self.assertIn(kind, migration.KIND_TEXT)
            self.assertTrue(0 < len(name) <= 128, name)
            self.assertLessEqual(len(city), 64)
            self.assertLessEqual(len(aliases), 255)
        schools = Organization.objects.filter(kind='school')
        self.assertGreater(schools.count(), 1600)
        name = 'Бишкекская гимназия-интернат №1 им. А. Каниметова'
        self.assertTrue(schools.filter(name=name, city='Бишкек').exists())
        self.assertTrue(Organization.objects.filter(kind='university', name__startswith='Бишкекский филиал Российского '
                                                                                        'экономического').exists())

    def test_no_duplicates_and_earlier_list_kept(self):
        pairs = Counter((name.lower(), city.lower()) for name, city in Organization.objects.values_list('name', 'city'))
        self.assertEqual([pair for pair, count in pairs.items() if count > 1], [])
        slugs = Counter(Organization.objects.values_list('slug', flat=True))
        self.assertEqual([slug for slug, count in slugs.items() if count > 1], [])
        for kind, city, name, aliases in earlier.INSTITUTIONS:
            self.assertTrue(Organization.objects.filter(name=name).exists(), name)
        self.assertFalse(Organization.objects.filter(short_name='').exists())
        self.assertTrue(all(len(short) <= 20 for short in Organization.objects.values_list('short_name', flat=True)))
        self.assertEqual(Organization.objects.get(name='Средняя школа им. А. Огонбаева').city, 'Таласский р-н')

    def test_running_again_adds_nothing_and_keeps_existing(self):
        Organization.objects.filter(name='Средняя школа им. А. Огонбаева').update(about='Своё описание', city='')
        before = Organization.objects.count()
        migration.add(apps, connection.schema_editor())
        self.assertEqual(Organization.objects.count(), before)
        self.assertEqual(Organization.objects.get(name='Средняя школа им. А. Огонбаева').about, 'Своё описание')

    def test_same_name_in_another_district_is_a_separate_school(self):
        Organization.objects.filter(name='Средняя школа №8').delete()
        Organization.objects.create(name='Средняя школа №8', slug='sh8-x', short_name='СШ 8', city='Другой р-н',
                                    about='Школа.', is_open=True, kind='school')
        migration.add(apps, connection.schema_editor())
        cities = set(Organization.objects.filter(name='Средняя школа №8').values_list('city', flat=True))
        self.assertIn('Другой р-н', cities)
        self.assertGreater(len(cities), 2)
