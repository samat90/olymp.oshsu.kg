"""Surnames, names and patronymics: each word with a capital first letter, the rest in small letters.

«иВАНОВ  петр» -> «Иванов Петр», «абду-рахман» -> «Абду-Рахман», «асанбек УУЛУ» -> «Асанбек уулу».
"""
import re

# Words that stay in small letters inside a name: «Асанбек уулу», «Айгуль кызы».
PARTICLES = frozenset({
    'уулу', 'кызы', 'улы', 'ұлы', 'қызы', 'оглы', 'огли', 'угли', 'кзы', 'гызы',
    'uulu', 'kyzy', 'kizi', 'ogly', 'ogli', 'ugli', 'uly', 'qizi',
})

# Parts of a word that get their own capital letter: «Абду-Рахман», «А.Б.».
_PART = re.compile(r'([-‐‑–.])')


def _word(word):
    lowered = word.lower()
    parts = _PART.split(lowered)
    return ''.join(part[:1].upper() + part[1:] for part in parts)


def normalize(value):
    """One field (surname, name or «name patronymic»)."""
    if not value:
        return value or ''
    words = value.split()
    out = []
    for index, word in enumerate(words):
        lowered = word.lower()
        out.append(lowered if index and lowered in PARTICLES else _word(word))
    return ' '.join(out)
