from django.db import migrations

# A copy, so that the migration keeps its meaning whatever happens to judge/utils/topic_rules.py.
TOPICS = (
    ('Обход графа', 'Обход в ширину и в глубину'),
    ('Кратчайшие пути', 'Кратчайшие пути'),
    ('Деревья', 'Деревья'),
    ('Два указателя', 'Два указателя'),
    ('Префиксные суммы', 'Префиксные суммы'),
    ('Перебор', 'Перебор и рекурсия'),
    ('Битовые операции', 'Битовые операции'),
    ('Стек и очередь', 'Стек и очередь'),
    ('Хеши строк', 'Хеши строк'),
    ('Моделирование', 'Моделирование'),
    ('Конструктив', 'Конструктивные задачи'),
)


def add_topics(apps, schema_editor):
    """Adds the detailed topics, then adds to archive problems the ones that their name or statement clearly
    point to (judge/utils/topic_rules.py). Only adds: no topic or problem topic is changed or removed."""
    from judge.utils.topic_rules import suggest_topics
    ProblemType = apps.get_model('judge', 'ProblemType')
    Problem = apps.get_model('judge', 'Problem')
    types = {}
    for key, full_name in TOPICS:
        types[key], _ = ProblemType.objects.get_or_create(name=key, defaults={'full_name': full_name})
    added = 0
    for problem in Problem.objects.only('id', 'name', 'description').prefetch_related('types').iterator(chunk_size=200):
        have = {t.name for t in problem.types.all()}
        new = [types[key] for key in suggest_topics(problem.name, problem.description) if key not in have]
        if new:
            problem.types.add(*new)
            added += 1
    print('  problems with added topics: %d' % added)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0220_institution_old_names'),
    ]

    operations = [
        migrations.RunPython(add_topics, migrations.RunPython.noop, elidable=True),
    ]
