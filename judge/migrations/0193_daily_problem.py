from django.db import migrations, models
import django.db.models.deletion

from judge.migrations import _nav


def forward(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    if _nav.make_learning_menu(items) is not None:
        _nav.add_item(items, 'daily', 'Daily problem', '/daily/', '^/daily')


def backward(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    _nav.remove_item(items, 'daily')


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0192_quiz_stats_video'),
    ]

    operations = [
        migrations.CreateModel(
            name='DailyProblem',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('date', models.DateField(unique=True, verbose_name='date')),
                ('is_manual', models.BooleanField(default=True, verbose_name='chosen by an administrator')),
                ('problem', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+',
                                              to='judge.problem', verbose_name='problem')),
            ],
            options={
                'verbose_name': 'daily problem',
                'verbose_name_plural': 'daily problems',
                'ordering': ['-date'],
            },
        ),
        migrations.CreateModel(
            name='DailyActivity',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('date', models.DateField(verbose_name='date')),
                ('source', models.CharField(choices=[('problem', 'daily problem'), ('question', 'daily question')],
                                            default='problem', max_length=8, verbose_name='source')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='created')),
                ('profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                              related_name='daily_activity', to='judge.profile',
                                              verbose_name='user')),
            ],
            options={
                'verbose_name': 'day of a streak',
                'verbose_name_plural': 'days of streaks',
                'ordering': ['-date'],
            },
        ),
        migrations.AddConstraint(
            model_name='dailyactivity',
            constraint=models.UniqueConstraint(fields=('profile', 'date'), name='daily_activity_unique'),
        ),
        migrations.RunPython(forward, backward),
    ]
