"""Keys of language models for every user (judge/utils/ai_pool.py), the developers' accounts (judge/utils/roles.py)
and the activity log that nobody can change or delete (judge/models/activity.py)."""
import django.core.validators
import django.db.models.deletion
import judge.models.profile
from django.conf import settings
from django.db import migrations, models


DEVELOPERS = tuple(getattr(settings, 'OLYMP_DEVELOPERS', ()))

READ_ONLY_SQL = """
CREATE OR REPLACE FUNCTION judge_activitylog_read_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'the activity log is read only';
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS judge_activitylog_read_only ON judge_activitylog;
CREATE TRIGGER judge_activitylog_read_only BEFORE UPDATE OR DELETE ON judge_activitylog
    FOR EACH ROW EXECUTE FUNCTION judge_activitylog_read_only();
"""
DROP_SQL = """
DROP TRIGGER IF EXISTS judge_activitylog_read_only ON judge_activitylog;
DROP FUNCTION IF EXISTS judge_activitylog_read_only();
"""


def read_only(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        schema_editor.execute(READ_ONLY_SQL)


def writable(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        schema_editor.execute(DROP_SQL)


def developers_full_rights(apps, schema_editor):
    User = apps.get_model('auth', 'User')
    User.objects.filter(username__in=DEVELOPERS).update(is_superuser=True, is_staff=True, is_active=True)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0259_studexpo_open'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='aikey',
            name='base_url',
            field=models.URLField(
                blank=True,
                help_text='Только для своего адреса, например https://example.com/v1',
                max_length=300,
                verbose_name='Адрес',
            ),
        ),
        migrations.AddField(
            model_name='aikey',
            name='blocked_until',
            field=models.DateTimeField(
                blank=True, null=True, verbose_name='Отдыхает до'
            ),
        ),
        migrations.AddField(
            model_name='aikey',
            name='created',
            field=models.DateTimeField(
                auto_now_add=True, null=True, verbose_name='Добавлен'
            ),
        ),
        migrations.AddField(
            model_name='aikey',
            name='shared',
            field=models.BooleanField(
                default=False,
                help_text='Ключ можно использовать для проверки работ и материалов сайта.',
                verbose_name='Для проверки работ сайта',
            ),
        ),
        migrations.AlterField(
            model_name='aikey',
            name='daily_limit',
            field=models.PositiveIntegerField(
                blank=True,
                help_text='Пусто: без лимита.',
                null=True,
                verbose_name='requests a day',
            ),
        ),
        migrations.AlterField(
            model_name='aikey',
            name='key',
            field=judge.models.profile.EncryptedNullCharField(
                max_length=300, null=True, verbose_name='key'
            ),
        ),
        migrations.AlterField(
            model_name='aikey',
            name='model',
            field=models.CharField(
                blank=True,
                help_text='Пусто: модель по умолчанию для провайдера.',
                max_length=120,
                verbose_name='model',
            ),
        ),
        migrations.AlterField(
            model_name='aikey',
            name='owner',
            field=models.ForeignKey(
                blank=True,
                help_text='Пусто: общий ключ сайта.',
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='ai_keys',
                to='judge.profile',
                verbose_name='Владелец',
            ),
        ),
        migrations.AlterField(
            model_name='aikey',
            name='provider',
            field=models.CharField(
                choices=[
                    ('gemini', 'Google Gemini'),
                    ('groq', 'Groq'),
                    ('openai', 'OpenAI'),
                    ('anthropic', 'Anthropic'),
                    ('deepseek', 'DeepSeek'),
                    ('mistral', 'Mistral'),
                    ('openrouter', 'OpenRouter'),
                    ('nvidia', 'NVIDIA'),
                    ('custom', 'Свой адрес (OpenAI-совместимый)'),
                ],
                max_length=10,
                verbose_name='provider',
            ),
        ),
        migrations.CreateModel(
            name='ActivityLog',
            fields=[
                (
                    'id',
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name='ID',
                    ),
                ),
                ('username', models.CharField(max_length=150, verbose_name='Логин')),
                (
                    'level',
                    models.CharField(
                        choices=[
                            ('teacher', 'Преподаватель'),
                            ('superuser', 'Суперпользователь'),
                            ('developer', 'Разработчик'),
                        ],
                        max_length=10,
                        verbose_name='Уровень',
                    ),
                ),
                (
                    'action',
                    models.CharField(
                        choices=[
                            ('create', 'Создал'),
                            ('update', 'Изменил'),
                            ('delete', 'Удалил'),
                            ('view', 'Открыл'),
                        ],
                        max_length=6,
                        verbose_name='Действие',
                    ),
                ),
                ('model', models.CharField(max_length=60, verbose_name='Что')),
                (
                    'object_id',
                    models.CharField(blank=True, max_length=40, verbose_name='Номер'),
                ),
                (
                    'object_repr',
                    models.CharField(blank=True, max_length=200, verbose_name='Объект'),
                ),
                (
                    'fields',
                    models.CharField(blank=True, max_length=400, verbose_name='Поля'),
                ),
                (
                    'path',
                    models.CharField(
                        blank=True, max_length=200, verbose_name='Страница'
                    ),
                ),
                (
                    'ip',
                    models.GenericIPAddressField(
                        blank=True, null=True, verbose_name='IP'
                    ),
                ),
                (
                    'time',
                    models.DateTimeField(
                        auto_now_add=True, db_index=True, verbose_name='Время'
                    ),
                ),
                (
                    'user',
                    models.ForeignKey(
                        db_constraint=False,
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name='activity',
                        to=settings.AUTH_USER_MODEL,
                        verbose_name='Пользователь',
                    ),
                ),
            ],
            options={
                'verbose_name': 'Действие',
                'verbose_name_plural': 'Журнал действий',
                'ordering': ['-time', '-id'],
                'indexes': [
                    models.Index(
                        fields=['username', '-time'], name='activity_user_time'
                    )
                ],
            },
        ),
        migrations.RunPython(read_only, writable),
        migrations.RunPython(developers_full_rights, migrations.RunPython.noop),
    ]
