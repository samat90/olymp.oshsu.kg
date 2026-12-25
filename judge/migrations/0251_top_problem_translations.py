import json
import os

from django.conf import settings
from django.core.cache import cache
from django.core.cache.utils import make_template_fragment_key
from django.db import migrations

# Kyrgyz and English statements of the 100 most solved problems, by problem code.
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'problem_translations_top100.json')


def load(path=DATA):
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def add_translations(apps, schema_editor, data=None):
    """Add the missing translations; a translation that is already there is left as it is."""
    from judge.signals import EFFECTIVE_MATH_ENGINES
    Problem = apps.get_model('judge', 'Problem')
    ProblemTranslation = apps.get_model('judge', 'ProblemTranslation')
    if data is None:
        data = load()
    problems = dict(Problem.objects.filter(code__in=list(data)).values_list('code', 'id'))
    existing = set(ProblemTranslation.objects.filter(problem_id__in=problems.values())
                   .values_list('problem_id', 'language'))
    created = []
    for code, languages in sorted(data.items()):
        pk = problems.get(code)
        if pk is None:
            continue
        for language, text in sorted(languages.items()):
            if (pk, language) in existing:
                continue
            created.append(ProblemTranslation(problem_id=pk, language=language,
                                              name=text['name'], description=text['description']))
    ProblemTranslation.objects.bulk_create(created)
    # The rendered statements are cached for a day.
    keys = []
    for pk in {translation.problem_id for translation in created}:
        for language, _ in settings.LANGUAGES:
            keys.append('generated-meta-problem:%s:%d' % (language, pk))
            keys.extend(make_template_fragment_key('problem_html', (pk, engine, language))
                        for engine in EFFECTIVE_MATH_ENGINES)
    if keys:
        cache.delete_many(keys)
    print('  problem translations added: %d' % len(created))


class Migration(migrations.Migration):
    dependencies = [('judge', '0250_site_cleanup')]
    operations = [migrations.RunPython(add_translations, migrations.RunPython.noop)]
