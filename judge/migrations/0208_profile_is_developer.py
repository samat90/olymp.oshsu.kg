from django.conf import settings
from django.db import migrations, models

CREATOR = next(iter(getattr(settings, 'OLYMP_SITE_OWNERS', ())), '')


def mark_developer(apps, schema_editor):
    apps.get_model('judge', 'Profile').objects.filter(user__username=CREATOR).update(is_developer=True)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0207_course_grading'),
    ]

    operations = [
        migrations.AddField(
            model_name='profile',
            name='is_developer',
            field=models.BooleanField(default=False, help_text='Значок разработчика сайта рядом с именем.',
                                      verbose_name='Разработчик'),
        ),
        migrations.RunPython(mark_developer, migrations.RunPython.noop),
    ]
