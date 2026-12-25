from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0202_uchitelya_pictures'),
    ]

    operations = [
        migrations.CreateModel(
            name='TeacherProblem',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('is_deleted', models.BooleanField(default=False, verbose_name='deleted by the author')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='created')),
                ('updated', models.DateTimeField(auto_now=True, verbose_name='updated')),
                ('problem', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                                 related_name='teacher_record', to='judge.problem',
                                                 verbose_name='problem')),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                            related_name='teacher_problems', to='judge.profile',
                                            verbose_name='teacher')),
            ],
            options={'verbose_name': 'teacher problem', 'verbose_name_plural': 'teacher problems',
                     'ordering': ['-created', '-id']},
        ),
    ]
