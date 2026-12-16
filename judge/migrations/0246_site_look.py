# How the site looks: colours of the menu bar, the footer and the accent, the garland and the snow.

import django.core.validators
from django.db import migrations, models


def color():
    return [django.core.validators.RegexValidator("^#[0-9a-fA-F]{6}$", "Цвет в виде #1e3a5f.")]


class Migration(migrations.Migration):

    dependencies = [
        ("judge", "0245_site_theme"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="sitetheme",
            options={"verbose_name": "Оформление сайта", "verbose_name_plural": "Оформление сайта"},
        ),
        migrations.AlterField(
            model_name="sitetheme",
            name="mode",
            field=models.CharField(choices=[("auto", "По датам каждый год"), ("on", "Всегда включена"),
                                            ("off", "Выключена")],
                                   default="auto", max_length=4, verbose_name="Режим"),
        ),
        migrations.AddField(
            model_name="sitetheme",
            name="header_color",
            field=models.CharField(blank=True, max_length=7, validators=color(), verbose_name="Цвет шапки"),
        ),
        migrations.AddField(
            model_name="sitetheme",
            name="footer_color",
            field=models.CharField(blank=True, max_length=7, validators=color(), verbose_name="Цвет футера"),
        ),
        migrations.AddField(
            model_name="sitetheme",
            name="accent_color",
            field=models.CharField(blank=True, max_length=7, validators=color(), verbose_name="Цвет акцента"),
        ),
        migrations.AddField(
            model_name="sitetheme",
            name="garland",
            field=models.BooleanField(default=True, verbose_name="Гирлянда"),
        ),
        migrations.AddField(
            model_name="sitetheme",
            name="snow",
            field=models.BooleanField(default=True, verbose_name="Снег"),
        ),
    ]
