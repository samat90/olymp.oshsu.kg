"""Detailed problem topics and the rules that suggest them from a problem's name and statement."""
import re

# Topics added to the fourteen general ones of migration 0171 (key, name shown on the site).
DETAILED_TOPICS = (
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

# (topic key, where to look: 'name' or 'text' for the name and the statement, patterns). Each pattern is a
# regular expression that must start a word. Words that often appear in a story without meaning the method
# ("дерево") are looked for in the name only; "очередь" is not looked for at all.
RULES = (
    ('Обход графа', 'text', ('обход в ширину', 'обход в глубину', 'поиск в ширину', 'поиск в глубину',
                             'bfs', 'dfs', 'компонент связности', 'компоненты связности')),
    ('Обход графа', 'name', ('лабиринт', 'компонент', 'связност', 'обход')),
    ('Кратчайшие пути', 'text', ('дейкстр', 'флойд', 'беллман', 'кратчайший путь', 'кратчайшего пути',
                                 'кратчайшие пути', 'кратчайших путей')),
    ('Деревья', 'name', (r'дерев(о|а|у|ом|е|ья|ьев|ьям|ьями|ьях)\b',)),
    ('Деревья', 'text', ('подвешенное дерево', 'корень дерева', 'корнем в вершине')),
    ('Два указателя', 'text', ('два указателя', 'двух указателей', 'двумя указателями')),
    ('Префиксные суммы', 'text', ('префиксн',)),
    ('Префиксные суммы', 'name', ('префикс',)),
    ('Перебор', 'text', ('перебор', 'рекурси', 'все перестановки', 'все подмножества')),
    ('Перебор', 'name', ('перестановк', 'подмножеств', 'рекурси', 'перебор')),
    # Not "xor" in the statement: olympiad statements use it to encode online queries.
    ('Битовые операции', 'text', (r'битов\w* (маск|операц|сдвиг)',)),
    ('Битовые операции', 'name', ('битов', r'бит\b', 'xor')),
    ('Стек и очередь', 'text', (r'стек(а|е|у|ом|и|ов)?\b', 'скобочн')),
    ('Стек и очередь', 'name', ('скобк', 'скобочн', r'стек(а|е|у|ом|и|ов)?\b')),
    ('Хеши строк', 'text', ('хеш', 'хэш')),
    ('Моделирование', 'text', ('смоделируйте', 'промоделируйте', 'симулируйте')),
    ('Моделирование', 'name', ('моделир', 'симуляц')),
    ('Конструктив', 'name', ('конструкт',)),
    ('Конструктив', 'text', ('постройте любой', 'выведите любой пример', 'выведите любую подходящую')),
)

_SPACES = re.compile(r'\s+')
_RULES = tuple((topic, where, re.compile('|'.join(r'\b(?:%s)' % stem for stem in stems)))
               for topic, where, stems in RULES)


def _plain(text):
    return _SPACES.sub(' ', (text or '').lower().replace('ё', 'е'))


def suggest_topics(name, text):
    """Detailed topic keys suggested for a problem, in the order of DETAILED_TOPICS."""
    name, text = _plain(name), _plain(text)
    found = set()
    for topic, where, pattern in _RULES:
        if pattern.search(name if where == 'name' else name + ' ' + text):
            found.add(topic)
    return [key for key, _ in DETAILED_TOPICS if key in found]
