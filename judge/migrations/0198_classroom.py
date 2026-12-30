from django.db import migrations, models
import django.core.validators
import django.db.models.deletion

from judge.migrations import _nav

SECTIONS = [('math', 'Математика'), ('analogy', 'Аналогии'), ('completion', 'Дополнение предложений'),
            ('reading', 'Чтение и понимание'), ('grammar', 'Практическая грамматика')]


def forward(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    _nav.add_item(items, 'classes', 'My classes', '/classes/', '^/classes')


def backward(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    _nav.remove_item(items, 'classes')


def percent(default, verbose_name, **kwargs):
    return models.PositiveSmallIntegerField(default=default, verbose_name=verbose_name,
                                            validators=[django.core.validators.MaxValueValidator(100)], **kwargs)


def thing(to, verbose_name):
    return models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+',
                             to=to, verbose_name=verbose_name)


def pk():
    return ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID'))


def fk(to, related_name, verbose_name):
    return models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name=related_name, to=to,
                             verbose_name=verbose_name)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0197_problem_hints'),
    ]

    operations = [
        migrations.CreateModel(
            name='StudyGroup',
            fields=[
                pk(),
                ('title', models.CharField(max_length=120, verbose_name='title')),
                ('subject', models.CharField(blank=True, max_length=60, verbose_name='subject')),
                ('code', models.CharField(max_length=6, unique=True, verbose_name='join code')),
                ('joining_open', models.BooleanField(default=True, verbose_name='new members may join')),
                ('is_archived', models.BooleanField(default=False, verbose_name='archived')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='created')),
                ('teacher', fk('judge.profile', 'study_groups', 'teacher')),
            ],
            options={'verbose_name': 'study class', 'verbose_name_plural': 'study classes',
                     'ordering': ['is_archived', '-created']},
        ),
        migrations.CreateModel(
            name='GroupMember',
            fields=[
                pk(),
                ('joined', models.DateTimeField(auto_now_add=True, verbose_name='joined')),
                ('is_removed', models.BooleanField(default=False, verbose_name='removed')),
                ('group', fk('judge.studygroup', 'members', 'study class')),
                ('profile', fk('judge.profile', 'group_memberships', 'user')),
            ],
            options={'verbose_name': 'class member', 'verbose_name_plural': 'class members'},
        ),
        migrations.AddConstraint(
            model_name='groupmember',
            constraint=models.UniqueConstraint(fields=('group', 'profile'), name='group_member_unique'),
        ),
        migrations.CreateModel(
            name='Homework',
            fields=[
                pk(),
                ('title', models.CharField(max_length=160, verbose_name='title')),
                ('description', models.TextField(blank=True, max_length=3000, verbose_name='description')),
                ('due', models.DateTimeField(blank=True, null=True, verbose_name='due date')),
                ('is_deleted', models.BooleanField(default=False, verbose_name='deleted by the author')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='created')),
                ('group', fk('judge.studygroup', 'homework', 'study class')),
            ],
            options={'verbose_name': 'homework', 'verbose_name_plural': 'homework',
                     'ordering': ['-created', '-id']},
        ),
        migrations.CreateModel(
            name='HomeworkItem',
            fields=[
                pk(),
                ('kind', models.CharField(choices=[('problem', 'Задача сайта'), ('deck', 'Тест по карточкам'),
                                                   ('ort', 'Раздел ОРТ'), ('lesson', 'Урок курса')],
                                          max_length=8, verbose_name='type')),
                ('order', models.PositiveSmallIntegerField(default=0, verbose_name='order')),
                ('ort_section', models.CharField(blank=True, choices=SECTIONS, max_length=10, verbose_name='section')),
                ('target', percent(100, 'pass mark, %')),
                ('homework', fk('judge.homework', 'items', 'homework')),
                ('problem', thing('judge.problem', 'problem')),
                ('deck', thing('judge.deck', 'card deck')),
                ('lesson', thing('judge.courselesson', 'lesson')),
            ],
            options={'verbose_name': 'homework task', 'verbose_name_plural': 'homework tasks',
                     'ordering': ['homework', 'order', 'id']},
        ),
        migrations.CreateModel(
            name='HomeworkMark',
            fields=[
                pk(),
                ('grade', models.PositiveSmallIntegerField(
                    blank=True, null=True, validators=[django.core.validators.MaxValueValidator(100)],
                    verbose_name='grade')),
                ('comment', models.CharField(blank=True, max_length=500, verbose_name='comment')),
                ('updated', models.DateTimeField(auto_now=True, verbose_name='updated')),
                ('homework', fk('judge.homework', 'marks', 'homework')),
                ('profile', fk('judge.profile', 'homework_marks', 'user')),
            ],
            options={'verbose_name': 'homework mark', 'verbose_name_plural': 'homework marks'},
        ),
        migrations.AddConstraint(
            model_name='homeworkmark',
            constraint=models.UniqueConstraint(fields=('homework', 'profile'), name='homework_mark_unique'),
        ),
        migrations.RunPython(forward, backward),
    ]
