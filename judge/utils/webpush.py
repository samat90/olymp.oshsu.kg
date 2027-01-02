"""Push notifications (Web Push): a new private message or notification reaches the phone or the computer even when
the site is closed. Android, Chrome and Edge on computers, Firefox; Safari on iPhone only for the site added to the
home screen.

The message is encrypted for the browser (RFC 8291, aes128gcm) and signed with the site's key (VAPID, RFC 8292).
The key pair is made on the server the first time it is needed (judge.models.PushKey) and never leaves it.
Delivery runs in a thread after the transaction, so sending a message never waits for the push services.
"""
import base64
import json
import logging
import os
import struct
import threading
import time
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives import hashes, hmac, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.utils import timezone, translation

logger = logging.getLogger('judge.webpush')

TTL = 24 * 3600          # a push not delivered in a day is dropped: old news
TIMEOUT = 10
RECORD_SIZE = 4096
MAX_PER_PROFILE = 10     # browsers of one person; the oldest go first


def b64u(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def unb64u(text):
    text = str(text).strip()
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def _hmac(key, data):
    h = hmac.HMAC(key, hashes.SHA256())
    h.update(data)
    return h.finalize()


def public_bytes(key):
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


# ---------- the key of the site ----------

def site_key():
    """(private key, public key as base64url) of the site, made once."""
    from judge.models import PushKey
    row = PushKey.objects.order_by('id').first()
    if row is None:
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode('ascii')
        try:
            with transaction.atomic():
                PushKey.objects.create(private_pem=pem, public_key=b64u(public_bytes(key)))
        except IntegrityError:
            pass
        row = PushKey.objects.order_by('id').first()
    key = serialization.load_pem_private_key(row.private_pem.encode('ascii'), password=None)
    return key, row.public_key


def public_key():
    return site_key()[1]


def subject():
    """Who sends the pushes, for the push services: the address of the site."""
    domain = getattr(settings, 'DMOJ_CANONICAL', '') or ''
    if not domain:
        from django.contrib.sites.models import Site
        domain = Site.objects.get_current().domain
    return 'https://' + domain.split('://')[-1].strip('/')


def vapid_header(endpoint, key, pub, now=None):
    """The Authorization header for one push service (RFC 8292)."""
    parts = urlsplit(endpoint)
    claims = {'aud': '%s://%s' % (parts.scheme, parts.netloc), 'exp': int((now or time.time()) + 12 * 3600),
              'sub': subject()}
    head = b64u(json.dumps({'typ': 'JWT', 'alg': 'ES256'}, separators=(',', ':')).encode())
    body = b64u(json.dumps(claims, separators=(',', ':')).encode())
    signing_input = ('%s.%s' % (head, body)).encode('ascii')
    r, s = decode_dss_signature(key.sign(signing_input, ec.ECDSA(hashes.SHA256())))
    signature = b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))
    return 'vapid t=%s.%s, k=%s' % (signing_input.decode('ascii'), signature, pub)


# ---------- encryption for the browser (RFC 8291) ----------

def encrypt(payload, p256dh, auth, salt=None, server_key=None):
    """The body of a push for the browser with these keys."""
    ua_public = unb64u(p256dh)
    auth_secret = unb64u(auth)
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    server_key = server_key or ec.generate_private_key(ec.SECP256R1())
    as_public = public_bytes(server_key)
    shared = server_key.exchange(ec.ECDH(), ua_key)
    ikm = _hmac(_hmac(auth_secret, shared), b'WebPush: info\x00' + ua_public + as_public + b'\x01')[:32]
    salt = salt or os.urandom(16)
    prk = _hmac(salt, ikm)
    cek = _hmac(prk, b'Content-Encoding: aes128gcm\x00\x01')[:16]
    nonce = _hmac(prk, b'Content-Encoding: nonce\x00\x01')[:12]
    data = payload if isinstance(payload, bytes) else payload.encode('utf-8')
    if len(data) > RECORD_SIZE - 16 - 1 - 86:
        raise ValueError('push payload too long')
    cipher = AESGCM(cek).encrypt(nonce, data + b'\x02', None)
    return salt + struct.pack('!IB', RECORD_SIZE, len(as_public)) + as_public + cipher


# ---------- sending ----------

def post(url, **kwargs):
    return requests.post(url, timeout=TIMEOUT, **kwargs)


def deliver(subscription, payload, key, pub, topic=''):
    """Sends one push. A subscription the browser dropped is deleted. True when the push service took it."""
    body = encrypt(json.dumps(payload, ensure_ascii=False, separators=(',', ':')), subscription.p256dh,
                   subscription.auth)
    headers = {'Authorization': vapid_header(subscription.endpoint, key, pub), 'Content-Encoding': 'aes128gcm',
               'Content-Type': 'application/octet-stream', 'TTL': str(TTL), 'Urgency': 'high'}
    if topic:
        headers['Topic'] = topic[:32]
    try:
        response = post(subscription.endpoint, data=body, headers=headers)
    except requests.RequestException as e:
        logger.info('push to %s failed: %s', urlsplit(subscription.endpoint).netloc, e)
        return False
    if response.status_code in (404, 410):
        subscription.delete()
        return False
    if response.status_code >= 400:
        logger.info('push to %s: HTTP %s', urlsplit(subscription.endpoint).netloc, response.status_code)
        return False
    type(subscription).objects.filter(id=subscription.id).update(last_sent=timezone.now())
    return True


def send_now(profile_ids, make_payload, topic=''):
    """Pushes to every browser of these people. make_payload(subscription) gives the content in the language of
    that browser, or None to skip it."""
    from judge.models import PushSubscription
    rows = list(PushSubscription.objects.filter(profile_id__in=set(profile_ids)))
    if not rows:
        return 0
    key, pub = site_key()
    sent = 0
    for row in rows:
        with translation.override(row.language or settings.LANGUAGE_CODE):
            payload = make_payload(row)
        if payload and deliver(row, payload, key, pub, topic):
            sent += 1
    return sent


def _run(job):
    try:
        job()
    except Exception:  # noqa: BLE001 - a failed push must never break anything else
        logger.exception('push failed')
    finally:
        connection.close()


def launch(job):
    """Runs the pushes after the transaction, in a thread (inline in tests with OLYMP_PUSH_INLINE)."""
    def start():
        if getattr(settings, 'OLYMP_PUSH_INLINE', False):
            try:
                job()
            except Exception:  # noqa: BLE001
                logger.exception('push failed')
        else:
            threading.Thread(target=_run, args=(job,), daemon=True).start()
    transaction.on_commit(start)


def has_subscribers(profile_ids):
    from judge.models import PushSubscription
    return PushSubscription.objects.filter(profile_id__in=set(profile_ids)).exists()


# ---------- what is sent ----------

ICON = '/web-app-manifest-192x192.png'
BADGE = '/favicon-96x96.png'


def message_pushed(message):
    """A new private message: a push to the recipient, unless an olympiad keeps their messages closed."""
    recipient_id = message.recipient_id
    if not has_subscribers([recipient_id]):
        return
    message_id = message.id

    def job():
        from judge.models import PrivateMessage
        from judge.utils.messages import is_locked
        m = PrivateMessage.objects.select_related('sender__user', 'recipient').filter(id=message_id).first()
        if m is None or m.deleted_at is not None or is_locked(m.recipient):
            return
        sender = m.sender.user.username
        text = m.text if len(m.text) <= 160 else m.text[:159].rstrip() + '…'

        def payload(row):
            return {'kind': 'message', 'title': sender, 'body': text, 'url': '/messages/%s/' % sender,
                    'tag': 'pm-%s' % sender, 'icon': ICON, 'badge': BADGE,
                    'silent': not m.recipient.notify_sounds, 'time': int(m.created.timestamp() * 1000)}
        send_now([m.recipient_id], payload, topic='pm%d' % m.sender_id)
    launch(job)


def notifications_pushed(profile_ids, kind, group=''):
    """New or updated notifications of one kind: a push to each recipient with the newest of them."""
    ids = set(profile_ids)
    if not ids or not has_subscribers(ids):
        return

    def job():
        from judge.models import Notification, Profile
        from judge.utils.notifications import describe
        sounds = dict(Profile.objects.filter(id__in=ids).values_list('id', 'notify_sounds'))
        for pid in ids:
            rows = Notification.objects.filter(recipient_id=pid, kind=kind)
            if group:
                rows = rows.filter(group=group)
            row = rows.order_by('-id').first()
            if row is None or row.is_read:
                continue

            def payload(sub, row=row):
                d = describe(row)
                return {'kind': 'notice', 'title': str(d['title']), 'body': str(d['text']),
                        'url': '/notifications/%d/open' % row.id if row.url else '/notifications/',
                        'tag': 'nt-%s' % (row.group or row.id), 'icon': ICON, 'badge': BADGE,
                        'silent': not sounds.get(pid, True), 'time': int(row.created.timestamp() * 1000)}
            send_now([pid], payload)
    launch(job)
