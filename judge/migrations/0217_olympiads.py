from django.db import migrations
from django.utils import timezone


def create(apps, schema_editor):
    """Blanks of the monthly olympiads for half a year ahead (hidden until they have problems) and the
    training olympiads from the archive. Nothing existing is changed; on an empty database (tests) the
    training olympiads are simply not created."""
    from judge.utils import olympiads
    models = {name: apps.get_model('judge', name)
              for name in ('Contest', 'ContestTag', 'ContestProblem', 'Problem', 'Profile')}
    now = timezone.now()
    olympiads.ensure_monthly(models['Contest'], models['ContestTag'], models['Profile'], now)
    olympiads.ensure_training(models['Contest'], models['ContestTag'], models['ContestProblem'],
                              models['Problem'], models['Profile'], now)


class Migration(migrations.Migration):
    dependencies = [('judge', '0216_contest_question')]

    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
