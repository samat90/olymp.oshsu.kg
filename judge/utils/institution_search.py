"""Forgiving search over schools, colleges and universities for the profile picker.

People type the same place many ways: «ОшГУ», «ош гу», «Osh State», «jituu» typed on a Latin layout, «школа 5»,
«СШ №5», «гимназия 5 ош». The query and every name are reduced to plain lowercase Cyrillic words with numbers on
their own; filler words (школа, имени, №) are dropped; then each query word is matched against the words of a name,
its short names and its city, allowing prefixes and small typos.
"""
import re
import time
from difflib import SequenceMatcher

# A query typed with the keyboard switched to the Latin layout: «jituu» is «ошгу» on a Russian keyboard.
_LATIN_KEYS = 'qwertyuiop[]asdfghjkl;\'zxcvbnm,.`'
_CYRILLIC_KEYS = 'йцукенгшщзхъфывапролджэячсмитьбюё'
_LAYOUT = str.maketrans(_LATIN_KEYS, _CYRILLIC_KEYS)

# Latin spelling read as Cyrillic: «osh gu» → «ош гу», «manas» → «манас».
_TRANSLIT_MULTI = (('shch', 'щ'), ('sch', 'щ'), ('yo', 'ё'), ('yu', 'ю'), ('ya', 'я'), ('ye', 'е'), ('zh', 'ж'),
                   ('kh', 'х'), ('ts', 'ц'), ('ch', 'ч'), ('sh', 'ш'), ('ng', 'ң'))
_TRANSLIT_ONE = str.maketrans({'a': 'а', 'b': 'б', 'v': 'в', 'g': 'г', 'd': 'д', 'e': 'е', 'z': 'з', 'i': 'и', 'j': 'ж',
                               'k': 'к', 'l': 'л', 'm': 'м', 'n': 'н', 'o': 'о', 'p': 'п', 'r': 'р', 's': 'с', 't': 'т',
                               'u': 'у', 'f': 'ф', 'h': 'х', 'c': 'к', 'y': 'ы', 'q': 'к', 'w': 'в', 'x': 'кс'})

# Kyrgyz letters folded to their nearest Russian ones, and ё to е, so either spelling matches.
_FOLD = str.maketrans({'ё': 'е', 'ң': 'н', 'ө': 'о', 'ү': 'у', 'һ': 'х', 'ъ': '', 'ь': ''})

# Words that say what kind of place it is, or are filler; they never decide a match.
STOP_WORDS = frozenset('''
    им имени г город города с село района районная районный области обл кр кыргызской республики
    и в при на для no n номер номерлуу
    школа школы школ сш сош средняя средней общеобразовательная общеобразовательной основная неполная
    гимназия гимназии гимназическими классами лицей лицея комплекс учебно воспитательный уак ооб
    мектеп мектеби орто жалпы билим берүүчү
'''.split())

_NUMBER = re.compile(r'(\d+)')
_WORD = re.compile(r'[a-zа-яё0-9ңөүһ]+')


def _has_latin(text):
    return bool(re.search('[a-z]', text))


def _translit(text):
    for latin, cyr in _TRANSLIT_MULTI:
        text = text.replace(latin, cyr)
    return text.translate(_TRANSLIT_ONE)


def words(text):
    """Lowercase Cyrillic words of the text, numbers split from letters («№5а» → «5», «а»), filler dropped."""
    text = (text or '').lower().replace('№', ' ')
    text = _NUMBER.sub(r' \1 ', text)
    result = []
    for word in _WORD.findall(text):
        word = word.translate(_FOLD)
        if word and word not in STOP_WORDS:
            result.append(word)
    return result


# English words people type for the kind of place; read as the Russian word before transliterating.
_ENGLISH = {
    'school': 'школа', 'gymnasium': 'гимназия', 'lyceum': 'лицей', 'college': 'колледж', 'university': 'университет',
    'univer': 'университет', 'state': 'государственный', 'institute': 'институт', 'medical': 'медицинский',
    'technical': 'технический', 'international': 'международный', 'academy': 'академия', 'no': ' ',
    'sh': 'школа', 'ssh': 'школа', 'sosh': 'школа',
}


def _english(text):
    return ' '.join(_ENGLISH.get(word, word) for word in re.split(r'\s+', text))


def query_variants(query):
    """The query as typed, and as it would read if typed on the other keyboard layout or in Latin letters."""
    query = (query or '').lower()
    variants = [query]
    if _has_latin(query):
        variants.append(query.translate(_LAYOUT))
        variants.append(_translit(_english(query)))
    return variants


def _word_score(q, target_words):
    """How well one query word matches the best word of a name: 1 exact, less for a prefix or a near spelling."""
    best = 0.0
    for word in target_words:
        if q == word:
            return 1.0
        if q.isdigit() or word.isdigit():
            continue  # «5» must not match «50», and numbers are never «nearly» equal
        if word.startswith(q) and len(q) >= 2:
            best = max(best, 0.6 + 0.4 * len(q) / len(word))
        elif len(q) >= 4 and len(word) >= 4:
            ratio = SequenceMatcher(None, q, word).ratio()
            if ratio >= 0.75:
                best = max(best, ratio * 0.8)
    return best


class Entry:
    __slots__ = ('key', 'name_words', 'short_words', 'city_words', 'kind', 'joined_short')

    def __init__(self, key, name, short_names=(), city='', kind=''):
        self.key = key
        self.name_words = words(name)
        shorts = []
        for short in short_names:
            shorts.extend(words(short))
            # «ОшГУ» and «Ош ГУ» are the same short name; keep the glued form too.
            glued = ''.join(words(short))
            if glued:
                shorts.append(glued)
        self.short_words = shorts
        self.city_words = words(city)
        self.kind = kind
        self.joined_short = set(shorts)


def score(entry, query_words):
    """Score of one entry for the query words; 0 when some query word matches nothing."""
    if not query_words:
        return 0.0
    glued = ''.join(query_words)
    if glued in entry.joined_short:
        return 10.0  # the whole query is a short name: «ош гу», «ошгу», «OshSU»
    total = 0.0
    for q in query_words:
        name = _word_score(q, entry.name_words)
        short = _word_score(q, entry.short_words) * 1.2
        city = _word_score(q, entry.city_words) * 0.7
        best = max(name, short, city)
        if best == 0:
            return 0.0
        total += best
    return total / len(query_words) + 0.01 * (len(query_words) >= len(entry.name_words))


_KIND_ORDER = {'university': 0, 'college': 1, 'school': 2}


def search(entries, query, limit=20):
    """The best entries for the query, best first, each at most once."""
    found = {}
    for variant in query_variants(query):
        query_words = words(variant)
        if not query_words:
            continue
        for entry in entries:
            value = score(entry, query_words)
            if value > found.get(entry.key, (0.0, None))[0]:
                found[entry.key] = (value, entry)
    ranked = sorted(found.values(),
                    key=lambda item: (-item[0], _KIND_ORDER.get(item[1].kind, 3), len(item[1].name_words)))
    return [entry for value, entry in ranked[:limit] if value >= 0.5]


# The list of places is read once a minute per process, not on every key press: anyone may search it.
# A change saved by this process takes effect at once (forget_institutions, from judge/signals.py); a place added,
# removed or closed anywhere changes the count or the last id, checked by one small query.
ENTRIES_SECONDS = 60
_entries = {'value': None, 'until': 0.0, 'stamp': None}
# A longer query does not find anything better, it only costs more.
MAX_QUERY = 60
MAX_QUERY_WORDS = 6


def forget_institutions(*args, **kwargs):
    _entries['value'] = None


def institution_entries():
    from django.db.models import Count, Max

    from judge.models import Organization

    places = Organization.objects.filter(kind__in=Organization.INSTITUTION_KINDS, is_open=True)
    stamp = tuple(places.aggregate(count=Count('id'), last=Max('id')).values())
    now = time.monotonic()
    if _entries['value'] is None or now >= _entries['until'] or stamp != _entries['stamp']:
        rows = places.values_list('id', 'name', 'aliases', 'city', 'kind')
        _entries['value'] = [Entry(pk, name, aliases.split(','), city, kind) for pk, name, aliases, city, kind in rows]
        _entries['until'] = now + ENTRIES_SECONDS
        _entries['stamp'] = stamp
    return _entries['value']


def search_institutions(query, limit=20):
    """Schools, colleges and universities on the site that best match the query, best first."""
    from judge.models import Organization

    query = ' '.join((query or '')[:MAX_QUERY].split()[:MAX_QUERY_WORDS])
    keys = [entry.key for entry in search(institution_entries(), query, limit)]
    found = Organization.objects.in_bulk(keys)
    return [found[key] for key in keys if key in found]


_SLUG_LATIN = dict(zip(
    'абвгдеёжзийклмнопрстуфхцчшщъыьэюяңөү',
    ['a', 'b', 'v', 'g', 'd', 'e', 'e', 'zh', 'z', 'i', 'y', 'k', 'l', 'm', 'n', 'o', 'p', 'r', 's', 't', 'u', 'f',
     'h', 'ts', 'ch', 'sh', 'sch', '', 'y', '', 'e', 'yu', 'ya', 'n', 'o', 'u'],
))


def institution_slug(name):
    """A Latin slug for an organization address: «Ошский государственный университет» → «oshskiy-gosudarstvennyy-…»."""
    text = ''.join(_SLUG_LATIN.get(char, char) for char in name.lower())
    return re.sub(r'[^a-z0-9]+', '-', text).strip('-')[:60] or 'org'
