"""Password reset by email, the mail settings page and signing in with Google."""
import json
import os
import shutil
import stat
import tempfile
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from judge.models import Language, Profile
from judge.models.tests.util import create_user
from judge.utils import site_secrets
from judge.utils.mail_backend import SiteEmailBackend

CONSOLE = 'django.core.mail.backends.console.EmailBackend'
LOCMEM = 'django.core.mail.backends.locmem.EmailBackend'


class SecretsMixin:
    """A temporary secrets file: the tests never read or write the real one."""
    fixtures = ['language_small.json']

    def setUp(self):
        cache.clear()
        self.directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directory, True)
        override = override_settings(
            OLYMP_SECRETS_FILE=os.path.join(self.directory, 'site_secrets.json'),
            SOCIAL_AUTH_GOOGLE_OAUTH2_KEY=None, SOCIAL_AUTH_GOOGLE_OAUTH2_SECRET=None,
            OLYMP_PUBLIC_URL='https://olymp.oshsu.kg', SITE_ADMIN_EMAIL='admin@example.com',
            LANGUAGE_CODE='ru',
        )
        override.enable()
        self.addCleanup(override.disable)

    def account(self, username, email, **kwargs):
        user = create_user(username=username, email=email, **kwargs)
        user.set_password('pass-word-1')
        user.save()
        return user


class PasswordResetTest(SecretsMixin, TestCase):
    def ask(self, email, **extra):
        return self.client.post(reverse('password_reset'), {'email': email}, **extra)

    def test_login_page_links_to_the_reset_page(self):
        self.assertContains(self.client.get(reverse('auth_login')), 'href="%s"' % reverse('password_reset'))

    def test_letter_has_the_username_and_a_public_https_link(self):
        self.account('student1', 'student1@example.com')
        response = self.ask('Student1@Example.com', HTTP_HOST='evil.example')
        self.assertRedirects(response, reverse('password_reset_done'), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        letter = mail.outbox[0]
        self.assertEqual(letter.to, ['student1@example.com'])
        self.assertIn('student1', letter.body)
        self.assertIn('https://olymp.oshsu.kg/accounts/password/reset/confirm/', letter.body)
        self.assertNotIn('evil.example', letter.body + letter.alternatives[0][0])
        self.assertNotIn('\n', letter.subject)

    def test_link_sets_a_new_password_and_the_username_stays(self):
        self.account('student2', 'student2@example.com')
        self.ask('student2@example.com')
        link = next(line for line in mail.outbox[0].body.splitlines() if '/password/reset/confirm/' in line)
        page = self.client.get(urlsplit(link.strip()).path, follow=True)
        self.client.post(page.redirect_chain[-1][0], {'new_password1': 'next-pass-77', 'new_password2': 'next-pass-77'})
        self.assertTrue(self.client.login(username='student2', password='next-pass-77'))

    def test_one_address_gets_three_letters_an_hour_and_the_answer_stays_the_same(self):
        self.account('student3', 'student3@example.com')
        for _ in range(5):
            response = self.ask('student3@example.com')
            self.assertRedirects(response, reverse('password_reset_done'), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 3)

    def test_one_visitor_is_stopped_after_ten_requests(self):
        for i in range(10):
            self.ask('nobody%d@example.com' % i)
        self.assertEqual(self.ask('nobody@example.com').status_code, 429)

    def test_unknown_address_gets_nothing(self):
        self.assertEqual(self.ask('who@example.com').status_code, 302)
        self.assertEqual(mail.outbox, [])

    @override_settings(EMAIL_BACKEND=CONSOLE)
    def test_without_a_mail_server_the_page_says_so(self):
        self.account('student4', 'student4@example.com')
        for response in (self.client.get(reverse('password_reset')), self.ask('student4@example.com')):
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'пока не настроено')
            self.assertNotContains(response, 'name="email"')


class MailBackendTest(SecretsMixin, TestCase):
    @override_settings(OLYMP_FALLBACK_EMAIL_BACKEND=LOCMEM)
    def test_without_the_file_the_old_backend_is_used(self):
        mail.outbox = []
        SiteEmailBackend().send_messages([mail.EmailMessage('s', 'b', 'a@example.com', ['b@example.com'])])
        self.assertEqual(len(mail.outbox), 1)

    def test_saved_server_is_used_with_its_own_sender(self):
        site_secrets.save({'email_host': 'mail.example.com', 'email_security': 'ssl', 'email_user': 'box@example.com',
                           'email_password': 'hidden-1'})
        message = mail.EmailMessage('s', 'b', 'other@example.com', ['to@example.com'])
        with patch('django.core.mail.backends.smtp.EmailBackend.send_messages', return_value=1) as send, \
                patch('judge.utils.mail_backend.get_connection', wraps=mail.get_connection) as connection:
            SiteEmailBackend().send_messages([message])
        send.assert_called_once()
        options = connection.call_args.kwargs
        self.assertEqual((options['host'], options['port'], options['use_ssl']), ('mail.example.com', 465, True))
        self.assertTrue(message.from_email.endswith('<box@example.com>'))
        self.assertEqual(message.reply_to, ['admin@example.com'])

    def test_file_is_private(self):
        site_secrets.save({'email_host': 'mail.example.com'})
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(os.stat(site_secrets.path()).st_mode), 0o600)


class IntegrationsPageTest(SecretsMixin, TestCase):
    def setUp(self):
        super().setUp()
        # The page is for the developers only (judge/utils/roles.py).
        self.account('samat1', 'boss@example.com', is_superuser=True, is_staff=True)
        self.url = reverse('admin_integrations')

    def save_mail(self, **data):
        values = {'action': 'mail', 'email_host': 'mail.example.com', 'email_security': 'ssl',
                  'email_user': 'box@example.com', 'email_password': 'hidden-secret-77'}
        values.update(data)
        return self.client.post(self.url, values)

    def test_only_a_developer(self):
        self.account('staffer', 'staffer@example.com', is_staff=True, is_superuser=True)
        self.client.login(username='staffer', password='pass-word-1')
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.save_mail().status_code, 403)
        self.assertEqual(site_secrets.load(), {})
        self.client.logout()
        self.assertEqual(self.save_mail().status_code, 302)
        self.assertEqual(site_secrets.load(), {})

    def test_secrets_are_saved_and_never_shown(self):
        self.client.login(username='samat1', password='pass-word-1')
        self.assertEqual(self.save_mail().status_code, 302)
        self.client.post(self.url, {'action': 'google', 'google_client_id': 'id-1',
                                    'google_client_secret': 'google-hidden-88'})
        page = self.client.get(self.url)
        self.assertNotContains(page, 'hidden-secret-77')
        self.assertNotContains(page, 'google-hidden-88')
        # An empty field keeps what was saved; the check box removes it.
        self.save_mail(email_password='')
        with open(site_secrets.path(), encoding='utf-8') as f:
            self.assertEqual(json.load(f)['email_password'], 'hidden-secret-77')
        self.save_mail(email_password='', forget_email_password='1')
        self.assertNotIn('email_password', site_secrets.load())
        self.assertEqual(site_secrets.load()['google_client_secret'], 'google-hidden-88')

    def test_password_needs_encryption(self):
        self.client.login(username='samat1', password='pass-word-1')
        self.assertEqual(self.save_mail(email_security='none').status_code, 200)
        self.assertEqual(site_secrets.load(), {})

    def test_test_letter_reports_the_error(self):
        self.client.login(username='samat1', password='pass-word-1')
        with patch('django.core.mail.EmailMessage.send', side_effect=OSError('connection refused')):
            page = self.client.post(self.url, {'action': 'test', 'recipient': 'boss@example.com'}, follow=True)
        self.assertContains(page, 'connection refused')


class GoogleSignInTest(SecretsMixin, TestCase):
    def enable(self):
        site_secrets.save({'google_client_id': 'client-1', 'google_client_secret': 'secret-1'})

    def sign_in(self, email='new@example.com', verified=True, sub='1001', **extra):
        begin = self.client.get('/login/google-oauth2/', **extra)
        query = parse_qs(urlsplit(begin['Location']).query)
        profile = {'sub': sub, 'email': email, 'email_verified': verified, 'name': 'New Person',
                   'given_name': 'New', 'family_name': 'Person'}
        with patch('judge.social_auth.GoogleOAuth2.request_access_token', return_value={'access_token': 't'}), \
                patch('judge.social_auth.GoogleOAuth2.user_data', return_value=profile):
            return query, self.client.get('/complete/google-oauth2/', {'state': query['state'][0], 'code': 'c'})

    def finish(self, response, username):
        """Answers the "choose a username" page."""
        self.assertContains(response, 'name="username"')
        with patch('judge.social_auth.GoogleOAuth2.request_access_token', return_value={'access_token': 't'}):
            return self.client.post('/complete/google-oauth2/', {'username': username})

    def signed_in_as(self):
        user_id = self.client.session.get('_auth_user_id')
        return User.objects.get(id=user_id).username if user_id else None

    def test_button_only_with_keys(self):
        self.assertNotContains(self.client.get(reverse('auth_login')), 'google-button"')
        self.enable()
        self.assertContains(self.client.get(reverse('auth_login')), 'class="google-button"')

    def test_redirect_address_is_https_on_the_public_domain(self):
        self.enable()
        with override_settings(ALLOWED_HOSTS=['*']):
            query, _ = self.sign_in(HTTP_HOST='olymp.oshsu.kg')
        self.assertEqual(query['redirect_uri'], ['https://olymp.oshsu.kg/complete/google-oauth2/'])
        self.assertEqual(query['client_id'], ['client-1'])

    def test_new_person_chooses_a_username(self):
        self.enable()
        _, response = self.sign_in()
        self.finish(response, 'newperson')
        self.assertEqual(self.signed_in_as(), 'newperson')
        user = User.objects.get(username='newperson')
        self.assertTrue(Profile.objects.filter(user=user, language=Language.get_default_language()).exists())
        # The next time Google leads to the same account at once.
        self.client.logout()
        self.sign_in()
        self.assertEqual(self.signed_in_as(), 'newperson')

    def test_taken_username_is_refused_whatever_the_case(self):
        self.enable()
        self.account('Taken', 'other@example.com')
        _, response = self.sign_in()
        self.assertContains(self.finish(response, 'taken'), 'name="username"')
        self.assertIsNone(self.signed_in_as())

    def test_an_existing_email_is_not_linked_by_itself(self):
        self.enable()
        owner = self.account('owner', 'Owner@Example.com')
        _, response = self.sign_in(email='owner@example.com')
        self.assertIn('/social/error/', response['Location'])
        self.assertIsNone(self.signed_in_as())
        self.assertEqual(User.objects.count(), 1)
        self.assertFalse(owner.social_auth.exists())

    def test_signed_in_user_connects_google_and_keeps_the_password(self):
        self.enable()
        owner = self.account('owner2', 'owner2@example.com')
        self.client.login(username='owner2', password='pass-word-1')
        self.assertContains(self.client.get(reverse('user_edit_profile')), '/login/google-oauth2/')
        self.sign_in(email='owner2@example.com', sub='2002')
        self.assertTrue(owner.social_auth.filter(provider='google-oauth2', uid='2002').exists())
        self.client.logout()
        self.sign_in(email='owner2@example.com', sub='2002')
        self.assertEqual(self.signed_in_as(), 'owner2')
        owner.refresh_from_db()
        self.assertEqual(owner.email, 'owner2@example.com')
        self.client.logout()
        self.assertTrue(self.client.login(username='owner2', password='pass-word-1'))

    def test_unverified_email_is_refused(self):
        self.enable()
        _, response = self.sign_in(verified=False)
        self.assertIn('/social/error/', response['Location'])
        self.assertEqual(User.objects.count(), 0)

    @override_settings(REGISTRATION_OPEN=False)
    def test_closed_registration_creates_nobody(self):
        self.enable()
        _, response = self.sign_in()
        self.assertIn('/social/error/', response['Location'])
        self.assertEqual(User.objects.count(), 0)
