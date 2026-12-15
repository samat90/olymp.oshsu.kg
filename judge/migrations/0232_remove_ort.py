from django.db import migrations, models


def delete_ort_rows(apps, schema_editor):
    """Rows outside the ORT tables that belong to the former section."""
    apps.get_model('judge', 'HomeworkItem').objects.filter(kind='ort').delete()
    apps.get_model('judge', 'UserAchievement').objects.filter(key__in=('ort1', 'ort10')).delete()
    Profile = apps.get_model('judge', 'Profile')
    for profile in Profile.objects.filter(teacher_rights__contains=['ort']):
        profile.teacher_rights = [right for right in profile.teacher_rights if right != 'ort']
        profile.save(update_fields=['teacher_rights'])


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0231_ai_keys_out_of_database'),
    ]

    operations = [
        migrations.RunPython(delete_ort_rows, migrations.RunPython.noop),
        migrations.RemoveField(model_name='homeworkitem', name='ort_section'),
        migrations.AlterField(
            model_name='homeworkitem',
            name='kind',
            field=models.CharField(choices=[('problem', 'Задача сайта'), ('deck', 'Тест по карточкам'),
                                            ('lesson', 'Урок курса'), ('exam', 'Тест')],
                                   max_length=8, verbose_name='type'),
        ),
        migrations.DeleteModel(name='OrtDayAnswer'),
        migrations.DeleteModel(name='OrtAttempt'),
        migrations.DeleteModel(name='OrtQuestion'),
        migrations.DeleteModel(name='OrtPassage'),
        migrations.DeleteModel(name='OrtSection'),
    ]
