"""One list of AI keys: the Gemini and Groq keys saved on the page "Mail, Google and AI" move into the table, as keys
of the site's owner tried first, and leave the secrets file. Every key can be switched off for generation or for
checks."""
import os

from django.conf import settings
from django.db import migrations, models

SITE_OWNER = next(iter(getattr(settings, 'OLYMP_SITE_OWNERS', ())), '')
# provider, name, setting of the key, its name in the secrets file, setting of the model, its MiscConfig key
FILE_KEYS = (
    ('gemini', 'Google', 'QUIZ_AI_GEMINI_KEY', 'ai_gemini_key', 'QUIZ_AI_GEMINI_MODEL', 'ai_gemini_model'),
    ('groq', 'Groq', 'QUIZ_AI_GROQ_KEY', 'ai_groq_key', 'QUIZ_AI_GROQ_MODEL', 'ai_groq_model'),
)


def move_file_keys(apps, schema_editor):
    from judge.utils import site_secrets
    AIKey = apps.get_model('judge', 'AIKey')
    Profile = apps.get_model('judge', 'Profile')
    MiscConfig = apps.get_model('judge', 'MiscConfig')
    stored = site_secrets.load()

    def value(setting, name):
        found = getattr(settings, setting, None) or os.environ.get(setting) or stored.get(name) or \
            MiscConfig.objects.filter(key=name).values_list('value', flat=True).first()
        return str(found or '').strip()

    owner = Profile.objects.filter(user__username=SITE_OWNER).first()
    moved = []
    for provider, name, key_setting, key_name, model_setting, model_name in FILE_KEYS:
        key = value(key_setting, key_name)
        if not key:
            continue
        moved.append(key_name)
        if any(row.key == key for row in AIKey.objects.filter(provider=provider)):
            continue
        AIKey.objects.create(provider=provider, key=key, model=value(model_setting, model_name)[:120], owner=owner,
                             note=name, priority=0)
    if any(stored.get(name) for name in moved):
        try:
            site_secrets.save({name: item for name, item in stored.items() if name not in moved})
        except (OSError, TypeError):
            pass  # the keys stay in the file too; judge/utils/quiz_ai.py skips the ones already in the list


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0260_ai_keys_roles_activity'),
    ]

    operations = [
        migrations.AddField(
            model_name='aikey',
            name='for_checks',
            field=models.BooleanField(default=True, help_text='Работы курсов и ответы тестов.',
                                      verbose_name='Проверка'),
        ),
        migrations.AddField(
            model_name='aikey',
            name='for_generation',
            field=models.BooleanField(default=True, help_text='Викторины, курсы и вопросы тестов.',
                                      verbose_name='Генерация'),
        ),
        migrations.RunPython(move_file_keys, migrations.RunPython.noop),
    ]
