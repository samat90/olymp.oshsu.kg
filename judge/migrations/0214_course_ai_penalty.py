import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0213_pyland_game'),
    ]

    operations = [
        migrations.AddField(
            model_name='course',
            name='ai_penalty',
            field=models.PositiveSmallIntegerField(default=20, validators=[django.core.validators.MaxValueValidator(100)], verbose_name='penalty for an AI-like answer, %'),
        ),
        migrations.AddField(
            model_name='course',
            name='ai_threshold',
            field=models.PositiveSmallIntegerField(default=60, validators=[django.core.validators.MaxValueValidator(100)], verbose_name='AI suspicion threshold, %'),
        ),
        migrations.AddField(
            model_name='coursework',
            name='ai_probability',
            field=models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='looks AI-written, %'),
        ),
        migrations.AddField(
            model_name='coursework',
            name='ai_original_grade',
            field=models.FloatField(blank=True, null=True, verbose_name='grade before the AI penalty'),
        ),
    ]
