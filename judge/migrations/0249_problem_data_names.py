from django.db import migrations


class Migration(migrations.Migration):
    """Names of two more models, shown in the admin in the selected language. Nothing changes in the database."""

    dependencies = [
        ('judge', '0248_alias_runtime_names'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='problemdata',
            options={'verbose_name': 'problem data', 'verbose_name_plural': 'problem data'},
        ),
        migrations.AlterModelOptions(
            name='problemtestcase',
            options={'verbose_name': 'problem test case', 'verbose_name_plural': 'problem test cases'},
        ),
    ]
