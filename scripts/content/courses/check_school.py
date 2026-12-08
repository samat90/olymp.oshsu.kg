"""Checks a school course folder: questions, python examples, «Что выведет» answers, pictures.

    python3 scripts/content/courses/check_school.py informatika8
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
FENCE = re.compile(r'```python\n(.*?)```', re.S)
PICTURE = re.compile(r'!\[[^\]]*\]\(/static/([^)\s]+)\)')
BANNED = re.compile(r'Иванов|Петров|\bПетя\b|\bВася\b|\$[^$\n]+\$')
WINDOWED = ('turtle', 'tkinter')


def load(folder):
    base = {}
    with open(os.path.join(HERE, '_dsl.py'), encoding='utf-8') as f:
        exec(compile(f.read(), '_dsl.py', 'exec'), base)
    modules = []
    for name in sorted(os.listdir(folder)):
        if re.fullmatch(r'm[0-9]+\.py', name):
            scope = dict(base)
            with open(os.path.join(folder, name), encoding='utf-8') as f:
                exec(compile(f.read(), name, 'exec'), scope)
            modules.append((name, scope['MODULE']))
    return modules


def run(code):
    """(output, error) of a program; programs that read input get a few numbers."""
    if any(name in code for name in WINDOWED):
        try:
            compile(code, 'example', 'exec')
        except SyntaxError as error:
            return '', str(error)
        return '', ''
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'a.py')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(code)
        try:
            done = subprocess.run([sys.executable, '-I', '-X', 'utf8', path], cwd=folder, capture_output=True,
                                  timeout=20, input=b'5\n' * 200)
        except subprocess.TimeoutExpired:
            return '', 'timeout'
    error = done.stderr.decode('utf-8', 'replace').strip().splitlines()
    return done.stdout.decode('utf-8', 'replace'), error[-1] if done.returncode and error else ''


def normal(text):
    return ' '.join(str(text).split()).lower()


def check_question(q, where, problems):
    options = q['options']
    answers = q['answer'] if isinstance(q['answer'], list) else [q['answer']]
    kind = q.get('type', 'single')
    if any(not 0 <= a < len(options) for a in answers):
        problems.append('%s: answer index out of range' % where)
        return
    if kind in ('single', 'multi') and len({normal(o) for o in options}) != len(options):
        problems.append('%s: repeated options' % where)
    if any(len(str(o)) > 300 for o in options):
        problems.append('%s: option longer than 300' % where)
    if q.get('code') and q['text'].startswith('Что выведет'):
        output, error = run(q['code'])
        accepted = options if kind == 'text' else [options[a] for a in answers]
        if error:
            problems.append('%s: code fails: %s' % (where, error))
        elif normal(output) not in {normal(a) for a in accepted}:
            problems.append('%s: output is %r, accepted %r' % (where, output, accepted))


def check(name):
    folder = os.path.join(HERE, name)
    problems, lessons, periods = [], 0, {}
    for filename, module in load(folder):
        periods[module['period']] = periods.get(module['period'], 0) + len(module['lessons'])
        for n, lesson in enumerate(module['lessons'], 1):
            lessons += 1
            where = '%s lesson %d «%s»' % (filename, n, lesson['title'])
            for block in lesson['blocks']:
                text = block.get('text', '')
                if BANNED.search(text):
                    problems.append('%s: banned text %r' % (where, BANNED.search(text).group(0)))
                for code in FENCE.findall(text):
                    error = run(code)[1]
                    # An example of a mistake says so in a comment.
                    if error and '# ошибка' not in code.lower():
                        problems.append('%s: example fails: %s' % (where, error))
                for picture in PICTURE.findall(text):
                    if not os.path.isfile(os.path.join(ROOT, 'resources', picture)):
                        problems.append('%s: no picture %s' % (where, picture))
                for qn, q in enumerate(block.get('questions', []), 1):
                    check_question(q, '%s question %d' % (where, qn), problems)
    for line in problems:
        print(line)
    print('%s: %d lessons, by quarter %s, %d problems found' % (name, lessons, dict(sorted(periods.items())),
                                                                len(problems)))
    return not problems


if __name__ == '__main__':
    sys.exit(0 if check(sys.argv[1]) else 1)
