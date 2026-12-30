import re
import time
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core import signing
from django.test import TestCase, override_settings
from django.urls import reverse

from judge.models import Language
from judge.utils import captcha

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'captcha-tests'}}


@override_settings(SECURE_SSL_REDIRECT=False, REGISTRATION_OPEN=True, CACHES=LOCMEM,
                   OLYMP_CAPTCHA_BITS=8, OLYMP_CAPTCHA_MIN_AGE=0)
class CaptchaTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.data = {
            'username': 'captcha_user', 'password1': 'Strong-registration-482!',
            'password2': 'Strong-registration-482!', 'timezone': settings.DEFAULT_USER_TIME_ZONE,
            'language': Language.get_default_language().pk,
        }

    def register(self, **extra):
        return self.client.post(reverse('registration_register'), dict(self.data, **extra))

    def test_page_has_the_box_and_a_task(self):
        page = self.client.get(reverse('registration_register')).content.decode()
        self.assertIn('class="captcha-box', page)
        self.assertIn('captcha.js', page)
        task = re.search(r'data-challenge="([^"]+)"', page)[1]
        self.assertIsNotNone(captcha.check(captcha.answer(task)))

    def test_without_the_tick_no_account(self):
        response = self.register()
        self.assertEqual(response.status_code, 200)
        self.assertIn('captcha', response.context['form'].errors)
        self.assertFalse(User.objects.filter(username='captcha_user').exists())

    def test_with_the_tick_the_account_is_made(self):
        response = self.register(captcha=captcha.answer(captcha.issue()))
        self.assertRedirects(response, reverse('auth_login'))
        self.assertTrue(User.objects.filter(username='captcha_user').exists())

    def test_a_solved_task_counts_once(self):
        value = captcha.answer(captcha.issue())
        self.assertEqual(self.register(captcha=value).status_code, 302)
        self.data['username'] = 'captcha_user_2'
        response = self.register(captcha=value)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='captcha_user_2').exists())

    def test_a_typo_elsewhere_keeps_the_tick(self):
        value = captcha.answer(captcha.issue())
        response = self.register(captcha=value, password2='other')
        self.assertNotIn('captcha', response.context['form'].errors)
        self.assertContains(response, 'value="%s"' % value)
        self.assertEqual(self.register(captcha=value).status_code, 302)

    def test_wrong_number_forged_task_and_garbage(self):
        task = captcha.issue()
        good = captcha.answer(task)
        nonce = int(good.rpartition('|')[2])
        wrong = next(n for n in range(nonce + 1, nonce + 10 ** 6) if not captcha.solved(
            signing.loads(task, salt=captcha.SIGN_SALT)[0], n, 8))
        forged = signing.dumps(['abcd', 8, int(time.time())], salt='other')
        for value in ('%s|%d' % (task, wrong), captcha.answer(task).replace(task, forged), 'x', '|', task + '|',
                      task + '|-1', task + '|1e5'):
            self.assertIsNone(captcha.check(value), value)

    def test_an_easier_task_is_refused(self):
        easy = signing.dumps(['abcd', 1, int(time.time())], salt=captcha.SIGN_SALT)
        self.assertIsNone(captcha.check(captcha.answer(easy)))

    def test_an_old_task_is_refused(self):
        task = captcha.issue()
        later = time.time() + captcha.MAX_AGE + 5
        with patch('django.core.signing.time.time', return_value=later), \
                patch('judge.utils.captcha.time.time', return_value=later):
            self.assertIsNone(captcha.check(captcha.answer(task)))

    @override_settings(OLYMP_CAPTCHA_MIN_AGE=3)
    def test_a_form_sent_back_at_once_is_refused(self):
        task = captcha.issue()
        self.assertIsNone(captcha.check(captcha.answer(task)))
        with patch('judge.utils.captcha.time.time', return_value=time.time() + 4):
            self.assertIsNotNone(captcha.check(captcha.answer(task)))

    def test_hidden_field_filled_means_a_robot(self):
        response = self.register(captcha=captcha.answer(captcha.issue()), homepage='http://spam.example')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='captcha_user').exists())

    def test_default_strength_on_the_server(self):
        with self.settings():
            del settings.OLYMP_CAPTCHA_BITS
            self.assertEqual(captcha.bits(), 16)
