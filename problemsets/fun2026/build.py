#!/usr/bin/env python3
"""Тесты для задач набора fun2026 (чистый Python, работает и на сервере, и на ноутбуке).

В папке задачи:
    problem.json  название, ограничение времени, сложность, темы
    statement.md  условие; {{sample N}} заменяется примером из samples/N.in
    gen.py        python3 gen.py K: K = 1..10 тесты (от малых к большим), K > 10 маленькие случайные для сверки
    sol.py        эталонное решение (stdin -> stdout)
    brute.py      медленное решение, сверяется с эталоном на малых тестах и на случайной мелочи
    samples/N.in  примеры из условия

    python3 build.py [slug ...] [--no-stress] [--no-brute] [--names]

Результат: build/<slug>/{manifest.json, statement.md, tests/NN.in|out} для manage.py import_problemset.
--names пишет names.txt (slug<TAB>название): по нему сервер видит, каких задач ещё нет на сайте.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
NL, TAB = chr(10), chr(9)
STRESS = 60


def run(folder, script, data=b'', args=(), timeout=300):
    t0 = time.time()
    res = subprocess.run([sys.executable, os.path.join(folder, script)] + list(args), input=data,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if res.returncode:
        raise RuntimeError('%s/%s упала: %s' % (os.path.basename(folder), script, res.stderr.decode()[-600:]))
    return res.stdout, time.time() - t0


def same(a, b):
    return a.split() == b.split()


def slugs():
    return sorted(d for d in os.listdir(ROOT) if os.path.exists(os.path.join(ROOT, d, 'problem.json')))


def build(slug, out, stress=True, brute=True):
    folder = os.path.join(ROOT, slug)
    meta = json.load(open(os.path.join(folder, 'problem.json'), encoding='utf-8'))
    has_brute = brute and os.path.exists(os.path.join(folder, 'brute.py'))
    sdir = os.path.join(folder, 'samples')
    samples = sorted(os.listdir(sdir), key=lambda f: int(f.split('.')[0])) if os.path.isdir(sdir) else []
    sample_out = {}
    for f in samples:
        data = open(os.path.join(sdir, f), 'rb').read()
        ans, _ = run(folder, 'sol.py', data)
        if has_brute:
            other, _ = run(folder, 'brute.py', data)
            if not same(ans.decode(), other.decode()):
                raise RuntimeError('%s: brute не сошёлся на примере %s' % (slug, f))
        sample_out[f.split('.')[0]] = (data.decode(), ans.decode())
    if has_brute and stress:
        for k in range(11, 11 + STRESS):
            data, _ = run(folder, 'gen.py', b'', [str(k)])
            a, _ = run(folder, 'sol.py', data)
            b, _ = run(folder, 'brute.py', data)
            if not same(a.decode(), b.decode()):
                raise RuntimeError('%s: сверка k=%d не сошлась\n%s\nsol=%r\nbrute=%r' % (slug, k, data.decode(), a[:200], b[:200]))
    dest = os.path.join(out, slug)
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(os.path.join(dest, 'tests'), exist_ok=True)
    cases, seen, worst = [], set(), 0.0
    for k in range(1, 11):
        data, _ = run(folder, 'gen.py', b'', [str(k)])
        h = hashlib.sha1(data).hexdigest()
        if h in seen:
            raise RuntimeError('%s: тест %d повторяет прежний' % (slug, k))
        seen.add(h)
        ans, spent = run(folder, 'sol.py', data)
        worst = max(worst, spent)
        if has_brute and len(data) <= 3000:
            try:
                other, _ = run(folder, 'brute.py', data, timeout=20)
                if not same(ans.decode(), other.decode()):
                    raise RuntimeError('%s: brute не сошёлся на тесте %d' % (slug, k))
            except subprocess.TimeoutExpired:
                pass
        name = '%02d' % k
        data = data.replace(b'\r', b'')
        open(os.path.join(dest, 'tests', name + '.in'), 'wb').write(data)
        open(os.path.join(dest, 'tests', name + '.out'), 'wb').write(ans.replace(b'\r', b''))
        cases.append({'group': 0, 'in': name + '.in', 'out': name + '.out', 'size': len(data) + len(ans)})

    text = open(os.path.join(folder, 'statement.md'), encoding='utf-8').read()

    def sample(m):
        inp, ans = sample_out[m.group(1)]
        return ('## Пример %s\n\nВход:\n```\n%s```\n\nВыход:\n```\n%s```' %
                (m.group(1), inp if inp.endswith(NL) else inp + NL, ans if ans.endswith(NL) else ans + NL))
    text = re.sub(r'\{\{sample (\d+)\}\}', sample, text)
    left = re.findall(r'\{\{[^}]*\}\}', text)
    if left:
        raise RuntimeError('%s: неизвестные вставки %s' % (slug, left))
    open(os.path.join(dest, 'statement.md'), 'w', encoding='utf-8', newline=NL).write(text)
    tl = meta['time']
    manifest = {'name': meta['name'], 'time': tl, 'memory': 256, 'difficulty': meta['difficulty'], 'points': 100,
                'types': meta['types'], 'group': meta.get('group', 'training'),
                'groups': [{'points': 10, 'batch': False}], 'cases': cases, 'images': [], 'slug': slug}
    json.dump(manifest, open(os.path.join(dest, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('ok  %-14s %-28s самый долгий эталон %.2fs (лимит %ss)' % (slug, meta['name'], worst, tl), flush=True)


def main():
    args = sys.argv[1:]
    flags = {a for a in args if a.startswith('--')}
    only = [a for a in args if not a.startswith('--')]
    out = os.path.join(ROOT, 'build')
    if '--names' in flags:
        with open(os.path.join(ROOT, 'names.txt'), 'w', encoding='utf-8', newline=NL) as f:
            for s in slugs():
                name = json.load(open(os.path.join(ROOT, s, 'problem.json'), encoding='utf-8'))['name']
                f.write('%s%s%s%s' % (s, TAB, name, NL))
        return
    failed = []
    for s in [s for s in slugs() if not only or s in only]:
        try:
            build(s, out, '--no-stress' not in flags, '--no-brute' not in flags)
        except Exception as e:
            print('FAILED', s, e, flush=True)
            failed.append(s)
    if failed:
        sys.exit('не собрались: ' + ' '.join(failed))


if __name__ == '__main__':
    main()
