"""Schools and universities of Kyrgyzstan as organizations, so that a student finds theirs in the list.

The list is in kg_institutions_2026.tsv next to this file: kind, city or district, name, other names.
Schools come from the «Открытая школа» project (mektep24.kg), universities from bilim.akipress.org, edu24.kg,
kabar.kg and kaktus.media. An organization that already has the name (in the same city, or with no city on either
side) is left as it is; nothing is renamed or deleted.
"""
import os
import re

from django.db import migrations

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kg_institutions_2026.tsv')
KIND_TEXT = {'school': 'Школа', 'college': 'Колледж', 'university': 'Вуз'}

_LATIN = dict(zip(
    'абвгдеёжзийклмнопрстуфхцчшщъыьэюяңөү',
    ['a', 'b', 'v', 'g', 'd', 'e', 'e', 'zh', 'z', 'i', 'y', 'k', 'l', 'm', 'n', 'o', 'p', 'r', 's', 't', 'u', 'f',
     'h', 'ts', 'ch', 'sh', 'sch', '', 'y', '', 'e', 'yu', 'ya', 'ng', 'o', 'u'],
))
_SKIP = {'им', 'имени', 'и', 'в', 'при'}


def institutions(path=DATA):
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.rstrip('\r\n')
            if line:
                kind, city, name, aliases = line.split('\t')
                yield kind, city, name, aliases


def latin(text):
    text = ''.join(_LATIN.get(char, char) for char in text.lower())
    return re.sub(r'[^a-z0-9]+', '-', text).strip('-')


def short_for(name, aliases):
    for alias in aliases.split(','):
        alias = alias.strip()
        if alias and len(alias) <= 20:
            return alias
    if len(name) <= 20:
        return name
    head = re.split(r'\s+им\.?\s', name)[0]
    number = re.search(r'№\s*\d+', head)
    words = [word for word in re.findall(r'[A-Za-zА-Яа-яЁёҢңӨөҮү]+', head) if word.lower() not in _SKIP]
    initials = ''.join(word[0].upper() for word in words)
    short = initials + (' ' + number.group(0).replace(' ', '') if number else '')
    return short[:20] or 'org'


def add(apps, schema_editor, path=DATA):
    Organization = apps.get_model('judge', 'Organization').objects.using(schema_editor.connection.alias)
    known = {}
    slugs = set()
    for name, city, slug in Organization.values_list('name', 'city', 'slug'):
        known.setdefault(name.strip().lower(), set()).add(city.strip().lower())
        slugs.add(slug)
    new = []
    for kind, city, name, aliases in institutions(path):
        cities = known.setdefault(name.lower(), set())
        if city.lower() in cities or (cities and ('' in cities or not city)):
            continue
        cities.add(city.lower())
        base = latin(name)[:60] or 'org'
        slug = base
        if slug in slugs:
            slug = ('%s-%s' % (base, latin(city)))[:100].strip('-')
        number = 2
        while slug in slugs:
            slug = '%s-%d' % (base, number)
            number += 1
        slugs.add(slug)
        about = '%s, %s.' % (KIND_TEXT[kind], city) if city else '%s.' % KIND_TEXT[kind]
        new.append(Organization.model(name=name, slug=slug, short_name=short_for(name, aliases), kind=kind,
                                      city=city, aliases=aliases, about=about, is_open=True))
    Organization.bulk_create(new, batch_size=500)


def remove(apps, schema_editor, path=DATA):
    Organization = apps.get_model('judge', 'Organization').objects.using(schema_editor.connection.alias)
    for kind, city, name, aliases in institutions(path):
        Organization.filter(name=name, city=city, kind=kind, aliases=aliases, member__isnull=True,
                            admins__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0238_contest_wording'),
    ]

    operations = [
        migrations.RunPython(add, remove),
    ]
