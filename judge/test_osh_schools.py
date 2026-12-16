import importlib
from collections import Counter

from django.apps import apps
from django.db import connection
from django.test import TestCase

from judge.models import InstitutionRequest, Organization
from judge.models.tests.util import create_user

migration = importlib.import_module('judge.migrations.0243_osh_schools')
first = importlib.import_module('judge.migrations.0239_kyrgyzstan_schools')
more = importlib.import_module('judge.migrations.0241_kyrgyzstan_schools_more')


class OshSchoolsTest(TestCase):
    def request(self, username, name, city=''):
        profile = create_user(username=username).profile
        return InstitutionRequest.objects.create(profile=profile, name=name, city=city)

    def bind(self):
        with connection.schema_editor() as editor:
            migration.bind(apps, editor)

    def test_list_is_loaded(self):
        rows = list(migration.institutions())
        self.assertGreater(len(rows), 50)
        self.assertEqual({city for kind, city, name, aliases in rows}, {'Ош', 'Бишкек'})
        for kind, city, name, aliases in rows:
            self.assertIn(kind, first.KIND_TEXT)
            self.assertTrue(0 < len(name) <= 128, name)
            self.assertLessEqual(len(aliases), 255)
            self.assertTrue(Organization.objects.filter(name=name, city=city, kind=kind).exists(), name)
        osh = Organization.objects.filter(city='Ош', kind='school', name__contains='Купуева')
        self.assertEqual(osh.count(), 1)
        self.assertTrue(Organization.objects.filter(city='Ош', name='Kupuev Academy').exists())

    def test_no_repeats(self):
        earlier = {(name.lower(), city.lower()) for path in (first.DATA, more.DATA)
                   for kind, city, name, aliases in first.institutions(path)}
        rows = [(name.lower(), city.lower()) for kind, city, name, aliases in migration.institutions()]
        self.assertEqual(len(rows), len(set(rows)))
        self.assertEqual(set(rows) & earlier, set())
        pairs = Counter((name.lower(), city.lower()) for name, city in Organization.objects.values_list('name', 'city'))
        self.assertEqual([pair for pair, count in pairs.items() if count > 1], [])
        slugs = Counter(Organization.objects.values_list('slug', flat=True))
        self.assertEqual([slug for slug, count in slugs.items() if count > 1], [])

    def test_more_names_for_existing(self):
        org = Organization.objects.get(city='Ош', name='Средняя школа №52')
        self.assertIn('Кыргыз-Турк достук', org.aliases)
        self.assertIn('СШ 52', org.aliases)
        self.assertIn('ОшГПУ', Organization.objects.get(name__startswith='Ошский государственный педагогический').aliases)

    def test_running_again_adds_nothing(self):
        before = Organization.objects.count()
        aliases = Organization.objects.get(city='Ош', name='Лицей Себат').aliases
        with connection.schema_editor() as editor:
            migration.add(apps, editor)
        self.assertEqual(Organization.objects.count(), before)
        self.assertEqual(Organization.objects.get(city='Ош', name='Лицей Себат').aliases, aliases)

    def test_exact_name_binds_student(self):
        item = self.request('rayana-test', 'академия купуева п.к')
        other = Organization.objects.get(city='Ош', name='Средняя школа №7')
        item.profile.organizations.add(other)
        self.bind()
        item.refresh_from_db()
        org = Organization.objects.get(name='Академия им. профессора П. К. Купуева')
        self.assertEqual(item.status, 'merged')
        self.assertEqual(item.organization, org)
        self.assertIsNotNone(item.reviewed)
        profile = item.profile
        profile.refresh_from_db()
        self.assertEqual(list(profile.organizations.all()), [org])
        self.assertEqual(profile.institution, org.name)

    def test_city_narrows_the_match(self):
        item = self.request('school-56', 'СШ 56', city='Ош')
        self.bind()
        item.refresh_from_db()
        self.assertEqual(item.status, 'merged')
        self.assertEqual(item.organization.name, 'Средняя школа №56 им. Чолпона')

    def test_ambiguous_or_unknown_names_stay(self):
        items = [self.request('firez-test', 'Академия Купуева', city='Ош'), self.request('tolgonay-test', 'куп'),
                 self.request('school-test', 'ШКОЛА'), self.request('no-city', 'СШ 56')]
        self.bind()
        for item in items:
            item.refresh_from_db()
            self.assertEqual(item.status, 'pending', item.name)
            self.assertIsNone(item.organization)
            self.assertFalse(item.profile.organizations.exists())

    def test_keeps_group_membership(self):
        group = Organization.objects.create(name='Кружок', slug='kruzhok', short_name='Кружок', kind='group')
        item = self.request('with-group', 'ESIT', city='Ош')
        item.profile.organizations.add(group)
        self.bind()
        names = set(item.profile.organizations.values_list('name', flat=True))
        self.assertEqual(names, {'Кружок', 'Школа ESIT'})

    def test_remove_drops_new_schools_and_names(self):
        org = Organization.objects.get(city='Ош', name='Школа ESIT')
        org.admins.add(create_user(username='esit-admin').profile)
        with connection.schema_editor() as editor:
            migration.remove(apps, editor)
        self.assertTrue(Organization.objects.filter(pk=org.pk).exists())
        self.assertFalse(Organization.objects.filter(name='Kupuev Academy').exists())
        self.assertEqual(Organization.objects.get(city='Ош', name='Лицей Себат').aliases, '')
        self.assertEqual(Organization.objects.get(city='Ош', name='Средняя школа №52').aliases, 'СШ 52')
