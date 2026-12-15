"""The module «Тесты»: the number of different variants, fixed variants (tickets), statistics of the bank's
questions, templates of settings and the filter of the teacher's list."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from judge.models import Exam, ExamAttempt, ExamBlock, ExamTemplate
from judge.models.tests.util import create_user
from judge.test_exams import Q, add, logged, make_exam, post_json
from judge.test_exams_more import ExamPartsBase
from judge.utils import exams


class VariantsTest(ExamPartsBase):
    def blocks_exam(self, count, **settings):
        exam = self.exam(**settings)
        for n in range(3):
            add(exam.pool, Q.SINGLE, [('Да', True), ('Нет', False)], text='Ещё вопрос %d, текст подлиннее' % n)
        ExamBlock.objects.create(exam=exam, order=0, source=ExamBlock.POOL, count=count)
        return exam

    def test_number_of_sets(self):
        exam = self.blocks_exam(2)
        rows = exams.block_counts(exam)
        self.assertEqual(exams.variant_count(rows), 15)      # 2 of 6
        self.assertEqual(exams.same_for_all(rows), [])
        self.assertIsNone(exams.variant_count([]))
        ExamBlock.objects.filter(exam=exam).update(count=6)
        rows = exams.block_counts(exam)
        self.assertEqual(exams.variant_count(rows), 1)
        self.assertEqual(exams.same_for_all(rows), [1])
        page = logged(self.teacher).get(reverse('exam_settings', args=[exam.key]))
        self.assertEqual(page.context['variant_count'], 1)
        self.assertEqual(page.context['same_blocks'], [1])

    def test_fixed_variants_go_in_turn(self):
        exam = self.blocks_exam(2, variants=2, shuffle_questions=True)
        third = create_user(username='morestudent3')
        attempts = []
        for user in (self.student, self.student2, third):
            self.go(exam, user)
            attempts.append(ExamAttempt.objects.get(exam=exam, profile=user.profile))
        self.assertEqual([a.variant_no for a in attempts], [1, 2, 1])
        same = [e['qid'] for e in attempts[0].variant] == [e['qid'] for e in attempts[2].variant]
        self.assertTrue(same)
        options = [[o['id'] for o in e['options']] for e in attempts[0].variant]
        self.assertEqual(options, [[o['id'] for o in e['options']] for e in attempts[2].variant])
        client = logged(self.student)
        self.assertContains(client.get(reverse('exam_take', args=[exam.code])), 'ex-bar-title')
        page = logged(self.teacher).get(reverse('exam_attempt', args=[exam.key, attempts[1].id]))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.context['attempt'].variant_no, 2)

    def test_own_variant_by_default(self):
        exam = self.blocks_exam(2)
        self.go(exam, self.student)
        self.assertEqual(ExamAttempt.objects.get(exam=exam).variant_no, 0)

    def test_settings_keep_the_number_of_variants(self):
        self.assertEqual(exams.clean_settings({'variants': '99'}, 'control')['variants'], exams.MAX_VARIANTS)
        self.assertEqual(exams.clean_settings({'variants': 'x'}, 'control')['variants'], 0)


class BankStatsTest(ExamPartsBase):
    def test_share_of_right_answers(self):
        bank = exams.bank_of(self.teacher.profile)
        question = add(bank, Q.SINGLE, [('Да', True), ('Нет', False)], text='Вопрос из банка, достаточно длинный')
        exam = self.exam()
        exam.pool.questions.all().delete()
        ExamBlock.objects.create(exam=exam, order=0, source=ExamBlock.BANK, count=1)
        right = question.options.get(is_correct=True).id
        wrong = question.options.get(is_correct=False).id
        for user, value in ((self.student, right), (self.student2, wrong)):
            client, _r = self.go(exam, user)
            post_json(client, reverse('exam_answer', args=[exam.code]), {'index': 0, 'value': value})
            post_json(client, reverse('exam_submit', args=[exam.code]), {})
        self.assertEqual(exams.bank_stats([question.id]), {question.id: (2, 50)})
        page = logged(self.teacher).get(reverse('exam_bank'))
        self.assertEqual(page.context['stats'], {question.id: (2, 50)})


class TemplatesTest(ExamPartsBase):
    def test_save_and_use_a_template(self):
        exam = self.exam(kind='control', question_seconds=40, language='ky', variants=3)
        client = logged(self.teacher)
        response = client.post(reverse('exam_template_save', args=[exam.key]), {'title': ' Моя  контрольная '})
        self.assertEqual(response.status_code, 302)
        template = ExamTemplate.objects.get(author=self.teacher.profile)
        self.assertEqual(template.title, 'Моя контрольная')
        # saved again under the same name: the template is updated, not doubled
        client.post(reverse('exam_template_save', args=[exam.key]), {'title': 'Моя контрольная'})
        self.assertEqual(ExamTemplate.objects.filter(author=self.teacher.profile).count(), 1)
        self.assertEqual(client.get(reverse('exam_home')).context['templates'].count(), 1)
        response = client.post(reverse('exam_new'), {'title': 'Из шаблона', 'kind': 'survey',
                                                     'template': template.id})
        new = Exam.objects.get(title='Из шаблона')
        cfg = exams.settings_of(new)
        self.assertEqual((new.kind, cfg['question_seconds'], cfg['language'], cfg['variants']),
                         ('control', 40, 'ky', 3))
        # another teacher's template is not used
        other = create_user(username='othertemplate')
        foreign = ExamTemplate.objects.create(author=other.profile, title='Чужой', kind='survey', settings={})
        client.post(reverse('exam_new'), {'title': 'Без чужого', 'kind': 'homework', 'template': foreign.id})
        self.assertEqual(Exam.objects.get(title='Без чужого').kind, 'homework')
        self.assertEqual(client.post(reverse('exam_template_delete', args=[foreign.id])).status_code, 302)
        self.assertTrue(ExamTemplate.objects.filter(id=foreign.id).exists())
        client.post(reverse('exam_template_delete', args=[template.id]))
        self.assertFalse(ExamTemplate.objects.filter(id=template.id).exists())


class ListFilterTest(ExamPartsBase):
    def test_filter_by_class_and_status(self):
        now = timezone.now()
        open_exam = self.exam()
        open_exam.group = self.group
        open_exam.save()
        closed = self.exam()
        Exam.objects.filter(id=closed.id).update(is_open=False)
        later = self.exam()
        Exam.objects.filter(id=later.id).update(opens_at=now + timedelta(days=1))
        ended = self.exam()
        Exam.objects.filter(id=ended.id).update(closes_at=now - timedelta(hours=1))
        client = logged(self.teacher)

        def shown(**params):
            return {exam.id for exam in client.get(reverse('exam_home'), params).context['page']}
        self.assertEqual(shown(group=self.group.id), {open_exam.id})
        self.assertEqual(shown(status='open'), {open_exam.id})
        self.assertEqual(shown(status='closed'), {closed.id})
        self.assertEqual(shown(status='scheduled'), {later.id})
        self.assertEqual(shown(status='ended'), {ended.id})
        self.assertEqual(shown(status='bad'), {open_exam.id, closed.id, later.id, ended.id})
        for exam in Exam.objects.filter(author=self.teacher.profile):
            status = exam.status
            self.assertIn(exam.id, shown(status=status))
