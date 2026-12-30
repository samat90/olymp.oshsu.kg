"""Grades by the current rules the course works that got full points before the model checked them.

Before the automatic check a typed answer counted with full points at once (judge.utils.course_logic.autograde),
whatever it said. Such works, never graded by a teacher, are sent to the model (judge.utils.course_grader); the
course results, certificates and achievements are then counted again from the real grades.

Safe to run again and again: a checked work no longer matches, and one the model could not check stays as it was
for the next run. It is no longer run by itself: old works keep the grades they had (judge/utils/course_restore.py).
What was done so far is kept in MiscConfig 'old_works_recheck'.
"""
import json
import time
from concurrent.futures import ThreadPoolExecutor

from django.core.management.base import BaseCommand
from django.db import close_old_connections, connection

from judge.models import CourseWork, MiscConfig
from judge.utils import attempt_reset, course_grader

RECORD = 'old_works_recheck'


def one(work_id):
    close_old_connections()
    try:
        return work_id, course_grader.recheck(work_id)
    finally:
        connection.close()


def load_record():
    row = MiscConfig.objects.filter(key=RECORD).first()
    data = {'checked': 0, 'lower': 0, 'waiting': 0, 'learners': [], 'lower_learners': [], 'failed': {},
            'left': None}
    if row is not None:
        try:
            data.update(json.loads(row.value))
        except ValueError:
            pass
    return data


def save_record(data):
    value = json.dumps(data, sort_keys=True)
    if not MiscConfig.objects.filter(key=RECORD).update(value=value):
        MiscConfig.objects.create(key=RECORD, value=value)


class Command(BaseCommand):
    help = 'grade by the current rules the course works counted with full points before the automatic check'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=40, help='works to check in this run')
        parser.add_argument('--seconds', type=int, default=240, help='no new checks start after this time')

    def handle(self, *args, **options):
        # Old works keep the grades they had (18.12.2026, judge/utils/course_restore.py).
        if MiscConfig.objects.filter(key='course_restore_old').exists():
            self.stdout.write('Old works keep their grades.')
            return
        left = course_grader.unchecked_old_works()
        if not left.exists():
            return
        if not course_grader.is_available():
            self.stdout.write('old works: the model is not configured, nothing checked')
            return
        data = load_record()
        # A work the model failed on three times waits for the teacher's own look; it does not hold up the rest.
        given_up = [int(work_id) for work_id, times in data['failed'].items() if times >= 3]
        ids = list(left.exclude(id__in=given_up).order_by('submitted', 'id')
                   .values_list('id', flat=True)[:options['limit']])
        if not ids:
            return
        deadline = time.monotonic() + options['seconds']
        results = []
        if connection.in_atomic_block:
            # Inside a transaction other connections do not see its rows: one by one, here.
            for work_id in ids:
                if time.monotonic() > deadline:
                    break
                results.append((work_id, course_grader.recheck(work_id)))
        else:
            with ThreadPoolExecutor(course_grader.PARALLEL) as pool:
                futures = []
                for work_id in ids:
                    if time.monotonic() > deadline:
                        break
                    futures.append(pool.submit(one, work_id))
                results = [future.result() for future in futures]
        done = {work_id: fields for work_id, fields in results if fields}
        works = CourseWork.objects.filter(id__in=list(done)).select_related('enrollment')
        enrollments = {work.enrollment_id: work.enrollment.profile_id for work in works}
        changed = attempt_reset.recount(sorted(enrollments)) if enrollments else {}
        for work_id, fields in results:
            if not fields:
                data['failed'][str(work_id)] = data['failed'].get(str(work_id), 0) + 1
        data['checked'] += len(done)
        data['lower'] += sum(1 for fields in done.values() if fields['grade'] < (fields['old_grade'] or 0))
        data['waiting'] += sum(1 for fields in done.values() if fields['status'] == CourseWork.PENDING)
        data['learners'] = sorted(set(data['learners']) | set(enrollments.values()))
        lower = {enrollments[w.enrollment_id] for w in works if done[w.id]['grade'] < (done[w.id]['old_grade'] or 0)}
        data['lower_learners'] = sorted(set(data['lower_learners']) | lower)
        for key in ('courses_unfinished', 'certificates', 'achievements'):
            data[key] = data.get(key, 0) + changed.get(key, 0)
        data['left'] = course_grader.unchecked_old_works().count()
        save_record(data)
        self.stdout.write('old works: %d checked, %d left' % (len(done), data['left']))
