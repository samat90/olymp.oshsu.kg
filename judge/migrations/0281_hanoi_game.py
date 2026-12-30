from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0280_profile_tour_version'),
    ]

    operations = [
        migrations.CreateModel(
            name='HanoiProgress',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('level', models.CharField(max_length=16, verbose_name='уровень')),
                ('stars', models.PositiveSmallIntegerField(default=1, verbose_name='звёзды')),
                ('moves', models.PositiveIntegerField(default=0, verbose_name='ходы')),
                ('code', models.TextField(blank=True, default='', verbose_name='решение')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='created')),
                ('updated', models.DateTimeField(auto_now=True, verbose_name='updated')),
                ('profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                              related_name='hanoi_progress', to='judge.profile',
                                              verbose_name='user')),
            ],
            options={
                'verbose_name': 'пройденный уровень Ханойской башни',
                'verbose_name_plural': 'Ханойская башня: пройденные уровни',
                'ordering': ['-updated', '-id'],
                'constraints': [models.UniqueConstraint(fields=('profile', 'level'), name='hanoi_progress_unique')],
            },
        ),
    ]
