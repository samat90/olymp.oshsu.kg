from django.db import migrations
from django.utils import timezone

# The olympiads of January–June 2027 get new problem sets; the problems they had leave them and stay hidden.
CONTESTS = ['monthly2027%02d' % month for month in range(1, 7)]


def forward(apps, schema_editor, now=None):
    now = now or timezone.now()
    Contest = apps.get_model('judge', 'Contest')
    ContestProblem = apps.get_model('judge', 'ContestProblem')
    Problem = apps.get_model('judge', 'Problem')
    for contest in Contest.objects.filter(key__in=CONTESTS, start_time__gt=now):
        rows = ContestProblem.objects.filter(contest=contest)
        ids = list(rows.values_list('problem_id', flat=True))
        if not ids:
            continue
        rows.delete()
        Problem.objects.filter(id__in=ids).update(is_public=False)
        print('  %s: %d problems taken out' % (contest.key, len(ids)))


class Migration(migrations.Migration):
    dependencies = [('judge', '0276_cosmos_game')]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
