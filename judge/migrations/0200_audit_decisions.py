from django.db import migrations, models


def keep_names(apps, schema_editor):
    """Certificates issued earlier keep the name they show now. Only empty fields are filled."""
    enrollments = apps.get_model('judge', 'CourseEnrollment').objects.using(schema_editor.connection.alias)
    found = enrollments.filter(certificate_name='', certificate_code__isnull=False) \
        .values_list('id', 'profile__user__last_name', 'profile__user__first_name')
    for pk, last, first in found.iterator():
        name = ' '.join(part for part in ((last or '').strip(), (first or '').strip()) if part)[:200]
        if name:
            enrollments.filter(id=pk).update(certificate_name=name)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0199_course_ai'),
    ]

    operations = [
        migrations.AddField(
            model_name='courseenrollment',
            name='certificate_name',
            field=models.CharField(blank=True, max_length=200, verbose_name='name on the certificate'),
        ),
        migrations.AddField(
            model_name='homeworkitem',
            name='first_only',
            field=models.BooleanField(default=False, verbose_name='only the first attempt counts'),
        ),
        migrations.AddField(
            model_name='homeworkitem',
            name='min_questions',
            field=models.PositiveSmallIntegerField(default=0, verbose_name='questions in a whole test'),
        ),
        migrations.AddField(
            model_name='deckresult',
            name='nonce',
            field=models.CharField(blank=True, max_length=24, null=True, unique=True, verbose_name='test number'),
        ),
        migrations.RunPython(keep_names, migrations.RunPython.noop),
    ]
