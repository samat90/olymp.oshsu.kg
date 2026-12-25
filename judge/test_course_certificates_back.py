"""Certificates taken back in the recount of 18.12.2026 given back (judge/utils/course_certificates_back.py)."""
import json
from datetime import timedelta
from io import StringIO

from django.core.management import call_command

from judge.models import CourseBlock, CourseEnrollment, CourseWork, MiscConfig
from judge.test_attempt_reset import opened
from judge.test_courses import CourseBase, add_block, add_lesson, make_course
from judge.utils import course_logic as logic, course_restore, course_revoke

OLD = course_restore.CHANGED_FROM - timedelta(days=5)
TAKEN = course_restore.CHANGED_FROM + timedelta(minutes=10)


class CertificatesBackTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, title='Курс', certificate=True, pass_percent=60)
        self.lesson = add_lesson(self.course)
        self.task = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10, text='Что такое алгоритм?')
        self.enrollment = opened(self.enroll(self.course))
        CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='Ответ', status=CourseWork.GRADED,
                                  grade=10.0)
        MiscConfig.objects.create(key='course_restore_old', value='{}')

    def withhold(self, revoked=TAKEN, code='ABC123', **fields):
        entry = {'code': code, 'name': 'Иванов Иван', 'result': {'date': '2026-12-13', 'score': 100},
                 'completed': OLD.isoformat(), 'revoked': revoked.isoformat()}
        CourseEnrollment.objects.filter(id=self.enrollment.id).update(
            certificate_withheld=True, completed_at=None, certificate_code=None, certificate_name='',
            revoked_certificates=[entry], **fields)

    def run_command(self):
        out = StringIO()
        call_command('course_certificates_back', '--once', stdout=out)
        return out.getvalue()

    def fresh(self):
        return CourseEnrollment.objects.get(id=self.enrollment.id)

    def test_old_certificate_comes_back(self):
        self.withhold()
        self.assertEqual(course_revoke.revoked_holder('ABC123').id, self.enrollment.id)
        out = self.run_command()
        self.assertIn('given back: 1; marks lifted without a certificate: 0', out)
        enrollment = self.fresh()
        self.assertFalse(enrollment.certificate_withheld)
        self.assertEqual((enrollment.certificate_code, enrollment.certificate_name), ('ABC123', 'Иванов Иван'))
        self.assertEqual(enrollment.completed_at, OLD)
        self.assertEqual(enrollment.certificate_result, {'date': '2026-12-13', 'score': 100})
        self.assertEqual(enrollment.revoked_certificates, [])
        self.assertIsNone(course_revoke.revoked_holder('ABC123'))
        logic.refresh(enrollment)
        self.assertEqual(self.fresh().certificate_code, 'ABC123')
        record = json.loads(MiscConfig.objects.get(key='course_certificates_back').value)
        self.assertEqual((record['returned'], record['courses']), (1, {'Курс': 1}))
        self.assertIn('earlier', self.run_command())

    def test_older_revoke_is_not_undone(self):
        self.withhold(revoked=OLD + timedelta(days=1))
        self.assertIn('given back: 0; marks lifted without a certificate: 1', self.run_command())
        enrollment = self.fresh()
        self.assertFalse(enrollment.certificate_withheld)
        self.assertEqual([x['code'] for x in enrollment.revoked_certificates], ['ABC123'])
        self.assertNotEqual(enrollment.certificate_code, 'ABC123')

    def test_new_certificate_stays(self):
        self.withhold()
        CourseEnrollment.objects.filter(id=self.enrollment.id).update(certificate_code='NEW999', completed_at=TAKEN)
        self.run_command()
        enrollment = self.fresh()
        self.assertEqual((enrollment.certificate_code, enrollment.certificate_withheld), ('NEW999', False))
        self.assertEqual([x['code'] for x in enrollment.revoked_certificates], ['ABC123'])

    def test_number_held_by_someone_else(self):
        self.withhold()
        other = self.enroll(make_course(self.teacher, title='Другой'))
        CourseEnrollment.objects.filter(id=other.id).update(certificate_code='ABC123')
        self.run_command()
        self.assertNotEqual(self.fresh().certificate_code, 'ABC123')
        self.assertFalse(self.fresh().certificate_withheld)

    def test_waits_for_old_results(self):
        MiscConfig.objects.filter(key='course_restore_old').delete()
        self.withhold()
        self.assertIn('wait', self.run_command())
        self.assertTrue(self.fresh().certificate_withheld)
        self.assertFalse(MiscConfig.objects.filter(key='course_certificates_back').exists())
