"""Holes closed in the security review of December 2026."""
import json

import pyotp
from django.contrib.admin.sites import site
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from judge.jinja2.gravatar import gravatar
from judge.jinja2.markdown import markdown
from judge.models import Course, Organization, Problem, Ticket
from judge.models.tests.util import create_problem, create_user
from judge.test_courses import CourseBase, make_course
from judge.utils import login_guard
from judge.utils.strings import script_json

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'security-tests'}}


class MarkdownLinkTests(TestCase):
    def test_script_links_are_plain_text(self):
        for link in ('javascript:alert(1)', 'JavaScript:alert(1)', 'vbscript:msgbox(1)', 'data:text/html,x'):
            for style in ('comment', 'default', 'self-description', 'ticket'):
                html = str(markdown('<%s>' % link, style))
                self.assertNotIn('<a', html, (style, html))

    def test_ordinary_links_still_work(self):
        html = str(markdown('<https://olymp.oshsu.kg/problems/>', 'comment'))
        self.assertIn('<a href="https://olymp.oshsu.kg/problems/"', html)
        self.assertIn('mailto:a@b.kg', str(markdown('<a@b.kg>', 'comment')))


class ScriptJsonTests(TestCase):
    def test_cannot_end_the_script(self):
        text = str(script_json({'name': '</script><script>alert(1)</script>', 'x': '<!-- & -->'}))
        for char in '<>&':
            self.assertNotIn(char, text)
        self.assertEqual(json.loads(text)['name'], '</script><script>alert(1)</script>')


class EmailLeakTests(TestCase):
    def test_user_search_shows_no_email(self):
        create_user(username='mail_owner', email='secret.person@example.org')
        data = self.client.get(reverse('user_search_select2_ajax'), {'term': 'mail_owner'}).content.decode()
        self.assertIn('mail_owner', data)
        self.assertNotIn('secret.person', data)
        self.assertNotIn('example.org', data)

    def test_a_bare_address_becomes_a_hash(self):
        self.assertNotIn('example.org', gravatar('Someone@Example.org'))
        self.assertEqual(gravatar('someone@example.org'), gravatar(' Someone@Example.org '))


class ClosedSchoolTests(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        self.user = create_user(username='closed_school_pupil')
        self.client.force_login(self.user)
        self.closed = Organization.objects.create(name='Закрытая школа', slug='closed-school', short_name='ЗШ',
                                                  about='x', kind='school', is_open=False)

    def test_profile_page_cannot_join_a_closed_school(self):
        profile = self.user.profile
        self.client.post(reverse('user_edit_profile'), {
            'timezone': profile.timezone, 'language': profile.language_id, 'ace_theme': 'auto', 'site_theme': 'auto',
            'about': '', 'user_script': '', 'math_engine': 'auto', 'school_ui': 'True', 'school': self.closed.pk})
        self.assertFalse(profile.organizations.filter(pk=self.closed.pk).exists())

    def test_closed_school_is_not_offered(self):
        from judge.utils.institution_search import search_institutions
        self.assertNotIn(self.closed, search_institutions('Закрытая школа'))


class UserAdminTests(TestCase):
    def setUp(self):
        self.staff = create_user(username='admin_helper', is_staff=True)
        self.root = create_user(username='admin_root', is_staff=True, is_superuser=True)
        self.request = RequestFactory().get('/')
        self.admin = site._registry[User]

    def test_staff_cannot_raise_rights(self):
        self.request.user = self.staff
        fields = self.admin.get_readonly_fields(self.request, self.staff)
        for name in ('is_superuser', 'is_staff', 'groups', 'user_permissions'):
            self.assertIn(name, fields)
        self.request.user = self.root
        self.assertIn('is_superuser', self.admin.get_readonly_fields(self.request, self.staff))
        self.request.user = create_user(username='owner1', is_staff=True, is_superuser=True)
        self.assertNotIn('is_superuser', self.admin.get_readonly_fields(self.request, self.staff))

    def test_staff_cannot_change_a_superuser(self):
        self.request.user = self.staff
        self.assertFalse(self.admin.has_change_permission(self.request, self.root))
        self.assertFalse(self.admin.has_delete_permission(self.request, self.root))


class TicketNotesTests(TestCase):
    def test_the_author_does_not_see_the_notes(self):
        author = create_user(username='ticket_author')
        problem = create_problem(code='ticketnotes', name='Notes')
        ticket = Ticket.objects.create(title='t', user=author.profile, notes='internal',
                                       content_type=ContentType.objects.get_for_model(Problem), object_id=problem.id)
        self.client.force_login(author)
        self.assertEqual(self.client.get(reverse('ticket_notes', args=[ticket.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse('ticket_notes', args=[ticket.id]), {'notes': 'x'}).status_code,
                         403)
        ticket.refresh_from_db()
        self.assertEqual(ticket.notes, 'internal')
        helper = create_user(username='ticket_helper')
        ticket.assignees.add(helper.profile)
        self.client.force_login(helper)
        self.assertEqual(self.client.get(reverse('ticket_notes', args=[ticket.id])).status_code, 200)


@override_settings(CACHES=LOCMEM)
class MessageNameTests(TestCase):
    def test_private_name_is_not_shown(self):
        cache.clear()
        viewer = create_user(username='pm_viewer')
        other = create_user(username='pm_other', first_name='Тайна', last_name='Скрытова')
        self.client.force_login(viewer)
        page = self.client.get(reverse('message_dialog', args=['pm_other'])).content.decode()
        self.assertNotIn('Скрытова', page)
        other.profile.privacy = {'name': True}
        other.profile.save()
        page = self.client.get(reverse('message_dialog', args=['pm_other'])).content.decode()
        self.assertIn('Скрытова', page)


class CourseCopyTests(CourseBase):
    def test_coauthor_without_teacher_rights_cannot_copy(self):
        course = make_course(self.teacher)
        course.coauthors.add(self.student.profile)
        response = self.login(self.student).post(reverse('course_copy', args=[course.key]))
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Course.objects.filter(author=self.student.profile).exists())


@override_settings(CACHES=LOCMEM)
class LoginLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='login_target')
        self.user.set_password('Right-password-731')
        self.user.save()

    def login(self, password):
        return self.client.post(reverse('auth_login'), {'username': 'login_target', 'password': password})

    def test_wrong_passwords_lock_for_a_while(self):
        for _ in range(login_guard.LOGIN_PER_USER_AND_ADDRESS):
            self.assertEqual(self.login('wrong').status_code, 200)
        response = self.login('Right-password-731')
        self.assertEqual(response.status_code, 200)
        self.assertIn('too_many_attempts', [e.code for e in response.context['form'].non_field_errors().data])
        cache.clear()
        self.assertEqual(self.login('Right-password-731').status_code, 302)

    def test_a_good_login_resets_the_count(self):
        for _ in range(login_guard.LOGIN_PER_USER_AND_ADDRESS - 1):
            self.login('wrong')
        self.assertEqual(self.login('Right-password-731').status_code, 302)
        self.client.logout()
        for _ in range(login_guard.LOGIN_PER_USER_AND_ADDRESS - 1):
            self.login('wrong')
        self.assertEqual(self.login('Right-password-731').status_code, 302)

    def test_second_step_codes_are_limited(self):
        profile = self.user.profile
        profile.totp_key = pyotp.random_base32(length=32)
        profile.is_totp_enabled = True
        profile.save()
        self.client.force_login(self.user)
        for _ in range(login_guard.SECOND_STEP_PER_USER):
            response = self.client.post(reverse('login_2fa'), {'totp_or_scratch_code': '000000'})
            self.assertEqual(response.status_code, 200)
        code = pyotp.TOTP(profile.totp_key).now()
        response = self.client.post(reverse('login_2fa'), {'totp_or_scratch_code': code})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.client.session.get('2fa_passed'))


class PreviewTests(TestCase):
    def test_page_preview_is_for_staff(self):
        self.client.force_login(create_user(username='preview_user'))
        self.assertEqual(self.client.post(reverse('flatpage_preview'), {'content': '<b>x</b>'}).status_code, 403)
        self.client.force_login(create_user(username='preview_staff', is_staff=True))
        self.assertEqual(self.client.post(reverse('flatpage_preview'), {'content': '<b>x</b>'}).status_code, 200)
