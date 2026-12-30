"""Old course results given back as they were before the recount of 18.12.2026 (judge/utils/course_restore.py)."""
import json
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.db import connection

from judge.models import (CourseAttempt, CourseBlock, CourseEnrollment, CourseWork, Language, MiscConfig,
                          SolutionCheck, Submission, SubmissionSource)
from judge.models.tests.util import create_problem
from judge.test_attempt_reset import opened
from judge.test_courses import CourseBase, add_block, add_lesson, make_course
from judge.utils import course_logic as logic, course_restore, give_back

OLD = course_restore.CHANGED_FROM - timedelta(days=5)
ESSAY = 'Алгоритм это точная последовательность действий, которая приводит к результату.'

PG_RESTORE_OUTPUT = """--
-- PostgreSQL database dump
--

SET statement_timeout = 0;

--
-- Data for Name: judge_courseattempt; Type: TABLE DATA; Schema: public; Owner: olymp
--

COPY public.judge_courseattempt (id, enrollment_id, "order", answers) FROM stdin;
1\t2\t3\t{"a": "x\\ty"}
4\t5\t\\N\t{}
\\.


--
-- PostgreSQL database dump complete
--
"""


def snapshot():
    """The tables as pg_restore would give them from a backup made now."""
    tables = {}
    with connection.cursor() as cursor:
        for table in course_restore.TABLES:
            cursor.execute('SELECT * FROM %s LIMIT 0' % table)
            columns = ['"%s"' % c[0] if c[0] == 'group' else c[0] for c in cursor.description]
            data = bytearray()
            with cursor.cursor.copy('COPY %s (%s) TO STDOUT' % (table, ', '.join(columns))) as copy:
                for chunk in copy:
                    data += bytes(chunk)
            tables[table] = (columns, data.decode())
    return lambda table: tables[table]


class ParseTests(CourseBase):
    def test_copy_block_of_pg_restore(self):
        columns, data = course_restore.parse_copy(PG_RESTORE_OUTPUT)
        self.assertEqual(columns, ['id', 'enrollment_id', '"order"', 'answers'])
        self.assertEqual(data, '1\t2\t3\t{"a": "x\\ty"}\n4\t5\t\\N\t{}\n')
        self.assertEqual(course_restore.parse_copy('SET x = 1;\n'), (None, ''))


class RestoreTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, title='Курс', certificate=True, pass_percent=60)
        self.lesson = add_lesson(self.course)
        self.task = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10, text='Что такое алгоритм?')
        self.test = add_block(self.lesson, CourseBlock.TEST, points=10)
        self.enrollment = opened(self.enroll(self.course))

    def work(self, when=OLD, block=None, **fields):
        fields.setdefault('status', CourseWork.GRADED)
        work = CourseWork.objects.create(enrollment=self.enrollment, block=block or self.task, text=ESSAY, **fields)
        CourseWork.objects.filter(id=work.id).update(submitted=when)
        return work

    def attempt(self, score=10):
        return CourseAttempt.objects.create(enrollment=self.enrollment, block=self.test, score=score, total=10,
                                            answers={'1': [2]})

    def restore(self, read_table):
        with patch.object(course_restore, 'find_dump', return_value='backup.dump'), \
                patch.object(course_restore, 'dump_reader', return_value=read_table):
            out = StringIO()
            call_command('course_restore_old', '--once', stdout=out)
            return out.getvalue()

    def progress(self):
        return logic.build_progress(CourseEnrollment.objects.get(id=self.enrollment.id))

    def test_everything_old_comes_back(self):
        work = self.work(grade=10.0, checked_by_ai=False)
        attempt = self.attempt()
        attempt_id, created = attempt.id, attempt.created
        CourseEnrollment.objects.filter(id=self.enrollment.id).update(
            completed_at=OLD, certificate_code='ABC123', certificate_name='Ученик')
        was = self.progress()
        backup = snapshot()

        # The recount: the attempt deleted, the work graded again, the certificate taken back.
        attempt.delete()
        CourseWork.objects.filter(id=work.id).update(grade=0.0, ai_original_grade=10, ai_level=3,
                                                     signals={'why': ['paste'], 'restored_from': 0.0},
                                                     checked_by_ai=True)
        CourseEnrollment.objects.filter(id=self.enrollment.id).update(completed_at=None, certificate_code=None,
                                                                      certificate_name='')
        self.assertNotEqual(self.progress().score_percent, was.score_percent)

        out = self.restore(backup)
        self.assertIn('attempts 1, works 1, solutions 0, learners 1; certificates withheld 1', out)
        work.refresh_from_db()
        self.assertEqual((work.grade, work.ai_original_grade, work.ai_level, work.signals, work.checked_by_ai),
                         (10.0, None, 0, {}, False))
        back = CourseAttempt.objects.get(id=attempt_id)
        self.assertEqual((back.score, back.answers, back.created), (10, {'1': [2]}, created))
        now = self.progress()
        self.assertEqual((now.score_percent, now.states[self.test.id].score), (was.score_percent, 10))
        # The certificate stays taken back and is not issued again; the old one is remembered.
        enrollment = CourseEnrollment.objects.get(id=self.enrollment.id)
        self.assertTrue(enrollment.certificate_withheld)
        self.assertIsNone(enrollment.certificate_code)
        self.assertIsNone(enrollment.completed_at)
        self.assertEqual([item['code'] for item in enrollment.revoked_certificates], ['ABC123'])
        logic.refresh(enrollment)
        enrollment.refresh_from_db()
        self.assertIsNone(enrollment.certificate_code)
        record = json.loads(MiscConfig.objects.get(key='course_restore_old').value)
        self.assertEqual(record['courses']['Курс'], {'attempts': 1, 'works': 1, 'learners': 1})
        # Once only.
        self.assertIn('earlier', self.restore(backup))

    def test_teacher_grade_and_new_work_stay(self):
        graded = self.work(grade=10.0)
        backup = snapshot()
        CourseWork.objects.filter(id=graded.id).update(grade=4.0, graded_by=self.teacher.profile)
        other = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10)
        new = self.work(when=give_back.OLD_BEFORE + timedelta(minutes=5), block=other, grade=0.0,
                        ai_original_grade=10, ai_level=3)
        self.assertIn('works 0', self.restore(backup))
        self.assertEqual(CourseWork.objects.get(id=graded.id).grade, 4.0)
        self.assertEqual(CourseWork.objects.get(id=new.id).grade, 0.0)

    def test_work_handed_in_after_the_backup_gets_its_grade_before_the_check(self):
        backup = snapshot()
        work = self.work(when=give_back.OLD_BEFORE - timedelta(hours=2), grade=7.0, ai_original_grade=10,
                         ai_level=3, signals={'why': ['paste'], 'restored_from': 0.0, 'pasted': 40})
        self.assertIn('works 1', self.restore(backup))
        work.refresh_from_db()
        self.assertEqual((work.grade, work.ai_original_grade, work.ai_level), (10.0, None, 0))
        self.assertEqual(work.signals, {'pasted': 40})

    def test_old_solutions_count_again(self):
        problem = create_problem('rest1', is_public=True)
        language, _ = Language.objects.get_or_create(
            key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python', 'ace': 'python', 'pygments': 'python3'})
        block = add_block(self.lesson, CourseBlock.PROBLEM, points=10, problem=problem, data={'pass_percent': 100})

        def solve(when):
            submission = Submission.objects.create(user=self.student.profile, problem=problem, language=language,
                                                   status='D', result='AC', case_points=10, case_total=10)
            Submission.objects.filter(id=submission.id).update(date=when)
            SubmissionSource.objects.create(submission=submission, source='print(1)')
            return SolutionCheck.objects.create(submission=submission, level=3, signals=None, restored=70)
        backup = snapshot()
        solve(OLD)
        new = solve(give_back.OLD_BEFORE + timedelta(hours=1))
        self.assertIn('solutions 1', self.restore(backup))
        self.assertEqual(list(SolutionCheck.objects.values_list('id', flat=True)), [new.id])
        self.assertEqual(self.progress().states[block.id].score, 10)

    def test_without_a_backup_nothing_changes(self):
        with patch.object(course_restore, 'find_dump', side_effect=course_restore.NoBackup('none here')):
            err = StringIO()
            call_command('course_restore_old', '--once', stdout=StringIO(), stderr=err)
        self.assertIn('none here', err.getvalue())
        self.assertFalse(MiscConfig.objects.filter(key='course_restore_old').exists())
        self.assertEqual(MiscConfig.objects.get(key='course_restore_old_error').value, 'none here')

    def test_old_works_are_not_graded_again(self):
        MiscConfig.objects.create(key='course_restore_old', value='{}')
        out = StringIO()
        call_command('recheck_old_works', stdout=out)
        self.assertIn('keep their grades', out.getvalue())
