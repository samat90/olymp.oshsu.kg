"""Names people typed into the profile before the list existed become requests for an admin to check.

Nobody is moved anywhere here: each request only carries the best match from the list as a suggestion, and an admin
decides (merge into the suggestion, add as new, or reject) on the requests page.
"""
from django.db import migrations


def propose(apps, schema_editor):
    from judge.utils.institution_search import Entry, search

    Organization = apps.get_model('judge', 'Organization')
    Profile = apps.get_model('judge', 'Profile')
    InstitutionRequest = apps.get_model('judge', 'InstitutionRequest')
    kinds = ('school', 'college', 'university')
    orgs = list(Organization.objects.filter(kind__in=kinds).values_list('id', 'name', 'aliases', 'city', 'kind'))
    entries = [Entry(pk, name, aliases.split(','), city, kind) for pk, name, aliases, city, kind in orgs]
    profiles = Profile.objects.exclude(institution='').exclude(institution_requests__isnull=False) \
        .exclude(organizations__kind__in=kinds).values_list('id', 'institution', 'city')
    for profile_id, name, city in profiles.iterator():
        found = search(entries, name, limit=1)
        best = found[0] if found else None
        InstitutionRequest.objects.create(
            profile_id=profile_id, name=name[:128], city=(city or '')[:64],
            kind=best.kind if best else 'school', organization_id=best.key if best else None, from_old_profile=True,
        )


def unpropose(apps, schema_editor):
    apps.get_model('judge', 'InstitutionRequest').objects.filter(from_old_profile=True, status='pending').delete()


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0219_institution_list'),
    ]

    operations = [
        migrations.RunPython(propose, unpropose),
    ]
