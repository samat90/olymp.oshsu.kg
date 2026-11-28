"""Reads the ORT question bank from scripts/content/ort and turns it into rows for the database."""
import hashlib
import importlib.util
import os
import random

from django.conf import settings

DEFAULT_DIR = os.path.join(settings.BASE_DIR, 'scripts', 'content', 'ort')
# Raise this when existing questions were corrected: load_ort then rewrites them from the files.
VERSION = 1

COMPARE_OPTIONS = {
    'ru': ['Величина в колонке А больше', 'Величина в колонке Б больше', 'Величины равны',
           'Сравнить невозможно'],
    'ky': ['А тилкесиндеги чоңдук чоңураак', 'Б тилкесиндеги чоңдук чоңураак', 'Чоңдуктар барабар',
           'Салыштыруу мүмкүн эмес'],
}
COMPARE_WORDS = {
    'ru': ('Сравните величины.', 'Колонка А', 'Колонка Б'),
    'ky': ('Чоңдуктарды салыштыргыла.', 'А тилкеси', 'Б тилкеси'),
}
COMPARE_TOPIC = {'ru': 'Сравнение величин', 'ky': 'Чоңдуктарды салыштыруу'}
ANSWERS = {'A': 0, 'B': 1, '=': 2, '?': 3}


def shuffled(key, options):
    """The options in an order that depends only on the key; the first of `options` is the right one."""
    order = list(range(len(options)))
    random.Random(hashlib.sha256(key.encode()).hexdigest()).shuffle(order)
    return [options[i] for i in order], order.index(0)


def modules(root=DEFAULT_DIR):
    for name in sorted(os.listdir(root)):
        if not name.endswith('.py'):
            continue
        spec = importlib.util.spec_from_file_location('ort_' + name[:-3], os.path.join(root, name))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        yield module


def compare_text(language, intro, left, right):
    ask, first, second = COMPARE_WORDS[language]
    lines = [ask] + ([intro] if intro else []) + ['', '%s: %s' % (first, left), '%s: %s' % (second, right)]
    return '\n'.join(lines)


def question(key, module, topic, text, options, explanation, passage=None):
    mixed, correct = shuffled(key, options)
    return {'key': key, 'language': module.LANGUAGE, 'section': module.SECTION, 'topic': topic, 'text': text,
            'options': mixed, 'correct': correct, 'explanation': explanation, 'passage': passage}


def load(root=DEFAULT_DIR):
    """(passages, questions) as plain dictionaries; every key is unique and stable."""
    passages, questions = [], []
    for module in modules(root):
        language, section = module.LANGUAGE, module.SECTION
        prefix = '%s-%s' % (language, section)
        for number, row in enumerate(getattr(module, 'COMPARE', []), 1):
            topic, intro, left, right, answer, explanation, _check = row
            questions.append({
                'key': '%s-c%03d' % (prefix, number), 'language': language, 'section': section,
                'topic': COMPARE_TOPIC[language], 'text': compare_text(language, intro, left, right),
                'options': list(COMPARE_OPTIONS[language]), 'correct': ANSWERS[answer],
                'explanation': explanation, 'passage': None,
            })
        for number, (topic, text, options, explanation) in enumerate(getattr(module, 'QUESTIONS', []), 1):
            questions.append(question('%s-%03d' % (prefix, number), module, topic, text, options, explanation))
        for number, (title, text, items) in enumerate(getattr(module, 'PASSAGES', []), 1):
            passage_key = '%s-p%02d' % (prefix, number)
            passages.append({'key': passage_key, 'language': language, 'title': title, 'text': text})
            for part, (topic, ask, options, explanation) in enumerate(items, 1):
                questions.append(question('%s-%d' % (passage_key, part), module, topic, ask, options, explanation,
                                          passage_key))
    return passages, questions
