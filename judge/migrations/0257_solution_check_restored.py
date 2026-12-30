from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0256_course_pass_mark'),
    ]

    operations = [
        migrations.AddField(
            model_name='solutioncheck',
            name='restored',
            field=models.PositiveSmallIntegerField(default=0, verbose_name='points given back, percent'),
        ),
    ]
