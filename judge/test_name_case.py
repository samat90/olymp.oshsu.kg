import importlib

from django.apps import apps as global_apps
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from judge.models import TeacherRequest
from judge.models.tests.util import create_user
from judge.utils import course_logic
from judge.utils.person_name import normalize

migration = importlib.import_module('judge.migrations.0242_name_capitals')


class NormalizeTests(SimpleTestCase):
    def test_small_and_capital_letters(self):
        self.assertEqual(normalize('иванов'), 'Иванов')
        self.assertEqual(normalize('ИВАНОВ'), 'Иванов')
        self.assertEqual(normalize('иВАНОВ'), 'Иванов')
        self.assertEqual(normalize('Иванов'), 'Иванов')

    def test_spaces_and_several_words(self):
        self.assertEqual(normalize('  петр   ПЕТРОВИЧ '), 'Петр Петрович')
        self.assertEqual(normalize(''), '')
        self.assertEqual(normalize(None), '')

    def test_kyrgyz_letters(self):
        self.assertEqual(normalize('өмүрбеков'), 'Өмүрбеков')
        self.assertEqual(normalize('ҮСӨНОВА'), 'Үсөнова')
        self.assertEqual(normalize('ңаа'), 'Ңаа')

    def test_hyphen_and_initials(self):
        self.assertEqual(normalize('абду-рахман'), 'Абду-Рахман')
        self.assertEqual(normalize('САЛИЕВА-ТОКТОСУНОВА'), 'Салиева-Токтосунова')
        self.assertEqual(normalize('а.б.'), 'А.Б.')

    def test_particles_stay_small(self):
        self.assertEqual(normalize('асанбек УУЛУ'), 'Асанбек уулу')
        self.assertEqual(normalize('АЙГУЛЬ кызы'), 'Айгуль кызы')
        self.assertEqual(normalize('Мамед Оглы'), 'Мамед оглы')
        self.assertEqual(normalize('asanbek uulu'), 'Asanbek uulu')
        self.assertEqual(normalize('уулу'), 'Уулу')

    def test_latin_and_apostrophe(self):
        self.assertEqual(normalize('ivanov'), 'Ivanov')
        self.assertEqual(normalize("sa'dulla"), "Sa'dulla")

    def test_same_result_twice(self):
        for value in ('асанбек уулу', 'абду-рахман', 'ИВАНОВ ПЕТР'):
            self.assertEqual(normalize(normalize(value)), normalize(value))


class SaveTests(TestCase):
    fixtures = ['language_small.json']

    def test_any_save_of_a_user(self):
        user = User.objects.create_user('n1', first_name='айбек асанбекович', last_name='СУЛТАНОВ')
        user.refresh_from_db()
        self.assertEqual((user.last_name, user.first_name), ('Султанов', 'Айбек Асанбекович'))

    def test_profile_form(self):
        user = create_user(username='student')
        self.client.force_login(user)
        profile = user.profile
        response = self.client.post(reverse('user_edit_profile'), {
            'timezone': profile.timezone, 'language': profile.language_id, 'ace_theme': 'auto',
            'site_theme': 'auto', 'about': '', 'user_script': '', 'math_engine': 'auto',
            'last_name': 'асанбек уулу', 'first_name': 'НУРЛАН',
        })
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertEqual((user.last_name, user.first_name), ('Асанбек уулу', 'Нурлан'))

    def test_course_certificate_name(self):
        user = create_user(username='learner')
        course_logic.save_name(user, 'токтогулова', 'жылдыз', 'бакытовна')
        user.refresh_from_db()
        self.assertEqual(course_logic.split_name(user), ('Токтогулова', 'Жылдыз', 'Бакытовна'))

    def test_teacher_request(self):
        user = create_user(username='teacher')
        row = TeacherRequest.objects.create(user=user.profile, last_name='ОМУРОВ', first_name='бакыт',
                                            middle_name='сапарович', phone='1', workplace='ОшГУ', position='x')
        row.refresh_from_db()
        self.assertEqual((row.last_name, row.first_name, row.middle_name), ('Омуров', 'Бакыт', 'Сапарович'))


class MigrationTests(TestCase):
    fixtures = ['language_small.json']

    def test_fixes_names_already_saved(self):
        good = create_user(username='good', first_name='Айбек', last_name='Султанов')
        bad = create_user(username='bad')
        empty = create_user(username='empty')
        User.objects.filter(pk=bad.pk).update(first_name='нурлан', last_name='АСАНБЕК УУЛУ')
        migration.forwards(global_apps, None)
        bad.refresh_from_db()
        good.refresh_from_db()
        empty.refresh_from_db()
        self.assertEqual((bad.last_name, bad.first_name), ('Асанбек уулу', 'Нурлан'))
        self.assertEqual((good.last_name, good.first_name), ('Султанов', 'Айбек'))
        self.assertEqual((empty.last_name, empty.first_name), ('', ''))
