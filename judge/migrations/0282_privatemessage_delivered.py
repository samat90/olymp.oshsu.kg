from django.db import migrations, models
from django.db.models.functions import Coalesce


def old_messages_delivered(apps, schema_editor):
    PrivateMessage = apps.get_model('judge', 'PrivateMessage')
    PrivateMessage.objects.update(delivered_at=Coalesce('read_at', 'created'))


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0281_hanoi_game'),
    ]

    operations = [
        migrations.AddField(
            model_name='privatemessage',
            name='delivered_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Доставлено'),
        ),
        migrations.RunPython(old_messages_delivered, migrations.RunPython.noop),
    ]
