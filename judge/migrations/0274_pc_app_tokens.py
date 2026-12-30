import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0273_computer_group_access'),
    ]

    operations = [
        migrations.CreateModel(
            name='PcAppToken',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.CharField(max_length=64, unique=True)),
                ('name', models.CharField(blank=True, default='', max_length=64, verbose_name='Компьютер')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='Создан')),
                ('last_used', models.DateTimeField(blank=True, null=True, verbose_name='Последний вход')),
                ('profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='pc_app_tokens',
                                              to='judge.profile', verbose_name='Преподаватель')),
            ],
            options={
                'verbose_name': 'Вход программы учителя',
                'verbose_name_plural': 'Входы программы учителя',
            },
        ),
    ]
