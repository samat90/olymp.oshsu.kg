"""Publish the editorial drafts for the 50 most solved archive problems (0237) after the site admin read them.

Only drafts nobody changed are opened; an editorial someone edited or wrote by hand keeps its own visibility.
"""
from importlib import import_module

from django.db import migrations
from django.utils import timezone

drafts = import_module('judge.migrations.0237_archive_editorial_drafts').drafts


def publish(apps, schema_editor):
    Solution = apps.get_model('judge', 'Solution')
    now = timezone.now()
    for code, name, content in drafts():
        Solution.objects.filter(problem__code=code, is_public=False, content=content).update(
            is_public=True, publish_on=now)


def hide(apps, schema_editor):
    Solution = apps.get_model('judge', 'Solution')
    for code, name, content in drafts():
        Solution.objects.filter(problem__code=code, is_public=True, content=content).update(is_public=False)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0239_kyrgyzstan_schools'),
    ]

    operations = [
        migrations.RunPython(publish, hide),
    ]
