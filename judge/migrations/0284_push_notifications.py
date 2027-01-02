import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0283_privatemessage_actions'),
    ]

    operations = [
        migrations.CreateModel(
            name='PushKey',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('private_pem', models.TextField()),
                ('public_key', models.CharField(max_length=120)),
                ('created', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'verbose_name': 'Ключ push-уведомлений',
                'verbose_name_plural': 'Ключи push-уведомлений',
            },
        ),
        migrations.AddField(
            model_name='profile',
            name='notify_sounds',
            field=models.BooleanField(default=True, verbose_name='Звуки сообщений и уведомлений'),
        ),
        migrations.CreateModel(
            name='PushSubscription',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('endpoint', models.CharField(max_length=1000, unique=True, verbose_name='Адрес')),
                ('p256dh', models.CharField(max_length=200)),
                ('auth', models.CharField(max_length=64)),
                ('language', models.CharField(default='ru', max_length=8, verbose_name='Язык')),
                ('user_agent', models.CharField(blank=True, default='', max_length=255, verbose_name='Браузер')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='Создано')),
                ('last_sent', models.DateTimeField(blank=True, null=True, verbose_name='Последняя отправка')),
                ('profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                              related_name='push_subscriptions', to='judge.profile',
                                              verbose_name='Кому')),
            ],
            options={
                'verbose_name': 'Подписка на push-уведомления',
                'verbose_name_plural': 'Подписки на push-уведомления',
            },
        ),
    ]
