from django.db import migrations, models
import django.db.models.deletion

from judge.migrations import _nav


def forward(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    _nav.add_item(items, 'badges', 'Achievements', '/achievements/', '^/achievements')


def backward(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    _nav.remove_item(items, 'badges')


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0193_daily_problem'),
    ]

    operations = [
        migrations.CreateModel(
            name='UserAchievement',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.CharField(max_length=24, verbose_name='achievement')),
                ('earned', models.DateTimeField(auto_now_add=True, verbose_name='earned')),
                ('seen', models.BooleanField(default=False, verbose_name='shown to the user')),
                ('profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                              related_name='achievements', to='judge.profile', verbose_name='user')),
            ],
            options={
                'verbose_name': 'user achievement',
                'verbose_name_plural': 'user achievements',
                'ordering': ['-earned', '-id'],
            },
        ),
        migrations.CreateModel(
            name='StudyStats',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('xp', models.PositiveIntegerField(db_index=True, default=0, verbose_name='experience')),
                ('data', models.JSONField(blank=True, default=dict, verbose_name='parameters')),
                ('updated', models.DateTimeField(auto_now=True, verbose_name='updated')),
                ('profile', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                                 related_name='study_stats', to='judge.profile',
                                                 verbose_name='user')),
            ],
            options={
                'verbose_name': 'study statistics',
                'verbose_name_plural': 'study statistics',
            },
        ),
        migrations.AddConstraint(
            model_name='userachievement',
            constraint=models.UniqueConstraint(fields=('profile', 'key'), name='user_achievement_unique'),
        ),
        migrations.RunPython(forward, backward),
    ]
