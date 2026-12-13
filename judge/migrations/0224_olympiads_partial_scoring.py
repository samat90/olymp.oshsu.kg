from django.db import migrations, transaction


def to_legacy_ioi(apps, schema_editor):
    """The monthly and training olympiads move from IOI 2016 to IOI (pre-2016) scoring.

    Their problems have no batches, so IOI 2016 scored each problem by its worst test. Olympiads that have
    already finished keep their results; the others are switched and their tables are recomputed.
    """
    from django.utils import timezone

    # Recalculation needs the contest format code, so the real models are used.
    from judge.models import Contest, ContestParticipation

    contests = list(Contest.objects.filter(format_name='ioi16', tags__name__in=('monthly', 'training'))
                    .filter(end_time__gt=timezone.now()).distinct())
    for contest in contests:
        Contest.objects.filter(id=contest.id).update(format_name='ioi')
        for participation in ContestParticipation.objects.filter(contest_id=contest.id):
            try:
                with transaction.atomic():
                    participation.recompute_results()
            except Exception as e:  # the table can be rebuilt from the admin later
                print('  contest %s: results not recomputed (%s)' % (contest.key, e))


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0223_blog_olympiads_post'),
    ]

    operations = [
        migrations.RunPython(to_legacy_ioi, migrations.RunPython.noop),
    ]
