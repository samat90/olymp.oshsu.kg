from django.db import migrations, models


class Migration(migrations.Migration):
    """One scale of AI suspicion for courses and tests (judge/utils/ai_suspicion.py) in place of the course's own
    penalty and threshold, and the input signals of written answers."""

    dependencies = [
        ('judge', '0234_exam_variants_templates'),
    ]

    operations = [
        migrations.RemoveField(model_name='course', name='ai_penalty'),
        migrations.RemoveField(model_name='course', name='ai_threshold'),
        migrations.RemoveField(model_name='examanswer', name='ai_generated'),
        migrations.AddField(
            model_name='coursework', name='ai_level',
            field=models.PositiveSmallIntegerField(default=0, verbose_name='AI suspicion level'),
        ),
        migrations.AddField(
            model_name='coursework', name='signals',
            field=models.JSONField(blank=True, default=dict, verbose_name='input signals'),
        ),
        migrations.AddField(
            model_name='examanswer', name='ai_level',
            field=models.PositiveSmallIntegerField(default=0, verbose_name='AI suspicion level'),
        ),
        migrations.AddField(
            model_name='examanswer', name='ai_probability',
            field=models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='looks AI-written, %'),
        ),
        migrations.AddField(
            model_name='examanswer', name='signals',
            field=models.JSONField(blank=True, default=dict, verbose_name='input signals'),
        ),
    ]
