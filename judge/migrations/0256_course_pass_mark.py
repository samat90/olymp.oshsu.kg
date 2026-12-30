import django.core.validators
from django.db import migrations, models


def pass_mark(apps, schema_editor):
    """Regular courses: a certificate for every required lesson and at least 60% of the points."""
    Course = apps.get_model('judge', 'Course')
    for course in Course.objects.filter(kind=''):
        grading = dict(course.grading) if isinstance(course.grading, dict) else {}
        grading.pop('need_lessons', None)
        Course.objects.filter(id=course.id).update(pass_percent=60, grading=grading)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0255_course_copy_checks'),
    ]

    operations = [
        migrations.AlterField(
            model_name='course',
            name='pass_percent',
            field=models.PositiveSmallIntegerField(default=60, validators=[django.core.validators.MaxValueValidator(100)],
                                                   verbose_name='pass mark, %'),
        ),
        migrations.RunPython(pass_mark, migrations.RunPython.noop),
    ]
