"""The section «Тесты» becomes «Формы»: the menu item leads to /forms/ and is lit on the old addresses too;
the tables are named after forms in the admin."""
import re

from django.db import migrations

SITE = r'(https?://(?:www\.)?olymp\.oshsu\.kg)'
START = r'(\]\(|href=["\'])'
LINKS = [
    (re.compile(SITE + r'/tests/'), r'\1/forms/'),
    (re.compile(SITE + r'/t/([A-Za-z0-9]{6})/'), r'\1/f/\2/'),
    (re.compile(START + r'/tests/'), r'\1/forms/'),
    (re.compile(START + r'/t/([A-Za-z0-9]{6})/'), r'\1/f/\2/'),
]
# Texts of courses, forms and news that may hold links to the section.
TEXTS = (('Course', ('description',)), ('CourseBlock', ('text',)), ('CourseQuestion', ('text', 'explanation')),
         ('BlogPost', ('content', 'summary')), ('Exam', ('description',)))


def new_links(text):
    for pattern, repl in LINKS:
        text = pattern.sub(repl, text)
    return text


def to_forms(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    items.filter(key='tests').update(label='Forms', path='/forms/', regex='^/(forms|f|tests|t)/')
    parent = items.filter(key='learn', parent=None).first()
    if parent is not None and '|tests|t/)' in parent.regex:
        items.filter(id=parent.id).update(regex=parent.regex.replace('|tests|t/)', '|forms|f/|tests|t/)'))


def move_links(apps, schema_editor):
    """Links written by hand in lessons and posts lead to the new addresses (the old ones redirect anyway)."""
    alias = schema_editor.connection.alias
    for model_name, fields in TEXTS:
        model = apps.get_model('judge', model_name)
        query = None
        for name in fields:
            for needle in ('/tests/', '/t/'):
                part = model.objects.using(alias).filter(**{name + '__contains': needle})
                query = part if query is None else query | part
        for row in query.distinct().only('id', *fields):
            changes = {name: new_links(getattr(row, name) or '') for name in fields}
            if any(changes[name] != (getattr(row, name) or '') for name in fields):
                model.objects.using(alias).filter(id=row.id).update(**changes)


def to_tests(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    items.filter(key='tests').update(label='Tests', path='/tests/', regex='^/(tests|t)/')
    parent = items.filter(key='learn', parent=None).first()
    if parent is not None and '|forms|f/|tests|t/)' in parent.regex:
        items.filter(id=parent.id).update(regex=parent.regex.replace('|forms|f/|tests|t/)', '|tests|t/)'))


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0267_course_join_requests'),
    ]

    operations = [
        migrations.RunPython(to_forms, to_tests),
        migrations.RunPython(move_links, migrations.RunPython.noop),
        migrations.AlterModelOptions(
            name="exam",
            options={
                "ordering": ["-updated"],
                "verbose_name": "form",
                "verbose_name_plural": "forms",
            },
        ),
        migrations.AlterModelOptions(
            name="examanswer",
            options={
                "ordering": ["attempt", "index"],
                "verbose_name": "form answer",
                "verbose_name_plural": "form answers",
            },
        ),
        migrations.AlterModelOptions(
            name="examattempt",
            options={
                "ordering": ["-started"],
                "verbose_name": "form response",
                "verbose_name_plural": "form responses",
            },
        ),
        migrations.AlterModelOptions(
            name="examblock",
            options={
                "ordering": ["exam", "order", "id"],
                "verbose_name": "form block",
                "verbose_name_plural": "form blocks",
            },
        ),
        migrations.AlterModelOptions(
            name="examevent",
            options={
                "ordering": ["attempt", "time", "id"],
                "verbose_name": "form event",
                "verbose_name_plural": "form events",
            },
        ),
        migrations.AlterModelOptions(
            name="examtemplate",
            options={
                "ordering": ["title", "id"],
                "verbose_name": "form template",
                "verbose_name_plural": "form templates",
            },
        ),
    ]
