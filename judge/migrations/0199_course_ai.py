from django.db import migrations, models
import django.core.validators
import django.db.models.deletion


def pk():
    return ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID'))


def fk(to, related_name, verbose_name):
    return models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name=related_name, to=to,
                             verbose_name=verbose_name)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0198_classroom'),
    ]

    operations = [
        migrations.CreateModel(
            name='CourseAIJob',
            fields=[
                pk(),
                ('params', models.JSONField(default=dict, verbose_name='parameters')),
                ('plan', models.JSONField(blank=True, default=list, verbose_name='course plan')),
                ('status', models.CharField(choices=[('running', 'Создаётся'), ('done', 'Готово'),
                                                     ('partial', 'Готово не всё'), ('failed', 'Не удалось')],
                                            db_index=True, default='running', max_length=8, verbose_name='status')),
                ('token', models.CharField(blank=True, max_length=24, verbose_name='run token')),
                ('runs', models.PositiveSmallIntegerField(default=1, verbose_name='runs')),
                ('heartbeat', models.DateTimeField(auto_now_add=True, verbose_name='last sign of life')),
                ('created', models.DateTimeField(auto_now_add=True, db_index=True, verbose_name='created')),
                ('profile', fk('judge.profile', 'course_ai_jobs', 'user')),
                ('course', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                             related_name='ai_jobs', to='judge.course', verbose_name='course')),
            ],
            options={'verbose_name': 'AI course draft', 'verbose_name_plural': 'AI course drafts',
                     'ordering': ['-created', '-id']},
        ),
    ]
