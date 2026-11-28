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
        ('judge', '0196_ort'),
    ]

    operations = [
        migrations.CreateModel(
            name='ProblemHint',
            fields=[
                pk(),
                ('kind', models.CharField(choices=[('hint', 'Подсказка'), ('analysis', 'Разбор')], default='hint',
                                          max_length=8, verbose_name='type')),
                ('order', models.PositiveSmallIntegerField(default=0, verbose_name='order')),
                ('text', models.TextField(max_length=20000, verbose_name='text')),
                ('after_fails', models.PositiveSmallIntegerField(
                    default=3, validators=[django.core.validators.MinValueValidator(0),
                                           django.core.validators.MaxValueValidator(100)],
                    verbose_name='opens after unsuccessful submissions')),
                ('after_minutes', models.PositiveIntegerField(
                    blank=True, null=True, validators=[django.core.validators.MaxValueValidator(43200)],
                    verbose_name='or this many minutes after the first submission')),
                ('problem', fk('judge.problem', 'hints', 'problem')),
            ],
            options={'verbose_name': 'problem hint', 'verbose_name_plural': 'problem hints',
                     'ordering': ['problem', 'kind', 'order', 'id']},
        ),
        migrations.CreateModel(
            name='HintView',
            fields=[
                pk(),
                ('opened', models.DateTimeField(auto_now_add=True, verbose_name='opened')),
                ('hint', fk('judge.problemhint', 'views', 'problem hint')),
                ('profile', fk('judge.profile', 'hint_views', 'user')),
            ],
            options={'verbose_name': 'opened hint', 'verbose_name_plural': 'opened hints'},
        ),
        migrations.AddConstraint(
            model_name='hintview',
            constraint=models.UniqueConstraint(fields=('profile', 'hint'), name='hint_view_unique'),
        ),
    ]
