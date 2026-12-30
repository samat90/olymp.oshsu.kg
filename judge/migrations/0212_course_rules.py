from django.db import migrations, models


SAME_AS_DEFAULT = {'pass_percent': 0, 'shuffle': False, 'show_answers': True}


def lift_limits(apps, schema_editor):
    """Attempts are not limited any more, and a test follows its course unless it really differs: values equal to
    the default are dropped as well. A real pass mark of a test, attempts of learners and their progress stay."""
    CourseBlock = apps.get_model('judge', 'CourseBlock')
    for block in CourseBlock.objects.filter(type='test').iterator():
        if not isinstance(block.data, dict):
            continue
        data = {key: value for key, value in block.data.items()
                if key != 'attempts' and not (key in SAME_AS_DEFAULT and value == SAME_AS_DEFAULT[key])}
        if data != block.data:
            block.data = data
            block.save(update_fields=['data'])


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0211_ai_usage'),
    ]

    operations = [
        migrations.AddField(
            model_name='course',
            name='options',
            field=models.JSONField(blank=True, default=dict, verbose_name='settings'),
        ),
        migrations.AddField(
            model_name='coursemodule',
            name='rules',
            field=models.JSONField(blank=True, default=dict, verbose_name='test rules'),
        ),
        migrations.AddField(
            model_name='courselesson',
            name='rules',
            field=models.JSONField(blank=True, default=dict, verbose_name='test rules'),
        ),
        migrations.RunPython(lift_limits, migrations.RunPython.noop),
    ]
