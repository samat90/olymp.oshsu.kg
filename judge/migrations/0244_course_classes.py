# Course teachers and the course of a class.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("judge", "0243_osh_schools"),
    ]

    operations = [
        migrations.AddField(
            model_name="course",
            name="teachers",
            field=models.ManyToManyField(
                blank=True,
                related_name="taught_courses",
                to="judge.profile",
                verbose_name="teachers",
            ),
        ),
        migrations.AddField(
            model_name="studygroup",
            name="course",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="study_groups",
                to="judge.course",
                verbose_name="course",
            ),
        ),
    ]
