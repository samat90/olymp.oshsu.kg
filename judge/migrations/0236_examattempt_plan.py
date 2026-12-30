from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0235_ai_suspicion_levels'),
    ]

    operations = [
        migrations.AddField(
            model_name='examattempt',
            name='plan',
            field=models.JSONField(blank=True, default=dict, verbose_name='adaptive plan'),
        ),
    ]
