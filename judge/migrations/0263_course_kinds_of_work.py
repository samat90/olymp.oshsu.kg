"""A lesson's own kind of work, and courses of the old «university» kind keep the marks they had.

The kind «Дисциплина» now starts on points (module 1, module 2, exam). Courses of that kind made before keep the
settings they had by default then: 5-4-3-2, two semesters, the old thresholds, a certificate for each semester.
"""
from django.db import migrations, models

OLD_UNIVERSITY = {'show': 'five', 'periods': 2, 'thresholds': {'5': 90, '4': 75, '3': 60}, 'cert': 'mark',
                  'min_mark': 3, 'by_period': True}


def keep_old_settings(apps, schema_editor):
    Course = apps.get_model('judge', 'Course')
    for course in Course.objects.filter(kind='uni'):
        grading = course.grading if isinstance(course.grading, dict) else {}
        kept = {**OLD_UNIVERSITY, **grading}
        if kept != grading:
            Course.objects.filter(id=course.id).update(grading=kept)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0262_rust_language'),
    ]

    operations = [
        migrations.AddField(
            model_name='courselesson',
            name='work',
            field=models.CharField(blank=True, max_length=8, verbose_name='kind of work'),
        ),
        migrations.RunPython(keep_old_settings, migrations.RunPython.noop),
    ]
