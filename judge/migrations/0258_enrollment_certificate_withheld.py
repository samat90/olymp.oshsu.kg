from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0257_solution_check_restored'),
    ]

    operations = [
        migrations.AddField(
            model_name='courseenrollment',
            name='certificate_withheld',
            field=models.BooleanField(default=False, verbose_name='certificate withheld'),
        ),
    ]
