import re

from django.db import migrations, models

from judge.migrations import _nav


def delete_card_rows(apps, schema_editor):
    """Rows outside the card tables that belong to the former section."""
    alias = schema_editor.connection.alias
    apps.get_model('judge', 'HomeworkItem').objects.using(alias).filter(kind='deck').delete()
    apps.get_model('judge', 'UserAchievement').objects.using(alias).filter(key__in=('cards50', 'cards500')).delete()
    items = apps.get_model('judge', 'NavigationBar').objects.using(alias)
    _nav.remove_item(items, 'cards')
    for parent in items.filter(regex__contains='cards'):
        parent.regex = re.sub(r'\|cards(?=[|)])|(?<=\()cards\|', '', parent.regex)
        parent.save(update_fields=['regex'])


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0270_january_olympiad_problems'),
    ]

    operations = [
        migrations.RunPython(delete_card_rows, migrations.RunPython.noop),
        migrations.RemoveField(model_name='homeworkitem', name='deck'),
        migrations.RemoveField(model_name='homeworkitem', name='first_only'),
        migrations.RemoveField(model_name='homeworkitem', name='min_questions'),
        migrations.AlterField(
            model_name='homeworkitem',
            name='kind',
            field=models.CharField(choices=[('problem', 'Задача сайта'), ('lesson', 'Урок курса'), ('exam', 'Тест')],
                                   max_length=8, verbose_name='type'),
        ),
        migrations.DeleteModel(name='DeckResult'),
        migrations.DeleteModel(name='CardState'),
        migrations.DeleteModel(name='Card'),
        migrations.DeleteModel(name='Deck'),
    ]
