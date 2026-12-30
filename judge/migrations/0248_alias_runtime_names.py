from django.db import migrations


class Migration(migrations.Migration):
    """Names of two models, shown in the admin in the selected language. Nothing changes in the database."""

    dependencies = [
        ('judge', '0247_topic_names'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='problemcodealias',
            options={'verbose_name': 'problem code alias', 'verbose_name_plural': 'problem code aliases'},
        ),
        migrations.AlterModelOptions(
            name='runtimeversion',
            options={'verbose_name': 'runtime version', 'verbose_name_plural': 'runtime versions'},
        ),
    ]
