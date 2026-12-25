from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0274_pc_app_tokens'),
    ]

    operations = [
        migrations.AddField(
            model_name='computer',
            name='mac',
            field=models.CharField(blank=True, default='', max_length=17, verbose_name='MAC-адрес'),
        ),
        migrations.AddField(
            model_name='computer',
            name='net',
            field=models.CharField(blank=True, db_index=True, default='', max_length=18, verbose_name='Сеть'),
        ),
        migrations.AddField(
            model_name='computer',
            name='wan_ip',
            field=models.CharField(blank=True, default='', max_length=45, verbose_name='Внешний адрес'),
        ),
    ]
