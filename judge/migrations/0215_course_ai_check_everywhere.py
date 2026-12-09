from django.db import migrations, models


def enable(apps, schema_editor):
    """Written work is checked in every course from now on; a teacher may switch it off for their own."""
    apps.get_model('judge', 'Course').objects.using(schema_editor.connection.alias).update(ai_check=True)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0214_course_ai_penalty'),
    ]

    operations = [
        migrations.AlterField(
            model_name='course',
            name='ai_check',
            field=models.BooleanField(default=True, verbose_name='AI checks written work'),
        ),
        migrations.RunPython(enable, migrations.RunPython.noop),
    ]
