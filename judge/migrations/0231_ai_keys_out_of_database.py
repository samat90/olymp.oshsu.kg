"""Keys of the language models move from the database (misc config) to the secrets file (judge/utils/site_secrets.py):
database dumps and backups no longer carry them, and only a superuser sees them.

If the file cannot be read or written, the keys stay in the database and keep working; nothing is lost.
"""
import json
import os

from django.db import migrations

KEYS = ('ai_gemini_key', 'ai_groq_key', 'ai_proxy')


def move_keys(apps, schema_editor):
    from judge.utils import site_secrets

    items = apps.get_model('judge', 'MiscConfig').objects.using(schema_editor.connection.alias)
    rows = list(items.filter(key__in=KEYS))
    target = site_secrets.path()
    if not rows or not target:
        return
    stored = {}
    if os.path.exists(target):
        # Read here rather than with site_secrets.load(): an unreadable file must stop the move, not be
        # replaced by one with the AI keys only.
        try:
            with open(target, encoding='utf-8') as f:
                stored = json.load(f)
        except (OSError, ValueError) as error:
            print('\n  AI keys stay in the database: the secrets file cannot be read (%s)' % error)
            return
        if not isinstance(stored, dict):
            print('\n  AI keys stay in the database: the secrets file is damaged')
            return
    for row in rows:
        value = (row.value or '').strip()
        if value and not stored.get(row.key):
            stored[row.key] = value
    try:
        site_secrets.save(stored)
    except OSError as error:
        print('\n  AI keys stay in the database: the secrets file cannot be written (%s)' % error)
        return
    items.filter(id__in=[row.id for row in rows]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0230_learning_menu'),
    ]

    operations = [
        migrations.RunPython(move_keys, migrations.RunPython.noop),
    ]
