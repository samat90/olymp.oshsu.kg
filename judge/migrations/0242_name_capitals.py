"""Capital first letters in names already saved: users, teacher requests, guests of tests.

The count goes to the deploy log (/var/log/olymp/deploy.log): «Names fixed: users N, ...».
"""
from django.db import migrations

from judge.utils.person_name import normalize


def fix(model, fields):
    changed = []
    for row in model.objects.only('pk', *fields).iterator(chunk_size=2000):
        dirty = False
        for field in fields:
            value = getattr(row, field) or ''
            fixed = normalize(value)
            if fixed != value:
                setattr(row, field, fixed)
                dirty = True
        if dirty:
            changed.append(row)
    for start in range(0, len(changed), 1000):
        model.objects.bulk_update(changed[start:start + 1000], fields)
    return len(changed)


def forwards(apps, schema_editor):
    users = fix(apps.get_model('auth', 'User'), ['first_name', 'last_name'])
    requests = fix(apps.get_model('judge', 'TeacherRequest'), ['last_name', 'first_name', 'middle_name'])
    guests = fix(apps.get_model('judge', 'ExamAttempt'), ['guest_name'])
    print('\n  Names fixed: users %d, teacher requests %d, test guests %d' % (users, requests, guests))


class Migration(migrations.Migration):

    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
        ('judge', '0241_kyrgyzstan_schools_more'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop, elidable=True),
    ]
