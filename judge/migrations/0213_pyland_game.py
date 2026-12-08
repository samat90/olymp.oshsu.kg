from django.db import migrations, models
from django.db.models import F, Max
import django.db.models.deletion

import judge.models.games


def add_link(apps, schema_editor):
    """The "Games" menu item right after "Learning" (the menu is ordered by tree)."""
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    if items.filter(key='games').exists():
        return
    before = items.filter(key__in=('learn', 'courses'), parent=None).order_by('tree_id').last()
    if before is None:
        tree_id = (items.aggregate(m=Max('tree_id'))['m'] or 0) + 1
        order = tree_id
    else:
        tree_id = before.tree_id + 1
        order = before.order
        items.filter(tree_id__gte=tree_id).update(tree_id=F('tree_id') + 1)
    items.create(order=order, key='games', label='Games', path='/games/', regex='^/games',
                 lft=1, rght=2, tree_id=tree_id, level=0)


def remove_link(apps, schema_editor):
    apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias).filter(key='games').delete()


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0212_course_rules'),
    ]

    operations = [
        migrations.CreateModel(
            name='PyLandProgress',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('level', models.CharField(max_length=8, verbose_name='уровень')),
                ('stars', models.PositiveSmallIntegerField(default=1, verbose_name='звёзды')),
                ('code', models.TextField(blank=True, default='', verbose_name='решение')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='created')),
                ('updated', models.DateTimeField(auto_now=True, verbose_name='updated')),
                ('profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                              related_name='pyland_progress', to='judge.profile',
                                              verbose_name='user')),
            ],
            options={
                'verbose_name': 'пройденный уровень ПитонЛенда',
                'verbose_name_plural': 'ПитонЛенд: пройденные уровни',
                'ordering': ['-updated', '-id'],
            },
        ),
        migrations.CreateModel(
            name='PyLandProject',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.CharField(default=judge.models.games.new_project_key, max_length=12, unique=True,
                                         verbose_name='ключ ссылки')),
                ('title', models.CharField(max_length=60, verbose_name='название')),
                ('code', models.TextField(blank=True, default='', verbose_name='программа')),
                ('hero', models.CharField(default='cat', max_length=8, verbose_name='герой')),
                ('background', models.CharField(default='meadow', max_length=12, verbose_name='фон')),
                ('is_public', models.BooleanField(default=False, verbose_name='в галерее')),
                ('is_hidden', models.BooleanField(default=False, verbose_name='скрыт модератором')),
                ('is_deleted', models.BooleanField(default=False, verbose_name='deleted by the author')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='created')),
                ('updated', models.DateTimeField(auto_now=True, verbose_name='updated')),
                ('author', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                             related_name='pyland_projects', to='judge.profile',
                                             verbose_name='author')),
            ],
            options={
                'verbose_name': 'проект ПитонЛенда',
                'verbose_name_plural': 'ПитонЛенд: проекты',
                'ordering': ['-updated', '-id'],
            },
        ),
        migrations.AddIndex(
            model_name='pylandproject',
            index=models.Index(fields=['is_public', 'is_deleted', '-updated'], name='pyland_gallery_idx'),
        ),
        migrations.AddConstraint(
            model_name='pylandprogress',
            constraint=models.UniqueConstraint(fields=('profile', 'level'), name='pyland_progress_unique'),
        ),
        migrations.RunPython(add_link, remove_link),
    ]
