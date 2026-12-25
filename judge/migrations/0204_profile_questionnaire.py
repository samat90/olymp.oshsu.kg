from django.db import migrations, models


def char(name, length, label):
    return migrations.AddField(
        model_name='profile', name=name,
        field=models.CharField(blank=True, default='', max_length=length, verbose_name=label),
    )


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0203_teacher_problems'),
    ]

    operations = [
        migrations.AddField(
            model_name='profile', name='birth_date',
            field=models.DateField(blank=True, null=True, verbose_name='Дата рождения'),
        ),
        char('city', 64, 'Город'),
        char('country', 64, 'Страна'),
        char('institution', 128, 'Школа или университет'),
        char('grade', 32, 'Класс или курс'),
        char('faculty', 128, 'Факультет'),
        char('phone', 32, 'Телефон'),
        char('whatsapp', 32, 'WhatsApp'),
        char('telegram', 40, 'Telegram'),
        char('instagram', 40, 'Instagram'),
        char('vk', 40, 'ВКонтакте'),
        char('github', 40, 'GitHub'),
        char('codeforces', 40, 'Codeforces'),
        migrations.AddField(
            model_name='profile', name='website',
            field=models.URLField(blank=True, default='', verbose_name='Сайт'),
        ),
        migrations.AddField(
            model_name='profile', name='privacy',
            field=models.JSONField(blank=True, default=dict, verbose_name='Видимость данных анкеты'),
        ),
    ]
