"""All schools of Osh (state and private) and the well-known schools of Bishkek that were still missing.

The list is in kg_institutions_2026_osh.tsv next to this file, in the same columns as kg_institutions_2026.tsv.
Schools come from the 2GIS lists «Школы» and «Частные школы» of Osh, from mektep24.kg and from the ОРТ and private
school ratings of kaktus.media. Little-known primary schools and kindergartens are left out. A few existing
organizations get other names they are known by.

Then a request «my school is not in the list» whose name is exactly one organization's name or other name (in the
request's city, when it has one) is closed the way an admin merge closes it: the person is put into that organization.
A name that fits two or more organizations stays for an admin. Nothing is renamed or deleted.
"""
import importlib
import os
import re

from django.db import migrations
from django.utils import timezone

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kg_institutions_2026_osh.tsv')
first = importlib.import_module('judge.migrations.0239_kyrgyzstan_schools')
KINDS = ('school', 'college', 'university')

# (city, name) -> other names added to an organization that is already there
MORE_NAMES = {
    ('Ош', 'Ошский государственный педагогический институт им. А. Мырсабекова'):
        'Ошский государственный педагогический университет, ОшГПУ',
    ('Ош', 'Средняя школа №52'): 'Кыргыз-Турк достук, Школа-лицей №52',
    ('Ош', 'Лицей Себат'): 'Сапат',
}


def institutions():
    return first.institutions(DATA)


def key(text):
    return re.sub(r'[^0-9a-zа-яёңөү]+', '', (text or '').lower().replace('ё', 'е'))


def add_names(apps, schema_editor):
    Organization = apps.get_model('judge', 'Organization').objects.using(schema_editor.connection.alias)
    for (city, name), more in MORE_NAMES.items():
        for org in Organization.filter(city=city, name=name):
            known = [alias.strip() for alias in org.aliases.split(',') if alias.strip()]
            have = {key(alias) for alias in known}
            known += [alias.strip() for alias in more.split(',') if key(alias) not in have]
            org.aliases = ', '.join(known)
            org.save(update_fields=['aliases'])


def remove_names(apps, schema_editor):
    Organization = apps.get_model('judge', 'Organization').objects.using(schema_editor.connection.alias)
    for (city, name), more in MORE_NAMES.items():
        drop = {key(alias) for alias in more.split(',')}
        for org in Organization.filter(city=city, name=name):
            org.aliases = ', '.join(alias.strip() for alias in org.aliases.split(',')
                                    if alias.strip() and key(alias) not in drop)
            org.save(update_fields=['aliases'])


def add(apps, schema_editor):
    first.add(apps, schema_editor, DATA)
    add_names(apps, schema_editor)
    bind(apps, schema_editor)


def remove(apps, schema_editor):
    remove_names(apps, schema_editor)
    first.remove(apps, schema_editor, DATA)


def bind(apps, schema_editor):
    db = schema_editor.connection.alias
    Organization = apps.get_model('judge', 'Organization')
    Profile = apps.get_model('judge', 'Profile')
    InstitutionRequest = apps.get_model('judge', 'InstitutionRequest')
    Member = Profile.organizations.through

    names = {}
    for pk, name, aliases, city in Organization.objects.using(db).filter(kind__in=KINDS) \
            .values_list('id', 'name', 'aliases', 'city'):
        for text in [name] + aliases.split(','):
            if key(text):
                names.setdefault(key(text), set()).add((pk, key(city)))

    now = timezone.now()
    for item in InstitutionRequest.objects.using(db).filter(status='pending').select_related('profile'):
        found = names.get(key(item.name), set())
        if key(item.city):
            found = {pair for pair in found if pair[1] == key(item.city)}
        orgs = {pk for pk, city in found}
        if len(orgs) != 1:
            continue
        org = Organization.objects.using(db).get(pk=orgs.pop())
        profile = item.profile
        Member.objects.using(db).filter(profile_id=profile.pk, organization__kind__in=KINDS) \
            .exclude(organization_id=org.pk).delete()
        if not Member.objects.using(db).filter(profile_id=profile.pk, organization_id=org.pk).exists():
            last = Member.objects.using(db).filter(profile_id=profile.pk).order_by('-sort_value').first()
            Member.objects.using(db).create(profile_id=profile.pk, organization_id=org.pk,
                                            sort_value=(last.sort_value + 1) if last else 1)
        Profile.objects.using(db).filter(pk=profile.pk).update(institution=org.name)
        item.organization_id = org.pk
        item.status = 'merged'
        item.reviewed = now
        item.save(update_fields=['organization', 'status', 'reviewed'])


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0242_name_capitals'),
    ]

    operations = [
        migrations.RunPython(add, remove),
    ]
