import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0215_course_ai_check_everywhere'),
    ]

    operations = [
        migrations.CreateModel(
            name='ContestQuestion',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('is_announcement', models.BooleanField(default=False, verbose_name='announcement of the jury')),
                ('text', models.TextField(max_length=2000, verbose_name='question')),
                ('time', models.DateTimeField(auto_now_add=True, db_index=True, verbose_name='asked at')),
                ('answer', models.TextField(blank=True, max_length=4000, verbose_name='answer')),
                ('answer_time', models.DateTimeField(blank=True, null=True, verbose_name='answered at')),
                ('is_public', models.BooleanField(default=False, verbose_name='visible to all participants')),
                ('answered_by', models.ForeignKey(blank=True, null=True,
                                                  on_delete=django.db.models.deletion.SET_NULL,
                                                  related_name='+', to='judge.profile',
                                                  verbose_name='answered by')),
                ('author', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                             related_name='contest_questions', to='judge.profile',
                                             verbose_name='author')),
                ('contest', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                              related_name='questions', to='judge.contest',
                                              verbose_name='contest')),
                ('problem', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                              related_name='questions', to='judge.contestproblem',
                                              verbose_name='problem')),
            ],
            options={
                'verbose_name': 'contest question',
                'verbose_name_plural': 'contest questions',
                'ordering': ['-time'],
            },
        ),
    ]
