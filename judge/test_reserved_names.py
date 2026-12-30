from django.conf import settings
from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from judge.models import ActivityLog, Language
from judge.models.quiz import GameSession
from judge.models.tests.util import create_user
from judge.social_auth import UsernameForm
from judge.test_quiz import make_quiz
from judge.utils import activity, captcha
from judge.utils.reserved_names import is_reserved
from judge.views.generate_users import GenerateUsersForm
from judge.views.register import CustomRegistrationForm

TAKEN = User._meta.get_field('username').error_messages['unique']


class ReservedNameTests(TestCase):
    def test_service_words_at_the_start(self):
        for name in ('admin', 'Admin', 'ADMIN_2', 'admin2027', 'a.d.m.i.n', 'a-dmin_x', 'аdmin', 'админ', 'Админка',
                     'adm1n', '4dmin', 'adrnin', 'admln', 'r00t', 'root', 'root_user', 'superuser', 'super_admin',
                     'superadmin1', 'sys_admin', 'SysAdmin', 'system', 'moderator', 'модератор', 'support24',
                     'staff', 'owner_x', 'webmaster', 'administrator', 'администратор', '_admin', '12admin',
                     'helpdesk', 'noreply', 'developer1', 'official_page'):
            self.assertTrue(is_reserved(name), name)

    def test_ordinary_names(self):
        for name in ('aidana', 'Адина', 'radik_x', 'admiral', 'rustam', 'Рустам', 'superman', 'sudoku_fan',
                     'aizhan07', 'bakyt_k12', 'Эрмек', 'myadmin', 'the_root', 'rooney', 'sardor', 'stafeev',
                     'modern_kid', '', None):
            self.assertFalse(is_reserved(name), name)

    def test_developers_keep_their_names(self):
        for name in settings.OLYMP_DEVELOPERS:
            self.assertFalse(is_reserved(name))


@override_settings(SECURE_SSL_REDIRECT=False, REGISTRATION_OPEN=True)
class ReservedSignupTests(TestCase):
    def registration(self, username):
        return CustomRegistrationForm(data={
            'username': username, 'password1': 'Strong-registration-482!', 'password2': 'Strong-registration-482!',
            'timezone': settings.DEFAULT_USER_TIME_ZONE, 'language': Language.get_default_language().pk,
            'captcha': captcha.answer(captcha.issue())})

    def test_registration_says_the_name_is_taken(self):
        form = self.registration('Admin_7')
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors['username'], [TAKEN])
        self.assertTrue(self.registration('aidana_7').is_valid())

    def test_registration_page_has_no_new_words(self):
        page = self.client.get(reverse('registration_register')).content.decode()
        for word in ('admin', 'root', 'superuser'):
            self.assertNotIn(word, page.lower().replace('/' + settings.ADMIN_URL_PREFIX, ''))

    def test_registration_post_creates_nothing(self):
        data = {'username': 'r00t', 'password1': 'Strong-registration-482!', 'password2': 'Strong-registration-482!',
                'timezone': settings.DEFAULT_USER_TIME_ZONE, 'language': Language.get_default_language().pk,
                'captcha': captcha.answer(captcha.issue())}
        self.client.post(reverse('registration_register'), data)
        self.assertFalse(User.objects.filter(username='r00t').exists())

    def test_google_sign_up_name(self):
        self.assertFalse(UsernameForm(data={'username': 'superadmin'}).is_valid())
        self.assertTrue(UsernameForm(data={'username': 'aidana'}).is_valid())

    def test_generated_accounts(self):
        form = GenerateUsersForm(data={'count': 2, 'prefix': 'admin', 'password_length': 8, 'start_number': 1},
                                 user=create_user(username='gen_teacher', is_staff=True))
        self.assertFalse(form.is_valid())
        self.assertIn('prefix', form.errors)


class SiteRequestGuardTests(TestCase):
    """On the site only a developer takes a service name or gives admin rights (judge/signals.py)."""

    def acting(self, user):
        request = RequestFactory().get('/')
        request.user = user
        token = activity._request.set(request)
        self.addCleanup(activity._request.reset, token)

    def test_ordinary_request(self):
        self.acting(create_user(username='plain_teacher', is_staff=True))
        with self.assertRaises(PermissionDenied):
            User.objects.create_user('support_team')
        target = create_user(username='plain_student')
        target.username = 'root_2'
        with self.assertRaises(PermissionDenied):
            target.save()
        target.refresh_from_db()
        target.is_superuser = True
        with self.assertRaises(PermissionDenied):
            target.save()
        target.refresh_from_db()
        target.is_staff = True
        with self.assertRaises(PermissionDenied):
            target.save()
        target.refresh_from_db()
        target.first_name = 'Name'
        target.save()

    def test_developer_request(self):
        self.acting(create_user(username='owner1', is_staff=True, is_superuser=True))
        target = create_user(username='plain_student2')
        target.is_staff = True
        target.save()
        self.assertTrue(User.objects.get(pk=target.pk).is_staff)

    def test_server_commands(self):
        User.objects.create_user('system_check')
        self.assertTrue(User.objects.filter(username='system_check').exists())


@override_settings(SECURE_SSL_REDIRECT=False)
class AdminAccessTests(TestCase):
    def setUp(self):
        self.owner = create_user(username='owner1', is_staff=True, is_superuser=True)
        self.staff = create_user(username='limited_staff', is_staff=True)
        self.index = '/%s/' % settings.ADMIN_URL_PREFIX

    def test_entry_is_logged_once_a_session(self):
        self.client.force_login(self.staff)
        self.client.get(self.index)
        self.client.get(self.index)
        self.client.get('/')
        rows = ActivityLog.objects.filter(username='limited_staff', action=ActivityLog.ADMIN)
        self.assertEqual(rows.count(), 1)

    def test_ordinary_user_is_not_logged(self):
        self.client.force_login(create_user(username='plain_visitor'))
        self.client.get(self.index)
        self.assertFalse(ActivityLog.objects.filter(action=ActivityLog.ADMIN).exists())

    def test_admin_add_form_refuses_service_names(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('admin:auth_user_add'), {
            'username': 'Moderator_1', 'password1': 'Strong-admin-482!x', 'password2': 'Strong-admin-482!x',
            'usable_password': 'true'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='Moderator_1').exists())

    def test_developer_deletes_an_account_with_admin_history(self):
        target = create_user(username='old_helper', is_staff=True, is_superuser=True)
        LogEntry.objects.create(user=target, content_type=ContentType.objects.get_for_model(User),
                                object_id=str(target.pk), object_repr='x', action_flag=ADDITION)
        self.client.force_login(self.owner)
        url = reverse('admin:auth_user_delete', args=[target.pk])
        self.client.post(url, {'post': 'yes'})
        self.assertFalse(User.objects.filter(pk=target.pk).exists())

    def test_quiz_goes_to_another_author_with_its_games(self):
        old = create_user(username='quiz_maker')
        quiz = make_quiz(old)
        game = GameSession.objects.create(quiz=quiz, host=old.profile, pin='123456')
        self.client.force_login(self.owner)
        url = reverse('admin:judge_quiz_change', args=[quiz.pk])
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        form = page.context['adminform'].form
        data = {name: form[name].value() for name in form.fields}
        data = {k: ('' if v is None else v) for k, v in data.items() if not isinstance(v, bool) or v}
        data['author'] = self.owner.profile.pk
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, 'context', None) and
                         response.context['adminform'].form.errors)
        quiz.refresh_from_db()
        game.refresh_from_db()
        self.assertEqual(quiz.author_id, self.owner.profile.pk)
        self.assertEqual(game.host_id, self.owner.profile.pk)

    def test_only_developers_move_quizzes(self):
        quiz = make_quiz(create_user(username='quiz_maker2'))
        request = RequestFactory().get('/')
        request.user = self.staff
        from django.contrib.admin.sites import site
        from judge.models import Quiz
        self.assertIn('author', site._registry[Quiz].get_readonly_fields(request, quiz))
