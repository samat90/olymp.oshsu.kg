from django.db import migrations, models
import django.db.models.deletion

import judge.models.games


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0275_computer_wake'),
    ]

    operations = [
        migrations.CreateModel(
            name='CosmosProgress',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('mission', models.CharField(max_length=8, verbose_name='миссия')),
                ('stars', models.PositiveSmallIntegerField(default=1, verbose_name='звёзды')),
                ('code', models.TextField(blank=True, default='', verbose_name='решение')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='created')),
                ('updated', models.DateTimeField(auto_now=True, verbose_name='updated')),
                ('profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                              related_name='cosmos_progress', to='judge.profile',
                                              verbose_name='user')),
            ],
            options={
                'verbose_name': 'пройденная миссия Кода Вселенной',
                'verbose_name_plural': 'Код Вселенной: пройденные миссии',
                'ordering': ['-updated', '-id'],
            },
        ),
        migrations.CreateModel(
            name='CosmosProject',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.CharField(default=judge.models.games.new_project_key, max_length=12, unique=True,
                                         verbose_name='ключ ссылки')),
                ('title', models.CharField(max_length=60, verbose_name='название')),
                ('code', models.TextField(blank=True, default='', verbose_name='программа')),
                ('level', models.PositiveSmallIntegerField(default=1, verbose_name='уровень')),
                ('is_public', models.BooleanField(default=False, verbose_name='в галерее')),
                ('is_hidden', models.BooleanField(default=False, verbose_name='скрыт модератором')),
                ('is_deleted', models.BooleanField(default=False, verbose_name='deleted by the author')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='created')),
                ('updated', models.DateTimeField(auto_now=True, verbose_name='updated')),
                ('author', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                             related_name='cosmos_projects', to='judge.profile',
                                             verbose_name='author')),
            ],
            options={
                'verbose_name': 'проект Кода Вселенной',
                'verbose_name_plural': 'Код Вселенной: проекты',
                'ordering': ['-updated', '-id'],
            },
        ),
        migrations.CreateModel(
            name='CosmosExplored',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('names', models.JSONField(blank=True, default=list, verbose_name='объекты')),
                ('view', models.JSONField(blank=True, default=dict, verbose_name='вид')),
                ('updated', models.DateTimeField(auto_now=True, verbose_name='updated')),
                ('profile', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                                 related_name='cosmos_explored', to='judge.profile',
                                                 verbose_name='user')),
            ],
            options={
                'verbose_name': 'исследованное в Коде Вселенной',
                'verbose_name_plural': 'Код Вселенной: исследованное',
            },
        ),
        migrations.AddIndex(
            model_name='cosmosproject',
            index=models.Index(fields=['is_public', 'is_deleted', '-updated'], name='cosmos_gallery_idx'),
        ),
        migrations.AddConstraint(
            model_name='cosmosprogress',
            constraint=models.UniqueConstraint(fields=('profile', 'mission'), name='cosmos_progress_unique'),
        ),
    ]
