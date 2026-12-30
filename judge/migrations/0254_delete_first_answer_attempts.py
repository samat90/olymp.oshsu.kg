import json

from django.db import migrations

from judge.utils.attempt_reset import first_right_blocks


def forwards(apps, schema_editor):
    """Deletes the attempts of the tests whose right answers all stood first, then counts again what they gave."""
    block_model = apps.get_model('judge', 'CourseBlock')
    attempts = apps.get_model('judge', 'CourseAttempt').objects \
        .filter(block_id__in=first_right_blocks(block_model, apps.get_model('judge', 'CourseOption')))
    enrollment_ids = sorted(set(attempts.values_list('enrollment_id', flat=True)))
    deleted = attempts.count()
    if not deleted:
        return
    tests = attempts.values('block_id').distinct().count()
    attempts.delete()
    # The site's own code counts progress, certificates and achievements; it runs only when there was something
    # to delete, which a new database never has.
    from judge.utils.attempt_reset import recount
    changed = recount(enrollment_ids)
    # What was done, for the record (admin: configuration items).
    apps.get_model('judge', 'MiscConfig').objects.create(key='first_answer_reset', value=json.dumps(
        dict(changed, attempts=deleted, tests=tests), sort_keys=True))
    print('\n  Deleted %d attempts of %d tests (%d learners): %d courses no longer finished, %d certificates '
          'taken back, %d achievements removed' % (deleted, tests, changed['learners'], changed['courses_unfinished'],
                                                   changed['certificates'], changed['achievements']))


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0253_spread_right_answers'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop, elidable=True),
    ]
