from django.db import migrations


class Migration(migrations.Migration):
    # Its data was written into the database of the site once; a new database gets it from the site's admin.
    dependencies = [
        ('judge', '0227_private_messages'),
    ]

    operations = [
        migrations.RunPython(migrations.RunPython.noop, migrations.RunPython.noop),
    ]
