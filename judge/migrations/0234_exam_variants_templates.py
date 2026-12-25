import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0233_exam_reminders_timing'),
    ]

    operations = [
        migrations.AddField(
            model_name='examattempt',
            name='variant_no',
            field=models.PositiveSmallIntegerField(default=0, verbose_name='variant number'),
        ),
        migrations.CreateModel(
            name='ExamTemplate',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=80, verbose_name='title')),
                ('kind', models.CharField(default='control', max_length=12, verbose_name='kind')),
                ('mode', models.CharField(choices=[('self', 'Самостоятельно'), ('live', 'Вживую на занятии')],
                                          default='self', max_length=6, verbose_name='mode')),
                ('settings', models.JSONField(blank=True, default=dict, verbose_name='settings')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='created')),
                ('author', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                             related_name='exam_templates', to='judge.profile',
                                             verbose_name='author')),
            ],
            options={
                'verbose_name': 'test template',
                'verbose_name_plural': 'test templates',
                'ordering': ['title', 'id'],
            },
        ),
    ]
