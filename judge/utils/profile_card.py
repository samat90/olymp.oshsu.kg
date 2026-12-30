"""Profile questionnaire: which fields exist, who may see them and how they are checked and shown.

Every group of fields has one switch in ``Profile.privacy``: True shows it to everybody, False only to the
owner and administrators. A key that was never saved uses ``DEFAULT_PUBLIC``.
"""
import re
from dataclasses import dataclass
from typing import Optional

from django.core.exceptions import ValidationError
from django.utils.formats import date_format
from django.utils.translation import gettext as _, gettext_lazy

# Order is the order on the form and on the page.
KEYS = ('name', 'birth_date', 'location', 'education',
        'phone', 'whatsapp', 'telegram', 'instagram', 'vk', 'github', 'codeforces', 'website')

DEFAULT_PUBLIC = {
    'name': False, 'birth_date': False, 'phone': False, 'whatsapp': False,
    'location': True, 'education': True,
    'telegram': True, 'instagram': True, 'vk': True, 'github': True, 'codeforces': True, 'website': True,
}

LABELS = {
    'name': gettext_lazy('Фамилия и имя'),
    'birth_date': gettext_lazy('Дата рождения'),
    'location': gettext_lazy('Город и страна'),
    'education': gettext_lazy('Учебное заведение'),
    'phone': gettext_lazy('Телефон'),
    'whatsapp': gettext_lazy('WhatsApp'),
    'telegram': gettext_lazy('Telegram'),
    'instagram': gettext_lazy('Instagram'),
    'vk': gettext_lazy('ВКонтакте'),
    'github': gettext_lazy('GitHub'),
    'codeforces': gettext_lazy('Codeforces'),
    'website': gettext_lazy('Сайт'),
}

# handle -> (host used in links, pattern of a valid handle, link template)
HANDLES = {
    'telegram': ('t.me', r'[A-Za-z][A-Za-z0-9_]{4,31}', 'https://t.me/%s'),
    'instagram': ('instagram.com', r'[A-Za-z0-9._]{1,30}', 'https://www.instagram.com/%s/'),
    'vk': ('vk.com', r'[A-Za-z0-9._]{3,32}', 'https://vk.com/%s'),
    'github': ('github.com', r'[A-Za-z0-9][A-Za-z0-9-]{0,38}', 'https://github.com/%s'),
    'codeforces': ('codeforces.com', r'[A-Za-z0-9._-]{3,24}', 'https://codeforces.com/profile/%s'),
}

PHONE_RE = re.compile(r'^\+?[\d\s\-()]{6,32}$')


def is_public(profile, key: str) -> bool:
    value = (profile.privacy or {}).get(key)
    return DEFAULT_PUBLIC[key] if value is None else bool(value)


def can_see_private(viewer, profile) -> bool:
    if viewer is None or not viewer.is_authenticated:
        return False
    return viewer.id == profile.user_id or viewer.is_superuser or viewer.has_perm('judge.change_profile')


def clean_handle(kind: str, raw: str) -> str:
    """Accepts a bare name, @name or a link and returns the bare name."""
    host, pattern = HANDLES[kind][:2]
    value = raw.strip()
    if not value:
        return ''
    value = re.sub(r'^(?:https?://)?(?:www\.|m\.)?' + re.escape(host) + r'/', '', value, flags=re.I)
    if kind == 'codeforces':
        value = re.sub(r'^profile/', '', value, flags=re.I)
    value = value.lstrip('@').split('?')[0].split('#')[0].strip('/')
    if not re.fullmatch(pattern, value):
        raise ValidationError(_('Укажите имя пользователя без пробелов (можно вставить ссылку на профиль).'))
    return value


def clean_phone(raw: str) -> str:
    value = raw.strip()
    if not value:
        return ''
    digits = re.sub(r'\D', '', value)
    if not PHONE_RE.match(value) or not 6 <= len(digits) <= 15:
        raise ValidationError(_('Введите номер телефона, например +996 700 123 456.'))
    return ('+' if value.startswith('+') else '') + digits


def format_phone(value: str) -> str:
    """+996700123456 -> +996 700 123 456 (only for the usual Kyrgyz and Russian lengths)."""
    match = re.fullmatch(r'\+(996|7)(\d{3})(\d{3})(\d{3,4})', value)
    return '+' + ' '.join(match.groups()) if match else value


@dataclass(frozen=True)
class Item:
    key: str
    label: str
    text: str
    href: Optional[str]
    public: bool


def _value(profile, key: str):
    """The text and the link of one group, or None when it is empty."""
    if key == 'name':
        user = profile.user
        text = ' '.join(part for part in (user.last_name, user.first_name) if part)
        return (text, None) if text else None
    if key == 'birth_date':
        return (date_format(profile.birth_date, 'j E Y'), None) if profile.birth_date else None
    if key == 'location':
        text = ', '.join(part for part in (profile.city, profile.country) if part)
        return (text, None) if text else None
    if key == 'education':
        text = ', '.join(part for part in (profile.institution, profile.faculty) if part)
        if profile.grade:
            text = '%s (%s)' % (text, profile.grade) if text else profile.grade
        return (text, None) if text else None
    raw = getattr(profile, key)
    if not raw:
        return None
    if key == 'phone':
        return format_phone(raw), 'tel:' + raw
    if key == 'whatsapp':
        return format_phone(raw), 'https://wa.me/' + raw.lstrip('+')
    if key == 'website':
        if not raw.lower().startswith(('http://', 'https://')):
            return None
        return re.sub(r'^https?://(?:www\.)?', '', raw).rstrip('/'), raw
    return '@' + raw if key == 'telegram' else raw, HANDLES[key][2] % raw


def build(profile, viewer) -> list:
    """What the viewer is allowed to see, in the order of KEYS; empty groups are skipped."""
    see_all = can_see_private(viewer, profile)
    items = []
    for key in KEYS:
        public = is_public(profile, key)
        if not (public or see_all):
            continue
        found = _value(profile, key)
        if found is not None:
            items.append(Item(key, str(LABELS[key]), found[0], found[1], public))
    return items
