"""Old course results as they were before the recount of 18.12.2026.

That day the test attempts of some tests were deleted, old works were graded again by stricter rules and old
solutions of course problems were held back. All of it is undone from the last daily backup made before it:
deleted attempts come back, every old work gets the grade it had (unless a teacher graded it since), old
solutions count again. The certificates taken back that day are not issued again: such enrollments are marked
`certificate_withheld` and their old certificate is kept in `revoked_certificates`. Work handed in since
then is judged by the current rules.

The backup tables are loaded into temporary tables of the same shape (`read_table` gives the data in the text
format of COPY, as pg_restore writes it), and everything is done in SQL.
"""
import datetime
import os
import subprocess
from collections import defaultdict

from django.db import connection

from judge.utils import give_back

# The first deploy that changed course results (attempts deleted, old works graded again).
CHANGED_FROM = datetime.datetime(2026, 12, 18, 7, 47, tzinfo=datetime.timezone.utc)
DAILY = '/var/backups/olymp/daily'
KEEP = os.path.expanduser('~/olymp-before-recount.dump')

TABLES = ('judge_courseattempt', 'judge_coursework', 'judge_courseenrollment')
WORK_FIELDS = ('status', 'grade', 'comment', 'graded_by_id', 'graded_at', 'checked_by_ai', 'ai_probability',
               'ai_original_grade', 'ai_level', 'signals')


class NoBackup(Exception):
    pass


def run(args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def find_dump():
    """The database dump of the daily backup made before the recount, copied to the home folder so that the
    next nightly backup does not remove it. Raises NoBackup when there is none."""
    if os.path.isfile(KEEP) and os.path.getsize(KEEP):
        return KEEP
    try:
        listing = run(['sudo', '-n', 'find', DAILY, '-maxdepth', '1', '-name', 'db-*.dump', '-size', '+0',
                       '-printf', '%T@ %p\n'])
    except (OSError, subprocess.CalledProcessError) as e:
        raise NoBackup('the daily backups cannot be listed: %s' % getattr(e, 'stderr', e))
    before = []
    for line in listing.splitlines():
        stamp, _, path = line.partition(' ')
        if path and float(stamp) < CHANGED_FROM.timestamp():
            before.append((float(stamp), path))
    if not before:
        raise NoBackup('no daily database dump made before %s in %s' % (CHANGED_FROM.isoformat(), DAILY))
    source = max(before)[1]
    part = KEEP + '.part'
    try:
        run(['sudo', '-n', 'install', '-m', '600', '-o', str(os.getuid()), '-g', str(os.getgid()), source, part])
        run(['pg_restore', '-l', part])
    except (OSError, subprocess.CalledProcessError) as e:
        if os.path.exists(part):
            os.remove(part)
        raise NoBackup('%s cannot be copied or read: %s' % (source, getattr(e, 'stderr', e)))
    os.replace(part, KEEP)
    return KEEP


def parse_copy(text):
    """(columns, data) of the COPY block in pg_restore's output for one table; data in the text format of COPY."""
    lines = text.split('\n')
    for i, line in enumerate(lines):
        if line.startswith('COPY ') and line.endswith(' FROM stdin;'):
            columns = line[line.index('(') + 1:line.rindex(')')]
            end = lines.index('\\.', i + 1)
            data = lines[i + 1:end]
            return [c.strip() for c in columns.split(',')], ''.join(row + '\n' for row in data)
    return None, ''


def dump_reader(path):
    def read_table(table):
        return parse_copy(run(['pg_restore', '-a', '-t', table, '-f', '-', path]))
    return read_table


def load(cursor, table, read_table):
    """Loads the backup of `table` into the temporary table before_<table>; returns its columns."""
    columns, data = read_table(table)
    cursor.execute('DROP TABLE IF EXISTS before_%s' % table)
    # The shape of the table without its constraints: columns added since the backup stay empty.
    cursor.execute('CREATE TEMPORARY TABLE before_%s AS SELECT * FROM %s WITH NO DATA' % (table, table))
    if not columns:
        return []
    with cursor.cursor.copy('COPY before_%s (%s) FROM STDIN' % (table, ', '.join(columns))) as copy:
        copy.write(data)
    return [c.strip('"') for c in columns]


def restore(read_table):
    """Undoes the recount. Returns {'total': {...}, 'courses': {title: {...}}, 'enrollments': [...]} where the
    counts are attempts, works and solutions given back and learners whose results changed."""
    per_enrollment = defaultdict(lambda: defaultdict(int))
    with connection.cursor() as cursor:
        loaded = {table: load(cursor, table, read_table) for table in TABLES}

        # Deleted test attempts, when the enrollment and the test are still there.
        columns = loaded['judge_courseattempt']
        if columns:
            names = ', '.join('"%s"' % c for c in columns)
            cursor.execute(
                'INSERT INTO judge_courseattempt (%(n)s) SELECT %(n)s FROM before_judge_courseattempt b '
                'WHERE NOT EXISTS (SELECT 1 FROM judge_courseattempt a WHERE a.id = b.id) '
                'AND EXISTS (SELECT 1 FROM judge_courseenrollment e WHERE e.id = b.enrollment_id) '
                'AND EXISTS (SELECT 1 FROM judge_courseblock k WHERE k.id = b.block_id) '
                'RETURNING enrollment_id' % {'n': names})
            for (enrollment_id,) in cursor.fetchall():
                per_enrollment[enrollment_id]['attempts'] += 1

        # Old works get back what they had; a grade a teacher gave since stays.
        fields = [f for f in WORK_FIELDS if f in loaded['judge_coursework']]
        if fields:
            cursor.execute(
                'UPDATE judge_coursework w SET %(set)s FROM before_judge_coursework b '
                'WHERE w.id = b.id AND w.submitted = b.submitted '
                'AND (w.graded_by_id IS NULL OR w.graded_by_id IS NOT DISTINCT FROM b.graded_by_id) '
                'AND (%(now)s) IS DISTINCT FROM (%(was)s) '
                'RETURNING w.enrollment_id' % {
                    'set': ', '.join('%s = b.%s' % (f, f) for f in fields),
                    'now': ', '.join('w.%s' % f for f in fields),
                    'was': ', '.join('b.%s' % f for f in fields)})
            for (enrollment_id,) in cursor.fetchall():
                per_enrollment[enrollment_id]['works'] += 1

        # Works handed in after that backup but before the strict checks: the grade before the copy check.
        cursor.execute(
            "UPDATE judge_coursework w SET grade = w.ai_original_grade, ai_original_grade = NULL, ai_level = 0, "
            "signals = (w.signals::jsonb - 'why' - 'restored_from') "
            "WHERE w.graded_by_id IS NULL AND w.status = 'graded' AND w.submitted < %s "
            "AND w.ai_original_grade > COALESCE(w.grade, 0) "
            "AND NOT EXISTS (SELECT 1 FROM before_judge_coursework b WHERE b.id = w.id) "
            "RETURNING w.enrollment_id", [give_back.OLD_BEFORE])
        for (enrollment_id,) in cursor.fetchall():
            per_enrollment[enrollment_id]['works'] += 1

        # Old solutions of course problems count again.
        cursor.execute(
            'DELETE FROM judge_solutioncheck c USING judge_submission s '
            'WHERE c.submission_id = s.id AND s.date < %s RETURNING s.user_id, s.problem_id',
            [give_back.OLD_BEFORE])
        held = cursor.fetchall()
        if held:
            cursor.execute(
                'SELECT DISTINCT e.id, e.profile_id, k.problem_id FROM judge_courseenrollment e '
                'JOIN judge_courselesson l ON l.course_id = e.course_id '
                'JOIN judge_courseblock k ON k.lesson_id = l.id AND k.problem_id IS NOT NULL '
                'WHERE e.profile_id = ANY(%s)', [sorted({user for user, _ in held})])
            by_pair = defaultdict(list)
            for enrollment_id, profile_id, problem_id in cursor.fetchall():
                by_pair[profile_id, problem_id].append(enrollment_id)
            for pair in set(held):
                for enrollment_id in by_pair.get(pair, ()):
                    per_enrollment[enrollment_id]['solutions'] += 1

        # Certificates taken back since that backup stay taken back.
        withheld = {}
        if 'certificate_code' in loaded['judge_courseenrollment']:
            cursor.execute(
                'SELECT e.id, b.certificate_code, b.certificate_name, b.certificate_result::text, b.completed_at '
                'FROM judge_courseenrollment e JOIN before_judge_courseenrollment b ON b.id = e.id '
                'WHERE b.certificate_code IS NOT NULL AND e.certificate_code IS NULL')
            withheld = {row[0]: row[1:] for row in cursor.fetchall()}
        cursor.execute("SELECT id FROM judge_courseenrollment WHERE revoked_certificates::jsonb <> '[]'::jsonb")
        withheld.update({row[0]: None for row in cursor.fetchall() if row[0] not in withheld})

        for table in TABLES:
            cursor.execute('DROP TABLE IF EXISTS before_%s' % table)

    return finish(per_enrollment, withheld)


def finish(per_enrollment, withheld):
    import json

    from judge.models import CourseEnrollment
    from judge.utils import achievements, attempt_reset, course_logic

    if withheld:
        attempt_reset.remember_certificate_top()
    for enrollment in CourseEnrollment.objects.filter(id__in=list(withheld)):
        history = list(enrollment.revoked_certificates or [])
        old = withheld[enrollment.id]
        if old is not None and not any(item.get('code') == old[0] for item in history):
            history.append({'code': old[0], 'name': old[1], 'result': json.loads(old[2]) if old[2] else None,
                            'completed': old[3].isoformat() if old[3] else None,
                            'revoked': CHANGED_FROM.isoformat()})
        CourseEnrollment.objects.filter(id=enrollment.id).update(certificate_withheld=True,
                                                                 revoked_certificates=history)

    changed = set(per_enrollment) | set(withheld)
    courses = defaultdict(lambda: defaultdict(int))
    total = defaultdict(int)
    profiles = set()
    for enrollment in CourseEnrollment.objects.filter(id__in=changed).select_related('course', 'profile'):
        course_logic.refresh(enrollment)
        profiles.add(enrollment.profile_id)
        counts = per_enrollment.get(enrollment.id)
        if not counts:
            continue
        row = courses[enrollment.course.title[:60]]
        row['learners'] += 1
        total['learners'] += 1
        for key, value in counts.items():
            row[key] += value
            total[key] += value
    for profile_id in profiles:
        achievements.forget(profile_id)
    return {'total': dict(total), 'courses': {k: dict(v) for k, v in sorted(courses.items())},
            'withheld': len(withheld)}
