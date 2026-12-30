from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0279_hosting_node'),
    ]

    operations = [
        migrations.AddField(
            model_name='profile',
            name='tour_version',
            field=models.PositiveSmallIntegerField(default=0, verbose_name='Тур по сайту пройден'),
        ),
    ]
