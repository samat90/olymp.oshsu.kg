import json
import os

from django.conf import settings
from django.core.cache import cache
from django.core.cache.utils import make_template_fragment_key
from django.db import migrations
from django.utils import timezone

# The open olympiad of January 2027. Its third problem was put into another contest (СЫНАК, 19 December 2026)
# and seen there before the olympiad: it leaves the olympiad for the public archive, and the new third problem
# (problemsets/monthly202701/jantablo) is added by the problem set import. The other six problems get their
# Kyrgyz and English statements.
CONTEST = 'monthly202701'
SHOWN_EARLY = 'Стрелки часов на башне'
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'monthly202701_translations.json')


def load(path=DATA):
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def clear_problem_cache(ids):
    from judge.signals import EFFECTIVE_MATH_ENGINES
    keys = []
    for pk in ids:
        for language, _ in settings.LANGUAGES:
            keys.append('generated-meta-problem:%s:%d' % (language, pk))
            keys.extend(make_template_fragment_key('problem_html', (pk, engine, language))
                        for engine in EFFECTIVE_MATH_ENGINES)
    if keys:
        cache.delete_many(keys)


def take_out_shown_problem(apps, now):
    Contest = apps.get_model('judge', 'Contest')
    ContestProblem = apps.get_model('judge', 'ContestProblem')
    Problem = apps.get_model('judge', 'Problem')
    Solution = apps.get_model('judge', 'Solution')
    contest = Contest.objects.filter(key=CONTEST).first()
    problem = Problem.objects.filter(name=SHOWN_EARLY).first()
    if contest is None or problem is None or contest.start_time <= now:
        return []
    if not ContestProblem.objects.filter(contest=contest, problem=problem).delete()[0]:
        return []
    problem.is_public = True
    problem.is_listed = True
    problem.is_organization_private = False
    if problem.date is None:
        problem.date = now
    problem.save(update_fields=['is_public', 'is_listed', 'is_organization_private', 'date'])
    Solution.objects.filter(problem=problem, publish_on__gt=now).update(publish_on=now)
    print('  %s: "%s" moved to the archive' % (CONTEST, SHOWN_EARLY))
    return [problem.id]


def add_translations(apps, data):
    """Add the missing translations by problem name; a translation that is already there is left as it is."""
    Problem = apps.get_model('judge', 'Problem')
    ProblemTranslation = apps.get_model('judge', 'ProblemTranslation')
    problems = dict(Problem.objects.filter(name__in=list(data)).values_list('name', 'id'))
    existing = set(ProblemTranslation.objects.filter(problem_id__in=problems.values())
                   .values_list('problem_id', 'language'))
    created = []
    for name, languages in sorted(data.items()):
        pk = problems.get(name)
        if pk is None:
            continue
        for language, text in sorted(languages.items()):
            if (pk, language) not in existing:
                created.append(ProblemTranslation(problem_id=pk, language=language,
                                                  name=text['name'], description=text['description']))
    ProblemTranslation.objects.bulk_create(created)
    print('  %s: problem translations added: %d' % (CONTEST, len(created)))
    return {translation.problem_id for translation in created}


def forward(apps, schema_editor, data=None, now=None):
    now = now or timezone.now()
    changed = set(take_out_shown_problem(apps, now))
    changed |= add_translations(apps, load() if data is None else data)
    clear_problem_cache(changed)


class Migration(migrations.Migration):
    dependencies = [('judge', '0269_forms_no_review_without_marks')]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
