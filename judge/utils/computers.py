"""«Олимп Класс»: rules and the short-lived state of pupils' computers (klass/PROTOCOL.md).

What must last (computers, groups, commands, the log) is in the database. What lives seconds (who is watching, who is
online, small screenshots, the tiles of a live screen, input waiting for the computer) is in the cache: Redis on the
server, so every gunicorn process sees the same.
"""
import hashlib
import logging
import os
import re
import secrets
import struct
import time

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from judge.models import Computer, PcAction, PcAppToken, PcCode, PcCommand, PcFile, PcGroup
from judge.utils import roles

RIGHT = 'computers'
IDLE_INTERVAL = 15      # seconds between polls while nobody watches
WATCHED_INTERVAL = 2    # while the teacher's page is open
THUMB_INTERVAL = 3
WATCH_SECONDS = 30      # the page says it is open every 10 s
ONLINE_SECONDS = 45     # a computer silent longer than this is shown as off
LIVE_SECONDS = 20       # a live session ends when the viewer stops asking for frames
LIVE_FPS = 5
SEEN_WRITE_SECONDS = 60
MAX_THUMB = 64 * 1024
MAX_FRAME = 4 * 1024 * 1024
MAX_FILE = 50 * 1024 * 1024
MAX_TEXT = 2000
MAX_COMPUTERS = 300
MAX_EVENTS = 500
PAIR_TRIES_PER_MINUTE = 5
PAIR_FAILS_BEFORE_PAUSE = 20
PAIR_PAUSE_SECONDS = 3600
DOWNLOAD_URL = 'https://github.com/samat90/olymp.oshsu.kg/releases/latest/download/OlympKlass.exe'
TILE_HEADER = struct.Struct('<HHHHI')
MAX_ROOMS = 100                     # groups of one teacher
MAX_SHARES = 30                     # teachers one group is shared with
MAX_PENDING = 50                    # commands waiting for one computer; older ones are dropped
FILE_DAYS = 7                       # files sent to computers, and commands nobody picked up
ACTION_DAYS = 90                    # the action log
FILES_QUOTA = 500 * 1024 * 1024     # files of one teacher kept at a time
RELEASE_API = 'https://api.github.com/repos/samat90/olymp.oshsu.kg/releases/latest'
RELEASE_SECONDS = 600               # the latest release is asked of GitHub at most every 10 minutes
UPDATE_GROUPS = 4                   # computers take an update in turns, a group per 2 minutes,
UPDATE_WINDOW = 120                 # so a class does not download it all at once
AUTO_UPDATE_SINCE = (1, 0, 2)       # the first program (1.0.0) cannot update itself: it is reinstalled by hand
UPDATE_ERROR_SECONDS = 2 * 86400
APP_LOGIN_SECONDS = 600             # the code of «Разрешить вход в программу» lives 10 minutes
APP_LOGIN_PER_MINUTE = 10           # new codes from one address
APP_CODE_LETTERS = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'   # no 0/O, 1/I
APP_TOKEN_DAYS = 180                # a key of the teacher's program unused this long is removed
APP_TOUCH_SECONDS = 3600            # last_used is written at most once an hour
RTC_OFFER_SECONDS = 30              # an offer the computer did not take is gone
RTC_ANSWER_SECONDS = 60
RTC_MAX_SDP = 16 * 1024
RTC_MAX_OFFERS = 4                  # waiting offers for one computer

logger = logging.getLogger('judge.computers')


def can_manage(profile, user):
    """«Мои компьютеры»: teachers with the right, and the developers of the site."""
    return roles.is_developer(user) or (profile is not None and profile.has_teacher_right(RIGHT) and not profile.mute)


def can_control(computer, user):
    """The owner and the teachers the owner shared its group with, while they keep the right; a developer always.
    They lock, send, watch and control it; only the owner renames, moves or removes it (can_own)."""
    if roles.is_developer(user):
        return True
    profile = getattr(user, 'profile', None)
    if profile is None or not can_manage(profile, user):
        return False
    if computer.owner_id == profile.id:
        return True
    return bool(computer.group_id) and PcGroup.objects.filter(id=computer.group_id, shared_with=profile).exists()


def can_own(computer, user):
    profile = getattr(user, 'profile', None)
    return roles.is_developer(user) or (profile is not None and computer.owner_id == profile.id)


def shared_groups(profile):
    """Groups of other teachers that `profile` may use."""
    return PcGroup.objects.filter(shared_with=profile).exclude(owner=profile).select_related('owner__user')


def live_viewers(computers):
    """Who has the screen of each computer open now: {id: name}."""
    keys = {'pc:live:%d' % c.id: c.id for c in computers}
    now = time.time()
    return {keys[k]: v.get('by', '') for k, v in cache.get_many(list(keys)).items() if v and v['until'] > now}


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_token():
    return secrets.token_urlsafe(32)


def owner_label(profile):
    return profile.display_name


def code_for(profile):
    """The teacher's code, made the first time it is asked for."""
    record = PcCode.objects.filter(owner=profile).first()
    return record.code if record else new_code(profile)


def new_code(profile):
    for _attempt in range(20):
        code = '%06d' % secrets.randbelow(1000000)
        try:
            with transaction.atomic():
                PcCode.objects.update_or_create(owner=profile, defaults={'code': code})
            return code
        except IntegrityError:
            continue
    raise RuntimeError('no free code')


# Pairing attempts: a few a minute from one address, and a pause for everybody after many wrong codes in a row,
# so the million codes cannot be walked through.

def pair_allowed(ip):
    if cache.get('pc:pair:pause'):
        return False
    key = 'pc:pair:ip:%s' % ip
    tries = cache.get(key, 0)
    if tries >= PAIR_TRIES_PER_MINUTE:
        return False
    cache.set(key, tries + 1, 60)
    return True


def pair_failed():
    fails = cache.get('pc:pair:fails', 0) + 1
    cache.set('pc:pair:fails', fails, PAIR_PAUSE_SECONDS)
    if fails >= PAIR_FAILS_BEFORE_PAUSE:
        cache.set('pc:pair:pause', True, PAIR_PAUSE_SECONDS)
        cache.delete('pc:pair:fails')


def pair_succeeded():
    cache.delete('pc:pair:fails')


def pair(code, name, machine, os_name, version):
    """Returns (computer, token) or raises ValueError with the text for the person."""
    record = PcCode.objects.select_related('owner__user').filter(code=code).first()
    if record is None or not record.owner.user.is_active:
        raise ValueError('Неверный код')
    owner = record.owner
    if not can_manage(owner, owner.user):
        raise ValueError('У преподавателя нет доступа к управлению компьютерами')
    token = new_token()
    computer = Computer.objects.filter(owner=owner, machine=machine).first() if machine else None
    if computer is None:
        if Computer.objects.filter(owner=owner).count() >= MAX_COMPUTERS:
            raise ValueError('Слишком много компьютеров')
        computer = Computer(owner=owner, machine=machine)
    computer.name = name
    computer.os = os_name[:100]
    computer.version = version[:20]
    computer.token_hash = hash_token(token)
    computer.save()
    return computer, token


def computer_for_token(token):
    if not token:
        return None
    return Computer.objects.select_related('owner__user').filter(token_hash=hash_token(token)).first()


# Watching: the page of a teacher says every 10 s that it is open.

def room_key(value):
    """What a page has open: 'all', 'none' (computers without a group) or a group id as text."""
    value = str(value or 'all').strip()
    if value in ('all', 'none'):
        return value
    return value if value.isdigit() else 'all'


def watch(owner_id, room='all'):
    """The page of a teacher is open on a group: only its computers poll fast and send small screenshots."""
    cache.set('pc:watch:%d:%s' % (owner_id, room_key(room)), time.time() + WATCH_SECONDS, WATCH_SECONDS)


def unwatch(owner_id, room='all'):
    """The page was left or the program closed: its computers go back to the rare poll at their next one."""
    cache.delete('pc:watch:%d:%s' % (owner_id, room_key(room)))


def is_watched(computer):
    keys = ['pc:watch:%d:all' % computer.owner_id,
            'pc:watch:%d:%s' % (computer.owner_id, computer.group_id or 'none')]
    now = time.time()
    return any((value or 0) > now for value in cache.get_many(keys).values()) or has_offers(computer.id)


def mark_seen(computer):
    now = time.time()
    cache.set('pc:seen:%d' % computer.id, now, ONLINE_SECONDS * 4)
    if computer.last_seen is None or (timezone.now() - computer.last_seen).total_seconds() > SEEN_WRITE_SECONDS:
        computer.last_seen = timezone.now()
        return True
    return False


def online_ids(computers):
    keys = {'pc:seen:%d' % c.id: c.id for c in computers}
    seen = cache.get_many(list(keys))
    now = time.time()
    return {keys[key] for key, value in seen.items() if value and now - value < ONLINE_SECONDS}


# Small screenshots.

def store_thumb(computer_id, data):
    version = int(time.time() * 1000)
    cache.set('pc:thumb:%d' % computer_id, (version, data), 600)
    return version


def get_thumb(computer_id):
    return cache.get('pc:thumb:%d' % computer_id)


def thumb_versions(computers):
    keys = {'pc:thumb:%d' % c.id: c.id for c in computers}
    return {keys[key]: value[0] for key, value in cache.get_many(list(keys)).items() if value}


# Live control. The viewer asks for frames; while it does, the session stays and the computer sends its screen.
# Tiles are kept per position with the sequence number of their last change, so a viewer that comes later still
# gets the whole screen (everything after 0).

def live_session(computer_id):
    value = cache.get('pc:live:%d' % computer_id)
    if value and value['until'] > time.time():
        return value
    return None


def touch_live(computer_id, by=''):
    """Called by every frame request of the viewer: starts the session or keeps it. `by`: the viewer's name."""
    value = live_session(computer_id)
    if value is None:
        value = {'session': secrets.token_hex(6), 'until': 0, 'by': by}
        cache.delete('pc:tiles:%d' % computer_id)
        cache.delete('pc:events:%d' % computer_id)
        cache.set('pc:key:%d' % computer_id, True, LIVE_SECONDS * 3)
    value['until'] = time.time() + LIVE_SECONDS
    cache.set('pc:live:%d' % computer_id, value, LIVE_SECONDS * 3)
    return value


def stop_live(computer_id):
    for key in ('pc:live:%d', 'pc:tiles:%d', 'pc:events:%d', 'pc:key:%d'):
        cache.delete(key % computer_id)


def parse_tiles(body):
    """The tile records of PROTOCOL.md, or ValueError."""
    tiles = []
    offset = 0
    size = TILE_HEADER.size
    while offset < len(body):
        if offset + size > len(body):
            raise ValueError('cut header')
        x, y, w, h, length = TILE_HEADER.unpack_from(body, offset)
        offset += size
        if offset + length > len(body) or not w or not h:
            raise ValueError('bad tile')
        tiles.append((x, y, w, h, bytes(body[offset:offset + length])))
        offset += length
    return tiles


def pack_tiles(tiles):
    return b''.join(TILE_HEADER.pack(x, y, w, h, len(data)) + data for x, y, w, h, data in tiles)


def store_tiles(computer_id, width, height, tiles):
    state = cache.get('pc:tiles:%d' % computer_id) or {'seq': 0, 'screen': (0, 0), 'tiles': {}}
    if state['screen'] != (width, height):
        state = {'seq': state['seq'], 'screen': (width, height), 'tiles': {}}
    for x, y, w, h, data in tiles:
        state['seq'] += 1
        state['tiles'][(x, y)] = (state['seq'], w, h, data)
    cache.set('pc:tiles:%d' % computer_id, state, LIVE_SECONDS * 3)
    return state['seq']


def tiles_since(computer_id, since):
    """(seq, (w, h), [tiles]) of the tiles changed after `since`; all of them when the screen size changed."""
    state = cache.get('pc:tiles:%d' % computer_id)
    if not state:
        return 0, (0, 0), []
    if since > state['seq']:
        since = 0
    tiles = [(x, y, w, h, data) for (x, y), (seq, w, h, data) in sorted(state['tiles'].items()) if seq > since]
    return state['seq'], state['screen'], tiles


def take_key(computer_id):
    """True once after a session starts or a viewer joins: the computer then sends every tile."""
    key = 'pc:key:%d' % computer_id
    if cache.get(key):
        cache.delete(key)
        return True
    return False


def request_key(computer_id):
    cache.set('pc:key:%d' % computer_id, True, LIVE_SECONDS * 3)


EVENT_KINDS = {'move', 'down', 'up', 'wheel', 'key', 'text', 'cad'}


def clean_event(event):
    if not isinstance(event, dict) or event.get('t') not in EVENT_KINDS:
        return None
    kind = event['t']
    try:
        if kind == 'move':
            return {'t': kind, 'x': max(0, min(int(event['x']), 65535)), 'y': max(0, min(int(event['y']), 65535))}
        if kind in ('down', 'up'):
            button = int(event.get('b', 0))
            return {'t': kind, 'b': button} if button in (0, 1, 2) else None
        if kind == 'wheel':
            return {'t': kind, 'd': max(-1200, min(int(event['d']), 1200))}
        if kind == 'key':
            code = str(event['k'])[:24]
            return {'t': kind, 'k': code, 'd': bool(event['d'])} if code.isalnum() else None
        if kind == 'text':
            text = str(event['s'])[:200]
            return {'t': kind, 's': text} if text else None
        return {'t': kind}
    except (KeyError, TypeError, ValueError):
        return None


def push_events(computer_id, events):
    clean = [e for e in (clean_event(e) for e in events[:MAX_EVENTS]) if e]
    if clean:
        key = 'pc:events:%d' % computer_id
        queued = (cache.get(key) or []) + clean
        cache.set(key, queued[-MAX_EVENTS:], LIVE_SECONDS * 3)
    return len(clean)


def take_events(computer_id):
    key = 'pc:events:%d' % computer_id
    events = cache.get(key) or []
    if events:
        cache.delete(key)
    return events


# Commands and the log.

# Sent once: a computer that missed «Выключить» must not switch off when it comes back tomorrow.
ONE_SHOT = ('power', 'wake')
POWER_SECONDS = 120
MAC_RE = re.compile(r'^[0-9A-F]{2}(?::[0-9A-F]{2}){5}$')
NET_RE = re.compile(r'^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})/(\d{1,2})$')


def clean_mac(value):
    value = str(value or '').strip().upper().replace('-', ':')
    return value if MAC_RE.match(value) and value not in ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF') else ''


def clean_net(value):
    m = NET_RE.match(str(value or '').strip())
    if not m or any(int(p) > 255 for p in m.groups()[:4]) or not 8 <= int(m.group(5)) <= 30:
        return ''
    return m.group(0)


def wake(computers):
    """«Включить»: a computer that is on, in the same network behind the same router, sends the magic packets.
    Returns how many got a sender and the names of those that have none (the teacher's program may still reach
    them when it is in that network)."""
    on = online_ids(computers)
    off = [c for c in computers if c.id not in on]
    nets = {}
    nopath = []
    for c in off:
        if c.mac and c.net:
            nets.setdefault((c.net, c.wan_ip), []).append(c)
        else:
            nopath.append(c.name)
    sent = 0
    for (net, wan), targets in nets.items():
        near = list(Computer.objects.filter(net=net, wan_ip=wan).exclude(id__in=[c.id for c in off])
                    .order_by('-last_seen')[:30])
        alive = online_ids(near)
        relay = next((c for c in near if c.id in alive), None)
        if relay is None:
            nopath.extend(c.name for c in targets)
            continue
        add_command(relay, 'wake', macs=[c.mac for c in targets], net=net)
        sent += len(targets)
    return {'count': sent, 'off': len(off), 'nopath': nopath}


def pending_commands(computer):
    """What a poll hands over; one-shot orders leave the queue as they go, stale power orders are dropped.
    A computer with nothing waiting is known from the cache, so an idle poll asks the database nothing here."""
    if cache.get('pc:nocmd:%d' % computer.id):
        return []
    commands = list(PcCommand.objects.filter(computer=computer)[:50])
    if not commands:
        cache.set('pc:nocmd:%d' % computer.id, True, 86400)
        return []
    now = timezone.now()
    out, once = [], []
    for c in commands:
        if c.kind in ONE_SHOT:
            once.append(c.id)
            if c.kind == 'power' and (now - c.created).total_seconds() > POWER_SECONDS:
                continue
        out.append(command_json(c))
    if once:
        PcCommand.objects.filter(id__in=once).delete()
    return out

def add_command(computer, kind, **payload):
    command = PcCommand.objects.create(computer=computer, kind=kind, payload=payload)
    cache.delete('pc:nocmd:%d' % computer.id)
    # A computer that stays off does not collect commands without end.
    old = PcCommand.objects.filter(computer=computer).order_by('-id').values_list('id', flat=True)[MAX_PENDING:]
    old = list(old)
    if old:
        PcCommand.objects.filter(id__in=old).delete()
    return command


def command_json(command):
    data = {'id': command.id, 'kind': command.kind}
    data.update(command.payload)
    return data


def log(request, computer, kind, detail=''):
    actor = getattr(request.user, 'profile', None) if request.user.is_authenticated else None
    PcAction.objects.create(computer=computer, computer_name=computer.name, owner_id=computer.owner_id,
                            actor=actor, kind=kind, detail=str(detail)[:200],
                            ip=request.META.get('REMOTE_ADDR') or None)
    if actor is not None and computer.owner_id != actor.id and roles.is_developer(request.user):
        # A developer at somebody else's computer: the same record the site keeps for private messages.
        from judge.utils import activity
        activity.write(request, roles.level(request.user), kind, 'Computer', computer.id,
                       '%s (%s)' % (computer.name, computer.owner.user.username))


# ---- the program's own updates ----

def parse_version(text):
    """'1.0.12' or 'klass-1.0.12' → (1, 0, 12); anything else → None."""
    match = re.fullmatch(r'(?:klass-)?v?(\d+)\.(\d+)\.(\d+)', str(text or '').strip())
    return tuple(int(part) for part in match.groups()) if match else None


def read_release(data):
    """The latest GitHub release of the program → {'version', 'url', 'sha256', 'size'} or None."""
    version = parse_version((data or {}).get('tag_name'))
    if version is None:
        return None
    for asset in data.get('assets') or []:
        if asset.get('name') != 'OlympKlass.exe':
            continue
        digest = str(asset.get('digest') or '')
        url = str(asset.get('browser_download_url') or '')
        if not digest.startswith('sha256:') or not url.startswith(
                'https://github.com/samat90/olymp.oshsu.kg/releases/download/'):
            return None
        sha = digest[7:].lower()
        if not re.fullmatch(r'[0-9a-f]{64}', sha):
            return None
        return {'version': '%d.%d.%d' % version, 'url': url, 'sha256': sha, 'size': int(asset.get('size') or 0)}
    return None


def fetch_release():
    import requests
    response = requests.get(RELEASE_API, timeout=5, headers={'Accept': 'application/vnd.github+json'})
    response.raise_for_status()
    return read_release(response.json())


def latest_release():
    """Cached: an hour after an answer, ten minutes after a failure; one process asks at a time."""
    cached = cache.get('pc:release')
    if cached is not None:
        return cached or None
    if not cache.add('pc:release:lock', True, 30):
        return None
    try:
        release = fetch_release()
    except Exception as e:
        logger.warning('latest release of the program: %s', e)
        cache.set('pc:release', {}, 600)
        return None
    finally:
        cache.delete('pc:release:lock')
    cache.set('pc:release', release or {}, RELEASE_SECONDS)
    return release


def latest_version():
    """The newest program the site knows of, from the cache only (never asks GitHub on a page)."""
    cached = cache.get('pc:release')
    return (cached or {}).get('version') or ''


def version_state(computer, latest):
    """'' when up to date or unknown; 'old' when it will update itself; 'manual' when it has to be reinstalled."""
    have, new = parse_version(computer.version), parse_version(latest)
    if have is None or new is None or have >= new:
        return ''
    return 'old' if have >= AUTO_UPDATE_SINCE else 'manual'


def set_update_error(computer_id, text):
    key = 'pc:upderr:%d' % computer_id
    text = str(text or '').strip()[:120]
    if text:
        cache.set(key, text, UPDATE_ERROR_SECONDS)
    else:
        cache.delete(key)


def update_errors(computers):
    keys = {'pc:upderr:%d' % c.id: c.id for c in computers}
    return {keys[k]: v for k, v in cache.get_many(list(keys)).items() if v}


def update_for(computer, version, now=None):
    """The newer release for a computer that reported `version`, in its turn; else None."""
    have = parse_version(version)
    if have is None:
        return None
    now = time.time() if now is None else now
    if computer.id % UPDATE_GROUPS != int(now // UPDATE_WINDOW) % UPDATE_GROUPS:
        return None
    release = latest_release()
    if not release or parse_version(release['version']) <= have:
        return None
    return release


# ---- the teacher's program: «Разрешить вход» on the site gives it a key ----

def app_login_allowed(ip):
    key = 'pc:applogin:ip:%s' % ip
    tries = cache.get(key, 0)
    if tries >= APP_LOGIN_PER_MINUTE:
        return False
    cache.set(key, tries + 1, 60)
    return True


def new_app_login(name):
    """A code to show in the browser and a secret the program asks with; both live 10 minutes."""
    for _attempt in range(20):
        letters = ''.join(secrets.choice(APP_CODE_LETTERS) for _ in range(8))
        code = letters[:4] + '-' + letters[4:]
        if cache.add('pc:appcode:%s' % code, '', APP_LOGIN_SECONDS):
            break
    else:
        raise RuntimeError('no free code')
    secret = secrets.token_urlsafe(24)
    key = hash_token(secret)
    cache.set('pc:appcode:%s' % code, key, APP_LOGIN_SECONDS)
    cache.set('pc:applogin:%s' % key, {'code': code, 'name': name[:64], 'status': 'wait', 'token': '',
                                       'username': '', 'display': ''}, APP_LOGIN_SECONDS)
    return code, secret


def app_login_by_code(code):
    """(key, entry) of a code still waiting, or (None, None)."""
    code = str(code or '').strip().upper()
    key = cache.get('pc:appcode:%s' % code)
    if not key:
        return None, None
    entry = cache.get('pc:applogin:%s' % key)
    return (key, entry) if entry else (None, None)


def decide_app_login(key, entry, profile, allow):
    if allow:
        token = new_token()
        PcAppToken.objects.create(profile=profile, key=hash_token(token), name=entry['name'])
        entry.update(status='approved', token=token, username=profile.user.username, display=profile.display_name)
    else:
        entry['status'] = 'denied'
    cache.set('pc:applogin:%s' % key, entry, APP_LOGIN_SECONDS)
    cache.delete('pc:appcode:%s' % entry['code'])


def take_app_login(secret):
    """('approved', entry) once, ('wait', None), or ('gone', None) for a denied, used or expired one."""
    key = hash_token(str(secret or ''))
    entry = cache.get('pc:applogin:%s' % key)
    if not entry or entry['status'] == 'denied':
        return 'gone', None
    if entry['status'] == 'wait':
        return 'wait', None
    cache.delete('pc:applogin:%s' % key)
    return 'approved', entry


def app_token(raw):
    """The token record of the teacher's program, or None."""
    if not raw:
        return None
    record = PcAppToken.objects.filter(key=hash_token(raw)).select_related('profile__user').first()
    if record is None:
        return None
    now = timezone.now()
    if record.last_used is None or (now - record.last_used).total_seconds() > APP_TOUCH_SECONDS:
        PcAppToken.objects.filter(id=record.id).update(last_used=now)
        record.last_used = now
    return record


# ---- the direct link: the site passes the offer of the teacher's side and the computer's answer, nothing else ----

def has_offers(computer_id):
    return bool(cache.get('pc:rtc:offers:%d' % computer_id))


def add_offer(computer_id, sdp):
    """The id of a new offer, or None when the computer has too many waiting."""
    key = 'pc:rtc:offers:%d' % computer_id
    now = time.time()
    offers = [o for o in cache.get(key) or [] if o['until'] > now]
    if len(offers) >= RTC_MAX_OFFERS:
        return None
    offer_id = secrets.token_hex(8)
    offers.append({'id': offer_id, 'sdp': sdp, 'until': now + RTC_OFFER_SECONDS})
    cache.set(key, offers, RTC_OFFER_SECONDS)
    cache.set('pc:rtc:id:%s' % offer_id, {'computer': computer_id, 'state': 'wait'}, RTC_ANSWER_SECONDS)
    return offer_id


def take_offers(computer_id):
    """Waiting offers for the computer's poll; each is given once."""
    key = 'pc:rtc:offers:%d' % computer_id
    offers = cache.get(key)
    if not offers:
        return []
    cache.delete(key)
    now = time.time()
    return [{'id': o['id'], 'sdp': o['sdp']} for o in offers if o['until'] > now]


def set_answer(computer_id, offer_id, sdp='', error=''):
    key = 'pc:rtc:id:%s' % offer_id
    value = cache.get(key)
    if not value or value['computer'] != computer_id:
        return False
    cache.set(key, {'computer': computer_id, 'state': 'error' if error else 'answer', 'sdp': sdp,
                    'error': error[:200]}, RTC_ANSWER_SECONDS)
    return True


def get_answer(computer_id, offer_id):
    """None (unknown or expired), {'state': 'wait'}, {'state': 'answer', 'sdp'} or {'state': 'error', 'error'}."""
    value = cache.get('pc:rtc:id:%s' % str(offer_id)[:32])
    if not value or value['computer'] != computer_id:
        return None
    return value


# ---- cleanup ----

def files_used(profile):
    return sum(PcFile.objects.filter(owner=profile).values_list('size', flat=True))


def cleanup(now=None):
    """Old files sent to computers (and their disk copies), commands nobody picked up, an old action log.
    Run every night (cron olymp-computers) and before each new file."""
    now = now or timezone.now()
    files = PcFile.objects.filter(created__lt=now - timezone.timedelta(days=FILE_DAYS))
    removed_files = 0
    for record in files:
        record.file.delete(save=False)
        removed_files += 1
    files.delete()
    commands = PcCommand.objects.filter(created__lt=now - timezone.timedelta(days=FILE_DAYS)).delete()[0]
    actions = PcAction.objects.filter(created__lt=now - timezone.timedelta(days=ACTION_DAYS)).delete()[0]
    old = now - timezone.timedelta(days=APP_TOKEN_DAYS)
    tokens = PcAppToken.objects.filter(Q(last_used__lt=old) | Q(last_used__isnull=True, created__lt=old)).delete()[0]
    return {'files': removed_files, 'orphans': remove_orphan_files(now), 'commands': commands, 'actions': actions,
            'tokens': tokens}


def remove_orphan_files(now):
    """Files left in media/pc-files without a record (an upload cut off halfway)."""
    from django.core.files.storage import default_storage
    try:
        root = default_storage.path('pc-files')
    except NotImplementedError:
        return 0
    if not os.path.isdir(root):
        return 0
    known = set(PcFile.objects.values_list('file', flat=True))
    limit = now.timestamp() - 86400
    removed = 0
    for folder, _dirs, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            relative = os.path.relpath(path, default_storage.path('')).replace(os.sep, '/')
            try:
                if relative not in known and os.path.getmtime(path) < limit:
                    os.remove(path)
                    removed += 1
            except OSError:
                pass
    return removed
