"""Suggest detailed topics for archive problems from their names and statements, and add them.

Without --apply it only prints what would be added. With --apply it first saves every touched problem's
current topics to the backup file, then adds the suggested topics. Topics a problem already has are kept:
nothing is replaced or removed.

    python scripts/content/assign_topics.py                       # see the suggestions
    python scripts/content/assign_topics.py --apply --backup topics-backup.json
"""
import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'dmoj.settings')


def plan(problems, types):
    """{problem: [ProblemType to add]} for the problems that get at least one new topic."""
    from judge.utils.topic_rules import suggest_topics
    result = {}
    for problem in problems:
        have = {t.name for t in problem.types.all()}
        new = [types[key] for key in suggest_topics(problem.name, problem.description)
               if key in types and key not in have]
        if new:
            result[problem] = new
    return result


def main():
    import django
    django.setup()
    from django.db import transaction
    from judge.models import Problem, ProblemType
    from judge.signals import problem_update

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--apply', action='store_true', help='add the suggested topics')
    parser.add_argument('--backup', type=Path, help='file for the topics as they were (needed with --apply)')
    parser.add_argument('--show', type=int, default=30, help='how many problems to list (default 30)')
    args = parser.parse_args()
    if args.apply and args.backup is None:
        parser.error('--apply needs --backup')
    if args.apply and args.backup.exists():
        parser.error('%s already exists' % args.backup)

    with transaction.atomic():
        types = {t.name: t for t in ProblemType.objects.all()}
        problems = Problem.objects.prefetch_related('types').order_by('code')
        if args.apply:
            problems = problems.select_for_update()
        changes = plan(problems, types)
        counts = Counter(t.name for new in changes.values() for t in new)
        for problem, new in list(changes.items())[:args.show]:
            print('%s  %s: + %s' % (problem.code, problem.name, ', '.join(t.name for t in new)))
        if len(changes) > args.show:
            print('... and %d more problems' % (len(changes) - args.show))
        if args.apply:
            before = {p.code: [t.name for t in p.types.all()] for p in changes}
            args.backup.write_text(json.dumps(before, ensure_ascii=False, indent=2), encoding='utf-8')
            for problem, new in changes.items():
                problem.types.add(*new)
    if args.apply:
        for problem in changes:
            problem_update(Problem, problem)
    print(json.dumps({'mode': 'apply' if args.apply else 'check', 'problems': len(changes),
                      'topics': dict(counts)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
