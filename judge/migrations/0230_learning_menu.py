"""The "Learning" drop-down: "Tests" right after "Courses", and no "ORT preparation" any more.

Only the menu changes here; the tables of the former ORT section stay as they are.
"""
from django.db import migrations

from judge.migrations import _nav


def tidy_menu(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    _nav.remove_item(items, 'ort')
    _nav.move_item(items, 'tests', 2)
    parent = items.filter(key='learn', parent=None).first()
    if parent is not None and '|ort|' in parent.regex:
        items.filter(id=parent.id).update(regex=parent.regex.replace('|ort|', '|'))


def restore_menu(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    _nav.add_item(items, 'ort', 'ORT preparation', '/ort/', '^/ort')
    parent = items.filter(key='learn', parent=None).first()
    if parent is not None and '|ort|' not in parent.regex and '|cards|' in parent.regex:
        items.filter(id=parent.id).update(regex=parent.regex.replace('|cards|', '|cards|ort|'))


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0229_tests'),
    ]

    operations = [
        migrations.RunPython(tidy_menu, restore_menu),
    ]
