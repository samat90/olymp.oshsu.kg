"""The site admin's page of forms (/forms/admin/): every form of the site, its author, responses and filters."""
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Exam, ExamAttempt, QuizQuestion as Q
from judge.models.tests.util import create_user
from judge.test_exams import add, logged, make_exam, teacher


@override_settings(LANGUAGE_CODE='ru')
class FormsAdminPageTest(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = create_user(username='admin312', is_superuser=True, is_staff=True)
        self.anna = teacher('anna_t')
        self.anna.first_name, self.anna.last_name = 'Анна', 'Сидорова'
        self.anna.save()
        self.bolot = teacher('bolot_t')
        self.control = make_exam(self.anna, 'control')
        self.control.title = 'Контрольная по алгебре'
        self.control.save()
        add(self.control.pool, Q.SINGLE, [('a', True), ('b', False)])
        add(self.control.pool, Q.SINGLE, [('a', True), ('b', False)])
        add(self.control.pool, Q.TEXT)
        self.survey = make_exam(self.anna, 'survey')
        self.survey.title = 'Опрос о столовой'
        self.survey.save()
        self.homework = make_exam(self.bolot, 'homework')
        self.homework.title = 'Домашняя по физике'
        self.homework.is_hidden = True
        self.homework.save()
        self.removed = make_exam(self.bolot, 'control')
        self.removed.title = 'Старая форма'
        self.removed.is_deleted = True
        self.removed.is_open = False
        self.removed.save()
        now = timezone.now()
        students = [create_user(username='fa_student%d' % n) for n in range(5)]
        for student in students[:3]:   # three responses to the control, one of them old
            ExamAttempt.objects.create(exam=self.control, profile=student.profile, status=ExamAttempt.SUBMITTED,
                                       submitted=now)
        ExamAttempt.objects.filter(exam=self.control, profile=students[0].profile) \
            .update(submitted=now - timedelta(days=30))
        ExamAttempt.objects.create(exam=self.control, profile=students[3].profile, status=ExamAttempt.ACTIVE)
        ExamAttempt.objects.create(exam=self.control, profile=students[4].profile, status=ExamAttempt.ANNULLED)
        ExamAttempt.objects.create(exam=self.homework, profile=students[0].profile, status=ExamAttempt.CHECKED,
                                   submitted=now)
        self.client = logged(self.admin)

    def get(self, **params):
        return self.client.get(reverse('exam_admin'), params)

    def titles(self, response):
        return [exam.title for exam in response.context['page']]

    def test_only_admins(self):
        self.assertEqual(logged(self.anna).get(reverse('exam_admin')).status_code, 404)
        self.assertEqual(self.client.get(reverse('exam_admin')).status_code, 200)

    def test_all_forms_with_marks(self):
        response = self.get()
        self.assertEqual(set(self.titles(response)), {'Контрольная по алгебре', 'Опрос о столовой',
                                                      'Домашняя по физике', 'Старая форма'})
        self.assertContains(response, 'удалена')
        self.assertContains(response, 'скрыта')
        self.assertContains(response, 'Сидорова')
        self.assertContains(response, reverse('exam_dashboard', args=[self.control.key]))
        self.assertContains(response, reverse('exam_answers', args=[self.control.key]))
        self.assertContains(response, reverse('exam_qr', args=[self.control.code]))
        self.assertContains(response, reverse('admin:judge_exam_change', args=[self.control.id]))
        self.assertContains(response, 'author=%d' % self.anna.profile.id)

    def test_counts(self):
        response = self.get()
        self.assertEqual(response.context['stats'], {'forms': 4, 'authors': 2, 'responses': 4, 'week': 3})
        rows = {exam.id: exam for exam in response.context['page']}
        self.assertEqual((rows[self.control.id].done, rows[self.control.id].active, rows[self.control.id].questions),
                         (3, 1, 3))
        self.assertEqual((rows[self.homework.id].done, rows[self.homework.id].questions), (1, 0))
        self.assertEqual(rows[self.survey.id].done, 0)
        authors = {author.id: (author.forms, author.responses) for author in response.context['top_authors']}
        self.assertEqual(authors, {self.anna.profile.id: (2, 3), self.bolot.profile.id: (2, 1)})
        self.assertEqual(response.context['top_authors'][0].id, self.anna.profile.id)

    def test_filters(self):
        self.assertEqual(set(self.titles(self.get(author=self.bolot.profile.id))),
                         {'Домашняя по физике', 'Старая форма'})
        self.assertEqual(self.titles(self.get(kind='survey')), ['Опрос о столовой'])
        self.assertEqual(self.titles(self.get(status='hidden')), ['Домашняя по физике'])
        self.assertEqual(self.titles(self.get(status='deleted')), ['Старая форма'])
        self.assertEqual(set(self.titles(self.get(status='open'))), {'Контрольная по алгебре', 'Опрос о столовой'})
        self.assertEqual(set(self.titles(self.get(status='closed'))), {'Домашняя по физике', 'Старая форма'})
        self.survey.opens_at = timezone.now() + timedelta(days=1)
        self.survey.save()
        self.assertEqual(self.titles(self.get(status='scheduled')), ['Опрос о столовой'])
        self.assertEqual(set(self.titles(self.get(kind='bad', status='bad', author='x'))), {
            'Контрольная по алгебре', 'Опрос о столовой', 'Домашняя по физике', 'Старая форма'})

    def test_search(self):
        self.assertEqual(self.titles(self.get(q='алгебре')), ['Контрольная по алгебре'])
        self.assertEqual(self.titles(self.get(q=self.survey.code.lower())), ['Опрос о столовой'])
        self.assertEqual(set(self.titles(self.get(q='bolot'))), {'Домашняя по физике', 'Старая форма'})
        self.assertEqual(set(self.titles(self.get(q='Анна Сидорова'))),
                         {'Контрольная по алгебре', 'Опрос о столовой'})
        self.assertEqual(self.titles(self.get(q='сидорова опрос')), ['Опрос о столовой'])
        response = self.get(q='нет такого')
        self.assertEqual(self.titles(response), [])
        self.assertContains(response, 'Ничего не найдено')

    def test_sort(self):
        self.assertEqual(self.titles(self.get(sort='responses'))[:2], ['Контрольная по алгебре', 'Домашняя по физике'])
        self.assertEqual(self.titles(self.get(sort='title')), ['Домашняя по физике', 'Контрольная по алгебре',
                                                               'Опрос о столовой', 'Старая форма'])
        self.assertEqual(self.titles(self.get(sort='created'))[0], 'Старая форма')

    def test_pages_keep_filters(self):
        for n in range(55):
            make_exam(self.anna, 'survey')
        response = self.get(kind='survey', author=self.anna.profile.id, sort='title')
        self.assertEqual(len(response.context['page']), 50)
        self.assertContains(response, 'page=2&amp;kind=survey&amp;sort=title&amp;author=%d' %
                            self.anna.profile.id)
        self.assertEqual(len(self.get(kind='survey', author=self.anna.profile.id, page=2).context['page']), 6)

    def test_hide_and_unhide(self):
        self.client.post(reverse('exam_admin'), {'action': 'hide', 'exam': self.survey.id})
        self.assertTrue(Exam.objects.get(id=self.survey.id).is_hidden)
        self.client.post(reverse('exam_admin'), {'action': 'unhide', 'exam': self.survey.id})
        self.assertFalse(Exam.objects.get(id=self.survey.id).is_hidden)

    def test_qr_code_works(self):
        response = self.client.get(reverse('exam_qr', args=[self.control.code]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/svg+xml')

    def test_developer_cards(self):
        self.assertContains(self.get(), 'Лимит проверок ИИ')
        staff = create_user(username='staff_forms', is_staff=True)
        from django.contrib.auth.models import Permission
        staff.user_permissions.add(Permission.objects.get(codename='change_exam'))
        response = logged(staff).get(reverse('exam_admin'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Лимит проверок ИИ')
