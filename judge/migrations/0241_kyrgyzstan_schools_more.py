"""More schools and universities of Kyrgyzstan, for districts the first list covered only in part.

The list is in kg_institutions_2026_more.tsv next to this file, in the same columns as kg_institutions_2026.tsv.
Schools come from the school list of bilim.akipress.org, checked against the organizations already on the site: a school
with the same number, the same «им.» name or the same own name in the same district was left out. Nothing is renamed
or deleted.
"""
import importlib
import os

from django.db import migrations

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kg_institutions_2026_more.tsv')
first = importlib.import_module('judge.migrations.0239_kyrgyzstan_schools')


def institutions():
    return first.institutions(DATA)


def add(apps, schema_editor):
    first.add(apps, schema_editor, DATA)


def remove(apps, schema_editor):
    first.remove(apps, schema_editor, DATA)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0240_publish_archive_editorials'),
    ]

    operations = [
        migrations.RunPython(add, remove),
    ]
