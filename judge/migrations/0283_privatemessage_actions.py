import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0282_privatemessage_delivered'),
    ]

    operations = [
        migrations.AddField(
            model_name='privatemessage',
            name='reply_to',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='+', to='judge.privatemessage', verbose_name='Ответ на'),
        ),
        migrations.AddField(
            model_name='privatemessage',
            name='forwarded',
            field=models.BooleanField(default=False, verbose_name='Пересланное'),
        ),
        migrations.AddField(
            model_name='privatemessage',
            name='edited_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Изменено'),
        ),
        migrations.AddField(
            model_name='privatemessage',
            name='deleted_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Удалено у всех'),
        ),
        migrations.AddField(
            model_name='privatemessage',
            name='hidden_by_sender',
            field=models.BooleanField(default=False, verbose_name='Удалено у отправителя'),
        ),
        migrations.AddField(
            model_name='privatemessage',
            name='hidden_by_recipient',
            field=models.BooleanField(default=False, verbose_name='Удалено у получателя'),
        ),
        migrations.AddField(
            model_name='privatemessage',
            name='changed',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Последнее изменение'),
        ),
    ]
