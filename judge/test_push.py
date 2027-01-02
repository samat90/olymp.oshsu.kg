"""Push notifications (judge.utils.webpush, judge.views.push): encryption for the browser, the site's signature,
subscriptions, what a new message or notification sends, the service worker and the settings; the pages that
turn on the scripts."""
import base64
import json
import struct
from datetime import timedelta
from unittest import mock

from cryptography.hazmat.primitives import hashes, hmac
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from judge.models import Notification, PushKey, PushSubscription
from judge.models.tests.util import create_contest, create_contest_participation, create_user
from judge.utils import messages as pm, webpush
from judge.utils.notifications import describe, notify


def _hmac(key, data):
    h = hmac.HMAC(key, hashes.SHA256())
    h.update(data)
    return h.finalize()


class Browser:
    """The browser side of a push subscription: its keys and the decryption (RFC 8291)."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = b'0123456789abcdef'

    @property
    def p256dh(self):
        return webpush.b64u(webpush.public_bytes(self.key))

    @property
    def auth_b64(self):
        return webpush.b64u(self.auth)

    def decrypt(self, body):
        salt, rs, idlen = body[:16], struct.unpack('!I', body[16:20])[0], body[20]
        as_public = body[21:21 + idlen]
        cipher = body[21 + idlen:]
        assert rs == 4096
        shared = self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
        ua_public = webpush.public_bytes(self.key)
        ikm = _hmac(_hmac(self.auth, shared), b'WebPush: info\x00' + ua_public + as_public + b'\x01')[:32]
        prk = _hmac(salt, ikm)
        cek = _hmac(prk, b'Content-Encoding: aes128gcm\x00\x01')[:16]
        nonce = _hmac(prk, b'Content-Encoding: nonce\x00\x01')[:12]
        plain = AESGCM(cek).decrypt(nonce, cipher, None)
        assert plain.endswith(b'\x02')
        return plain[:-1]


class Sent:
    """Stands for the push services: keeps what was posted, answers with `status`."""

    def __init__(self, status=201):
        self.calls = []
        self.status = status

    def __call__(self, url, data=None, headers=None):
        self.calls.append((url, data, headers))
        return mock.Mock(status_code=self.status)


class EncryptionTest(SimpleTestCase):
    def test_browser_reads_what_the_site_encrypts(self):
        browser = Browser()
        text = json.dumps({'title': 'Привет', 'body': 'Как дела?'}, ensure_ascii=False)
        body = webpush.encrypt(text, browser.p256dh, browser.auth_b64)
        self.assertEqual(json.loads(browser.decrypt(body).decode()), {'title': 'Привет', 'body': 'Как дела?'})

    def test_every_push_is_encrypted_anew(self):
        browser = Browser()
        self.assertNotEqual(webpush.encrypt('x', browser.p256dh, browser.auth_b64),
                            webpush.encrypt('x', browser.p256dh, browser.auth_b64))

    def test_too_long_payload_is_refused(self):
        browser = Browser()
        with self.assertRaises(ValueError):
            webpush.encrypt('я' * 3000, browser.p256dh, browser.auth_b64)

    def test_base64url_both_ways(self):
        self.assertEqual(webpush.unb64u(webpush.b64u(b'\xff\xfe\x00abc')), b'\xff\xfe\x00abc')


class VapidTest(TestCase):
    def test_key_is_made_once_and_kept(self):
        self.assertFalse(PushKey.objects.exists())
        first = webpush.public_key()
        self.assertEqual(webpush.public_key(), first)
        self.assertEqual(PushKey.objects.count(), 1)
        self.assertEqual(len(webpush.unb64u(first)), 65)

    def test_header_is_signed_by_the_site_for_the_push_service(self):
        key, pub = webpush.site_key()
        header = webpush.vapid_header('https://fcm.googleapis.com/fcm/send/abc', key, pub, now=1000)
        self.assertTrue(header.startswith('vapid t='))
        token, k = header[len('vapid t='):].split(', k=')
        self.assertEqual(k, pub)
        head, claims, sig = token.split('.')
        data = json.loads(base64.urlsafe_b64decode(claims + '=='))
        self.assertEqual(data['aud'], 'https://fcm.googleapis.com')
        self.assertEqual(data['exp'], 1000 + 12 * 3600)
        self.assertTrue(data['sub'].startswith('https://'))
        raw = webpush.unb64u(sig)
        der = encode_dss_signature(int.from_bytes(raw[:32], 'big'), int.from_bytes(raw[32:], 'big'))
        public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), webpush.unb64u(pub))
        public.verify(der, ('%s.%s' % (head, claims)).encode(), ec.ECDSA(hashes.SHA256()))


@override_settings(OLYMP_PUSH_INLINE=True)
class PushTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ann = create_user(username='push_ann')
        self.bob = create_user(username='push_bob')
        self.browser = Browser()

    def subscribe(self, user, endpoint='https://fcm.googleapis.com/fcm/send/bob1', browser=None):
        browser = browser or self.browser
        self.client.force_login(user)
        return self.client.post(reverse('push_subscribe'), {
            'endpoint': endpoint, 'p256dh': browser.p256dh, 'auth': browser.auth_b64},
            HTTP_USER_AGENT='Mozilla/5.0 (Linux; Android 14)')

    def payloads(self, sent):
        return [json.loads(self.browser.decrypt(data)) for url, data, headers in sent.calls]

    def test_subscribe_keeps_the_browser_once_and_moves_it_to_whoever_signs_in(self):
        self.assertEqual(self.subscribe(self.bob).status_code, 200)
        self.subscribe(self.bob)
        self.assertEqual(PushSubscription.objects.count(), 1)
        row = PushSubscription.objects.get()
        self.assertEqual(row.profile, self.bob.profile)
        self.assertIn('Android', row.user_agent)
        self.subscribe(self.ann)
        self.assertEqual(PushSubscription.objects.get().profile, self.ann.profile)

    def test_bad_subscriptions_and_guests_are_refused(self):
        self.client.force_login(self.bob)
        url = reverse('push_subscribe')
        good = {'endpoint': 'https://push.example/x', 'p256dh': self.browser.p256dh, 'auth': self.browser.auth_b64}
        self.assertEqual(self.client.post(url, dict(good, endpoint='http://push.example/x')).status_code, 400)
        self.assertEqual(self.client.post(url, dict(good, p256dh='short')).status_code, 400)
        self.assertEqual(self.client.post(url, dict(good, auth='')).status_code, 400)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.post(url, good).status_code, 302)
        self.assertFalse(PushSubscription.objects.exists())

    def test_one_person_keeps_the_newest_browsers(self):
        for i in range(webpush.MAX_PER_PROFILE + 2):
            self.subscribe(self.bob, endpoint='https://push.example/%d' % i)
        rows = PushSubscription.objects.filter(profile=self.bob.profile)
        self.assertEqual(rows.count(), webpush.MAX_PER_PROFILE)
        self.assertFalse(rows.filter(endpoint='https://push.example/0').exists())

    def test_unsubscribe_only_own(self):
        self.subscribe(self.bob)
        self.client.force_login(self.ann)
        self.client.post(reverse('push_unsubscribe'), {'endpoint': 'https://fcm.googleapis.com/fcm/send/bob1'})
        self.assertTrue(PushSubscription.objects.exists())
        self.client.force_login(self.bob)
        self.client.post(reverse('push_unsubscribe'), {'endpoint': 'https://fcm.googleapis.com/fcm/send/bob1'})
        self.assertFalse(PushSubscription.objects.exists())

    def test_new_message_reaches_the_recipient_encrypted_with_the_dialog_link(self):
        self.subscribe(self.bob)
        sent = Sent()
        with mock.patch.object(webpush, 'post', sent), self.captureOnCommitCallbacks(execute=True):
            pm.send(self.ann.profile, self.bob.profile, 'Привет, посмотри задачу')
        self.assertEqual(len(sent.calls), 1)
        url, data, headers = sent.calls[0]
        self.assertEqual(url, 'https://fcm.googleapis.com/fcm/send/bob1')
        self.assertEqual(headers['Content-Encoding'], 'aes128gcm')
        self.assertTrue(headers['Authorization'].startswith('vapid t='))
        self.assertEqual(headers['Urgency'], 'high')
        payload = self.payloads(sent)[0]
        self.assertEqual(payload['title'], 'push_ann')
        self.assertEqual(payload['body'], 'Привет, посмотри задачу')
        self.assertEqual(payload['url'], '/messages/push_ann/')
        self.assertEqual(payload['tag'], 'pm-push_ann')
        self.assertEqual(payload['kind'], 'message')
        self.assertFalse(payload['silent'])
        self.assertIsNotNone(PushSubscription.objects.get().last_sent)

    def test_long_message_is_shortened_and_sounds_follow_the_setting(self):
        self.subscribe(self.bob)
        self.bob.profile.notify_sounds = False
        self.bob.profile.save()
        sent = Sent()
        with mock.patch.object(webpush, 'post', sent), self.captureOnCommitCallbacks(execute=True):
            pm.send(self.ann.profile, self.bob.profile, 'слово ' * 100)
        payload = self.payloads(sent)[0]
        self.assertLessEqual(len(payload['body']), 160)
        self.assertTrue(payload['body'].endswith('…'))
        self.assertTrue(payload['silent'])

    def test_sender_and_people_without_browsers_get_nothing(self):
        self.subscribe(self.ann)
        sent = Sent()
        with mock.patch.object(webpush, 'post', sent), self.captureOnCommitCallbacks(execute=True):
            pm.send(self.ann.profile, self.bob.profile, 'привет')
        self.assertEqual(sent.calls, [])

    def test_no_push_while_an_olympiad_closes_the_messages(self):
        self.subscribe(self.bob)
        contest = create_contest(key='pushlive', name='Тур', start_time=timezone.now() - timedelta(hours=1),
                                 end_time=timezone.now() + timedelta(hours=1), is_visible=True)
        create_contest_participation(contest=contest, user=self.bob.profile)
        pm.forget_lock(self.bob.profile.id)
        sent = Sent()
        with mock.patch.object(webpush, 'post', sent), self.captureOnCommitCallbacks(execute=True):
            pm.send(self.ann.profile, self.bob.profile, 'ответ к задаче 3')
        self.assertEqual(sent.calls, [])

    def test_browser_that_left_is_forgotten(self):
        self.subscribe(self.bob)
        with mock.patch.object(webpush, 'post', Sent(status=410)), self.captureOnCommitCallbacks(execute=True):
            pm.send(self.ann.profile, self.bob.profile, 'привет')
        self.assertFalse(PushSubscription.objects.exists())

    def test_failing_push_service_breaks_nothing(self):
        self.subscribe(self.bob)
        with mock.patch.object(webpush, 'post', Sent(status=500)), self.captureOnCommitCallbacks(execute=True):
            message = pm.send(self.ann.profile, self.bob.profile, 'привет')
        self.assertIsNotNone(message.id)
        self.assertTrue(PushSubscription.objects.exists())
        with mock.patch.object(webpush, 'post', side_effect=webpush.requests.ConnectionError('down')), \
                self.captureOnCommitCallbacks(execute=True):
            pm.send(self.ann.profile, self.bob.profile, 'ещё раз')
        self.assertTrue(PushSubscription.objects.exists())

    def test_notification_is_pushed_in_the_language_of_the_browser(self):
        self.client.cookies['django_language'] = 'ky'
        self.subscribe(self.bob)
        self.assertEqual(PushSubscription.objects.get().language, 'ky')
        sent = Sent()
        with mock.patch.object(webpush, 'post', sent), self.captureOnCommitCallbacks(execute=True):
            notify([self.bob.profile], Notification.COURSE, {'what': 'approved', 'course': 'Основы Python'},
                   url='/courses/python/')
        payload = self.payloads(sent)[0]
        row = Notification.objects.get()
        self.assertEqual(payload['kind'], 'notice')
        with translation.override('ky'):
            self.assertEqual(payload['title'], describe(row)['title'])
        with translation.override('en'):
            self.assertNotEqual(payload['title'], describe(row)['title'])
        self.assertIn('Основы Python', payload['body'])
        self.assertEqual(payload['url'], '/notifications/%d/open' % row.id)
        self.assertEqual(payload['tag'], 'nt-%d' % row.id)

    def test_grouped_notification_replaces_the_pushed_one(self):
        self.subscribe(self.bob)
        sent = Sent()
        with mock.patch.object(webpush, 'post', sent):
            for _ in range(2):
                with self.captureOnCommitCallbacks(execute=True):
                    notify([self.bob.profile], Notification.COURSE, {'what': 'request', 'user': 'x', 'course': 'C'},
                           group='course-req-1')
        tags = [p['tag'] for p in self.payloads(sent)]
        self.assertEqual(tags, ['nt-course-req-1', 'nt-course-req-1'])
        self.assertEqual(Notification.objects.count(), 1)

    def test_sounds_setting(self):
        self.client.force_login(self.bob)
        self.assertTrue(self.client.post(reverse('push_sounds'), {'on': '0'}).json()['ok'])
        self.bob.profile.refresh_from_db()
        self.assertFalse(self.bob.profile.notify_sounds)
        self.client.post(reverse('push_sounds'), {'on': '1'})
        self.bob.profile.refresh_from_db()
        self.assertTrue(self.bob.profile.notify_sounds)


class PagesTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='push_page')

    def test_service_worker_is_served_from_the_root(self):
        response = self.client.get('/sw.js')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/javascript'))
        self.assertEqual(response['Service-Worker-Allowed'], '/')
        self.assertEqual(response['Cache-Control'], 'no-cache')
        body = response.content.decode()
        self.assertIn("addEventListener('push'", body)
        self.assertIn("addEventListener('notificationclick'", body)

    def test_signed_in_pages_carry_the_push_script_with_the_site_key(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse('home')).content.decode()
        self.assertIn('window.OLYMP_PUSH', page)
        self.assertIn('push.js', page)
        self.assertIn(webpush.public_key(), page)
        self.assertNotIn('private', page[page.index('window.OLYMP_PUSH'):page.index('push.js')].lower())

    def test_guests_get_no_push_script(self):
        page = self.client.get(reverse('home')).content.decode()
        self.assertNotIn('OLYMP_PUSH', page)
        self.assertIn('turn.js', page)
        self.assertIn('pull.js', page)

    def test_profile_settings_have_push_and_sounds_switches(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse('user_edit_profile')).content.decode()
        self.assertIn('id="push-toggle"', page)
        self.assertIn('id="sound-toggle" checked', page)
        self.user.profile.notify_sounds = False
        self.user.profile.save()
        page = self.client.get(reverse('user_edit_profile')).content.decode()
        self.assertIn('id="sound-toggle">', page)
