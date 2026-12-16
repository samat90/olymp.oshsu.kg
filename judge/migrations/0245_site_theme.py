# The New Year decorations: by dates every year, always on or off (one row, edited on the administrator's page).

from django.db import migrations, models


def create_row(apps, schema_editor):
    SiteTheme = apps.get_model('judge', 'SiteTheme')
    if not SiteTheme.objects.exists():
        SiteTheme.objects.create()


class Migration(migrations.Migration):

    dependencies = [
        ("judge", "0244_course_classes"),
    ]

    operations = [
        migrations.CreateModel(
            name="SiteTheme",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("mode", models.CharField(choices=[("auto", "По датам каждый год"), ("on", "Всегда включена"),
                                                   ("off", "Выключена")],
                                          default="auto", max_length=4, verbose_name="Новогодняя тема")),
                ("start_day", models.PositiveSmallIntegerField(choices=[(i, i) for i in range(1, 32)], default=15,
                                                               verbose_name="С (день)")),
                ("start_month", models.PositiveSmallIntegerField(choices=[(i, i) for i in range(1, 13)], default=12,
                                                                 verbose_name="С (месяц)")),
                ("end_day", models.PositiveSmallIntegerField(choices=[(i, i) for i in range(1, 32)], default=10,
                                                             verbose_name="По (день)")),
                ("end_month", models.PositiveSmallIntegerField(choices=[(i, i) for i in range(1, 13)], default=1,
                                                               verbose_name="По (месяц)")),
            ],
            options={
                "verbose_name": "Тема сайта",
                "verbose_name_plural": "Тема сайта",
            },
        ),
        migrations.RunPython(create_row, migrations.RunPython.noop),
    ]
