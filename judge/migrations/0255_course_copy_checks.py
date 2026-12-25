import django.db.models.deletion
from django.db import migrations, models

DEFAULTS = {
    'cheat_caps': '50,50,0',
    'cheat_similar': '80',
    'cheat_chars_per_second': '3',
    'cheat_time_min_length': '80',
    'cheat_code_chars_per_second': '2',
    'cheat_code_similar': '90',
}


def add_settings(apps, schema_editor):
    """The thresholds of the copy checks, so that the admin can change them; existing values stay."""
    config = apps.get_model('judge', 'MiscConfig')
    for key, value in DEFAULTS.items():
        if not config.objects.filter(key=key).exists():
            config.objects.create(key=key, value=value)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0254_delete_first_answer_attempts'),
    ]

    operations = [
        migrations.AddField(
            model_name='courseenrollment',
            name='revoked_certificates',
            field=models.JSONField(blank=True, default=list, verbose_name='revoked certificates'),
        ),
        migrations.CreateModel(
            name='ProblemOpen',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('opened', models.DateTimeField(auto_now_add=True, verbose_name='opened')),
                ('problem', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+',
                                              to='judge.problem', verbose_name='problem')),
                ('profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+',
                                              to='judge.profile', verbose_name='user')),
            ],
            options={'unique_together': {('profile', 'problem')}},
        ),
        migrations.CreateModel(
            name='SolutionCheck',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('signals', models.JSONField(blank=True, null=True, verbose_name='input signals')),
                ('level', models.PositiveSmallIntegerField(db_index=True, default=0, verbose_name='suspicion level')),
                ('why', models.JSONField(blank=True, default=dict, verbose_name='reasons')),
                ('cleared', models.BooleanField(default=False, verbose_name='cleared by a teacher')),
                ('cleared_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name='+', to='judge.profile', verbose_name='cleared by')),
                ('submission', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                                    related_name='cheat_check', to='judge.submission',
                                                    verbose_name='submission')),
            ],
        ),
        migrations.RunPython(add_settings, migrations.RunPython.noop),
    ]
