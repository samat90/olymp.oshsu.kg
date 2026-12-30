"""StudExpo 2026 was private to its 40 olympiad accounts, so after the end nobody else saw it or could take it
virtually. It has ended: open it to everyone, the list of its accounts stays."""
from django.db import migrations

KEY = 'studexpo2026'


def open_contest(apps, schema_editor):
    Contest = apps.get_model('judge', 'Contest')
    Contest.objects.filter(key=KEY).update(is_private=False, is_visible=True, access_code='')


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0258_enrollment_certificate_withheld'),
    ]

    operations = [
        migrations.RunPython(open_contest, migrations.RunPython.noop),
    ]
