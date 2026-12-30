"""Names nobody can take: service words at the start of a login.

A login is compared after it is brought to one form: letters that only look alike (Cyrillic «а» and Latin «a»,
«0» and «o»), case and separators do not count. The developer accounts (judge/utils/roles.py) keep their names.
The check gives no reason to the person: the name is simply taken.
"""
import unicodedata

from judge.utils import roles

WORDS = (
    'admin', 'root', 'superuser', 'superadmin', 'supervisor', 'sysadmin', 'sysop', 'system',
    'moderator', 'modera', 'support', 'helpdesk', 'staff', 'owner', 'webmaster', 'hostmaster', 'postmaster',
    'developer', 'official', 'noreply', 'podderzhka', 'administratsiya', 'administracia', 'rukovoditel',
)

CYRILLIC = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'ґ': 'g', 'д': 'd', 'е': 'e', 'ё': 'e', 'є': 'e', 'ж': 'zh', 'з': 'z',
    'и': 'i', 'і': 'i', 'ї': 'i', 'й': 'i', 'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'ң': 'n', 'о': 'o', 'ө': 'o',
    'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u', 'ү': 'u', 'ф': 'f', 'х': 'h', 'ц': 'ts', 'ч': 'ch',
    'ш': 'sh', 'щ': 'sh', 'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
}
# Letters that look like Latin ones in a login written with mixed alphabets («аdmin», «rооt»).
LOOKALIKE = {'а': 'a', 'е': 'e', 'о': 'o', 'р': 'p', 'с': 'c', 'у': 'y', 'х': 'x', 'к': 'k', 'м': 'm', 'н': 'h',
             'т': 't', 'в': 'b', 'і': 'i', 'ј': 'j', 'ѕ': 's', 'ԁ': 'd', 'ӏ': 'l'}
DIGITS = {'0': 'o', '1': 'i', '3': 'e', '4': 'a', '5': 's', '7': 't', '8': 'b', '9': 'g', '$': 's', '@': 'a',
          '!': 'i', '|': 'l'}
SAME = {'l': 'i', 'y': 'u', 'w': 'v'}  # compared as one letter («admln», «sistem»)
SEPARATORS = set('._-+ \t~·')


def _letters(name):
    return ''.join(ch for ch in unicodedata.normalize('NFKD', name) if not unicodedata.combining(ch))


def forms(name):
    """The forms of a login it is compared in: transliterated and read as look-alike letters."""
    text = _letters((name or '').casefold())
    text = ''.join(ch for ch in text if ch not in SEPARATORS)
    found = set()
    for start in {text, text.lstrip('0123456789_')}:  # «12admin», but also «4dmin»
        mapped = ''.join(DIGITS.get(ch, ch) for ch in start)
        for variant in {mapped, mapped.replace('rn', 'm')}:  # «adrnin»
            for table in (CYRILLIC, LOOKALIKE):
                out = ''.join(table.get(ch, ch) for ch in variant)
                out = ''.join(ch for ch in out if ch.isalnum()).lstrip('0123456789_')
                found.add(''.join(SAME.get(ch, ch) for ch in out))
    return found


def _word_forms():
    return {''.join(SAME.get(ch, ch) for ch in word) for word in WORDS}


def is_reserved(name):
    if not name or roles.is_developer_name(name):
        return False
    words = _word_forms()
    return any(form.startswith(word) for form in forms(name) for word in words)
