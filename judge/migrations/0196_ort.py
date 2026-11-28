from django.db import migrations, models
import django.db.models.deletion

from judge.migrations import _nav

SECTIONS = [('math', 'Математика'), ('analogy', 'Аналогии'), ('completion', 'Дополнение предложений'),
            ('reading', 'Чтение и понимание'), ('grammar', 'Практическая грамматика')]
LANGUAGES = [('ru', 'Русский'), ('ky', 'Кыргызча')]


def forward(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    _nav.add_item(items, 'ort', 'ORT preparation', '/ort/', '^/ort')


def backward(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    _nav.remove_item(items, 'ort')


def pk():
    return ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID'))


def fk(to, related_name, verbose_name):
    return models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name=related_name, to=to,
                             verbose_name=verbose_name)


def language_field(**kwargs):
    return models.CharField(choices=LANGUAGES, default='ru', max_length=2, verbose_name='language', **kwargs)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0195_cards'),
    ]

    operations = [
        migrations.CreateModel(
            name='OrtPassage',
            fields=[
                pk(),
                ('key', models.CharField(max_length=40, unique=True, verbose_name='content key')),
                ('language', language_field()),
                ('title', models.CharField(max_length=200, verbose_name='title')),
                ('text', models.TextField(verbose_name='text')),
            ],
            options={'verbose_name': 'reading text', 'verbose_name_plural': 'reading texts',
                     'ordering': ['language', 'key']},
        ),
        migrations.CreateModel(
            name='OrtQuestion',
            fields=[
                pk(),
                ('key', models.CharField(max_length=40, unique=True, verbose_name='content key')),
                ('section', models.CharField(choices=SECTIONS, db_index=True, max_length=10, verbose_name='section')),
                ('language', language_field(db_index=True)),
                ('topic', models.CharField(blank=True, max_length=60, verbose_name='topic')),
                ('text', models.TextField(verbose_name='question')),
                ('options', models.JSONField(default=list, verbose_name='answer options')),
                ('correct', models.PositiveSmallIntegerField(verbose_name='number of the right option, from 0')),
                ('explanation', models.TextField(blank=True, verbose_name='explanation')),
                ('is_active', models.BooleanField(db_index=True, default=True, verbose_name='in use')),
                ('passage', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                              related_name='questions', to='judge.ortpassage',
                                              verbose_name='reading text')),
            ],
            options={'verbose_name': 'ORT question', 'verbose_name_plural': 'ORT questions',
                     'ordering': ['section', 'language', 'key']},
        ),
        migrations.CreateModel(
            name='OrtAttempt',
            fields=[
                pk(),
                ('kind', models.CharField(choices=[('mock', 'Пробный тест'), ('train', 'Тренировка')], max_length=5,
                                          verbose_name='type')),
                ('section', models.CharField(blank=True, choices=SECTIONS, max_length=10, verbose_name='section')),
                ('topic', models.CharField(blank=True, max_length=60, verbose_name='topic')),
                ('language', language_field()),
                ('question_ids', models.JSONField(default=list, verbose_name='question order')),
                ('answers', models.JSONField(blank=True, default=dict, verbose_name='answers')),
                ('started', models.DateTimeField(auto_now_add=True, db_index=True, verbose_name='started')),
                ('deadline', models.DateTimeField(blank=True, null=True, verbose_name='time runs out')),
                ('finished', models.DateTimeField(blank=True, null=True, verbose_name='completed')),
                ('score', models.PositiveSmallIntegerField(default=0, verbose_name='score')),
                ('total', models.PositiveSmallIntegerField(default=0, verbose_name='total')),
                ('by_section', models.JSONField(blank=True, default=dict, verbose_name='result by section')),
                ('profile', fk('judge.profile', 'ort_attempts', 'user')),
            ],
            options={'verbose_name': 'ORT attempt', 'verbose_name_plural': 'ORT attempts',
                     'ordering': ['-started', '-id']},
        ),
        migrations.CreateModel(
            name='OrtDayAnswer',
            fields=[
                pk(),
                ('date', models.DateField(verbose_name='date')),
                ('chosen', models.PositiveSmallIntegerField(verbose_name='chosen option')),
                ('is_correct', models.BooleanField(verbose_name='correct')),
                ('profile', fk('judge.profile', 'ort_day_answers', 'user')),
                ('question', fk('judge.ortquestion', '+', 'question')),
            ],
            options={'verbose_name': 'answer to the question of the day',
                     'verbose_name_plural': 'answers to the question of the day'},
        ),
        migrations.AddConstraint(
            model_name='ortdayanswer',
            constraint=models.UniqueConstraint(fields=('profile', 'date'), name='ort_day_answer_unique'),
        ),
        migrations.RunPython(forward, backward),
    ]
