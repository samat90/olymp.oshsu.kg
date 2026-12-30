from django.db import migrations, models
import django.db.models.deletion


def add_sections(apps, schema_editor):
    """The sections the site started with: their keys are already used by questions, attempts and homework."""
    OrtSection = apps.get_model('judge', 'OrtSection')
    rows = (('math', 'Математика', 20), ('analogy', 'Аналогии', 10), ('completion', 'Дополнение предложений', 10),
            ('reading', 'Чтение и понимание', 10), ('grammar', 'Практическая грамматика', 15))
    for order, (key, title, mock_count) in enumerate(rows, 1):
        OrtSection.objects.get_or_create(key=key, defaults={'title_ru': title, 'order': order * 10,
                                                            'mock_count': mock_count})


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0200_audit_decisions'),
    ]

    operations = [
        migrations.CreateModel(
            name='OrtSection',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.CharField(max_length=10, unique=True, verbose_name='content key')),
                ('title_ru', models.CharField(max_length=80, verbose_name='title in Russian')),
                ('title_ky', models.CharField(blank=True, max_length=80, verbose_name='title in Kyrgyz')),
                ('title_en', models.CharField(blank=True, max_length=80, verbose_name='title in English')),
                ('order', models.PositiveSmallIntegerField(default=0, verbose_name='order')),
                ('mock_count', models.PositiveSmallIntegerField(default=10, verbose_name='questions in the mock test')),
                ('is_hidden', models.BooleanField(default=False, verbose_name='hidden')),
                ('is_deleted', models.BooleanField(default=False, verbose_name='deleted')),
            ],
            options={
                'verbose_name': 'ORT section',
                'verbose_name_plural': 'ORT sections',
                'ordering': ['order', 'id'],
            },
        ),
        migrations.AddField(
            model_name='ortpassage',
            name='author',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='judge.profile', verbose_name='author'),
        ),
        migrations.AddField(
            model_name='ortpassage',
            name='edited_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='edited on the site'),
        ),
        migrations.AddField(
            model_name='ortpassage',
            name='edited_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='judge.profile', verbose_name='edited by'),
        ),
        migrations.AddField(
            model_name='ortpassage',
            name='is_deleted',
            field=models.BooleanField(db_index=True, default=False, verbose_name='deleted'),
        ),
        migrations.AddField(
            model_name='ortquestion',
            name='author',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='judge.profile', verbose_name='author'),
        ),
        migrations.AddField(
            model_name='ortquestion',
            name='edited_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='edited on the site'),
        ),
        migrations.AddField(
            model_name='ortquestion',
            name='edited_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='judge.profile', verbose_name='edited by'),
        ),
        migrations.AddField(
            model_name='ortquestion',
            name='is_deleted',
            field=models.BooleanField(db_index=True, default=False, verbose_name='deleted'),
        ),
        migrations.AddField(
            model_name='ortquestion',
            name='verified_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='checked by a teacher at'),
        ),
        migrations.AddField(
            model_name='ortquestion',
            name='verified_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='judge.profile', verbose_name='checked by'),
        ),
        migrations.AlterField(
            model_name='homeworkitem',
            name='ort_section',
            field=models.CharField(blank=True, max_length=10, verbose_name='section'),
        ),
        migrations.AlterField(
            model_name='ortattempt',
            name='kind',
            field=models.CharField(choices=[('mock', 'Пробный тест'), ('train', 'Тренировка'), ('fix', 'Работа над ошибками'), ('weak', 'Слабые темы')], max_length=5, verbose_name='type'),
        ),
        migrations.AlterField(
            model_name='ortattempt',
            name='section',
            field=models.CharField(blank=True, max_length=10, verbose_name='section'),
        ),
        migrations.AlterField(
            model_name='ortquestion',
            name='section',
            field=models.CharField(db_index=True, max_length=10, verbose_name='section'),
        ),
        migrations.RunPython(add_sections, migrations.RunPython.noop),
    ]
