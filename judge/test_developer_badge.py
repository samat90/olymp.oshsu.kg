from importlib import import_module

from django.apps import apps
from django.test import Client, TestCase
from django.urls import reverse

from judge.jinja2.reference import link_user
from judge.models import Profile
from judge.models.tests.util import create_user


def make_developer(username):
    user = create_user(username=username)
    Profile.objects.filter(user=user).update(is_developer=True)
    return user


class DeveloperBadgeTests(TestCase):
    fixtures = ['language_small.json']

    def test_link_user_marks_the_developer_only(self):
        developer = make_developer('badge_dev')
        student = create_user(username='badge_student')
        self.assertIn('developer-mark', link_user(Profile.objects.get(user=developer)))
        self.assertNotIn('developer-mark', link_user(Profile.objects.get(user=student)))

    def test_developer_and_teacher_marks_together(self):
        user = make_developer('badge_both')
        Profile.objects.filter(user=user).update(is_teacher=True)
        html = link_user(Profile.objects.get(user=user))
        self.assertIn('developer-mark', html)
        self.assertIn('teacher-mark', html)

    def test_profile_page_label(self):
        make_developer('badge_page')
        create_user(username='badge_plain')
        self.assertContains(Client().get(reverse('user_page', args=['badge_page'])), 'developer-label')
        self.assertNotContains(Client().get(reverse('user_page', args=['badge_plain'])), 'developer-label')

    def test_user_list_shows_the_mark(self):
        make_developer('badge_list')
        self.assertContains(Client().get(reverse('user_list')), 'developer-mark')

    def test_data_migration_marks_the_creator(self):
        creator = create_user(username='samat1')
        other = create_user(username='badge_other')
        migration = import_module('judge.migrations.0208_profile_is_developer')
        migration.mark_developer(apps, None)
        self.assertTrue(Profile.objects.get(user=creator).is_developer)
        self.assertFalse(Profile.objects.get(user=other).is_developer)

    def test_only_superuser_sets_the_flag_in_admin(self):
        target = create_user(username='badge_target')
        admin = create_user(username='badge_admin')
        admin.is_staff = admin.is_superuser = True
        admin.save()
        client = Client()
        client.force_login(admin)
        page = client.get(reverse('admin:judge_profile_change', args=[target.profile.pk]))
        self.assertContains(page, 'name="is_developer"')

        staff = create_user(username='badge_staff', user_permissions=('change_profile',))
        staff.is_staff = True
        staff.save()
        client.force_login(staff)
        page = client.get(reverse('admin:judge_profile_change', args=[target.profile.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'name="is_developer"')
