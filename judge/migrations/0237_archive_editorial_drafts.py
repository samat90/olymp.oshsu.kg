"""Hidden editorial drafts for the 50 most solved archive problems, for the site admin to read and publish.

Texts live in judge/editorial_drafts/<code>.md. A draft is added only where the problem exists under the expected name
and has no editorial yet; nothing existing is changed. Drafts stay hidden until someone ticks «public visibility».
"""
import json
from pathlib import Path

from django.db import migrations
from django.utils import timezone

DRAFTS = Path(__file__).resolve().parent.parent / 'editorial_drafts'


def _same_name(a, b):
    return ' '.join(a.split()).casefold() == ' '.join(b.split()).casefold()


def drafts():
    if not (DRAFTS / 'problems.json').exists():  # the texts are kept outside the repository
        return
    names = json.loads((DRAFTS / 'problems.json').read_text(encoding='utf-8'))
    for code, name in sorted(names.items()):
        yield code, name, (DRAFTS / f'{code}.md').read_text(encoding='utf-8')


def add(apps, schema_editor):
    Problem = apps.get_model('judge', 'Problem')
    Solution = apps.get_model('judge', 'Solution')
    now = timezone.now()
    for code, name, content in drafts():
        problem = Problem.objects.filter(code=code).first()
        if problem is None or not _same_name(problem.name, name):
            continue
        if Solution.objects.filter(problem=problem).exists():
            continue
        Solution.objects.create(problem=problem, is_public=False, publish_on=now, content=content)


def remove(apps, schema_editor):
    Solution = apps.get_model('judge', 'Solution')
    for code, name, content in drafts():
        Solution.objects.filter(problem__code=code, is_public=False, content=content).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0236_examattempt_plan'),
    ]

    operations = [
        migrations.RunPython(add, remove),
    ]
