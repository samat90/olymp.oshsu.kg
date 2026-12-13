from django.conf import settings
from django.core.cache import cache
from django.core.cache.utils import make_template_fragment_key
from django.db import migrations

WRONG = '^°'


def fix(apps, schema_editor):
    """$90^\\circ$ became `90^°` in the statements: the converter left the caret before the degree sign."""
    from judge.signals import EFFECTIVE_MATH_ENGINES
    Problem = apps.get_model('judge', 'Problem')
    ProblemTranslation = apps.get_model('judge', 'ProblemTranslation')
    changed = set()
    for problem in Problem.objects.filter(description__contains=WRONG).only('id', 'description'):
        Problem.objects.filter(pk=problem.pk).update(description=problem.description.replace(WRONG, '°'))
        changed.add(problem.pk)
    for translation in ProblemTranslation.objects.filter(description__contains=WRONG).only(
            'id', 'problem_id', 'description'):
        ProblemTranslation.objects.filter(pk=translation.pk).update(
            description=translation.description.replace(WRONG, '°'))
        changed.add(translation.problem_id)
    # The rendered statements are cached for a day.
    keys = []
    for pk in changed:
        for language, _ in settings.LANGUAGES:
            keys.append('generated-meta-problem:%s:%d' % (language, pk))
            keys.extend(make_template_fragment_key('problem_html', (pk, engine, language))
                        for engine in EFFECTIVE_MATH_ENGINES)
    if keys:
        cache.delete_many(keys)
    print('  statements with a degree sign fixed: %d' % len(changed))


class Migration(migrations.Migration):
    dependencies = [('judge', '0224_olympiads_partial_scoring')]
    operations = [migrations.RunPython(fix, migrations.RunPython.noop)]
