"""A form that only collects answers, as in Google Forms: the default kind and its settings, a clean page to fill in
with no menus, the text after sending, no «проверка» for open answers and the form opening from its link."""
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from judge.models import Exam, ExamAttempt, QuizQuestion as Q
from judge.test_exams import add, logged, make_exam, post_json, teacher
from judge.models.tests.util import create_user
from judge.utils import exams


@override_settings(LANGUAGE_CODE='ru')
class PlainKindTest(TestCase):
    def test_form_is_the_first_and_default_kind(self):
        self.assertEqual(exams.KINDS[0][0], 'form')
        self.assertEqual(exams.DEFAULT_KIND, 'form')
        user = teacher('plainteacher')
        client = logged(user)
        client.post(reverse('exam_new'), {'title': 'Анкета'})
        exam = Exam.objects.get(author=user.profile)
        self.assertEqual(exam.kind, 'form')
        self.assertTrue(exam.is_plain)
        page = client.get(reverse('exam_home'))
        html = page.content.decode()
        self.assertLess(html.index('name="kind" value="form"'), html.index('name="kind" value="control"'))


@override_settings(LANGUAGE_CODE='ru')
class StartPageTest(TestCase):
    """The page of forms as in Google Forms: one press on a tile makes a form and opens its editor."""

    def setUp(self):
        self.user = teacher('startteacher')
        self.client = logged(self.user)

    def test_band_offers_every_kind_without_a_window(self):
        html = self.client.get(reverse('exam_home')).content.decode()
        # «Создать» is one button; its list of kinds stays closed until it is pressed.
        self.assertIn('class="fh-menu" id="fh-menu" role="menu" hidden', html)
        self.assertNotIn('<details class="ex-card ex-create"', html)
        # The box of the code is a quiet field at the bottom, not a card beside the forms.
        self.assertIn('class="fh-code"', html)
        self.assertNotIn('<aside>', html)
        self.assertNotIn('name="title"', html)
        for code, _name in exams.KINDS:
            self.assertIn('name="kind" value="%s"' % code, html)
        self.assertIn('value="live"', html)
        self.assertIn('data-view="grid"', html)

    def test_one_press_makes_a_form_and_opens_the_editor(self):
        response = self.client.post(reverse('exam_new'), {'kind': 'form'})
        exam = Exam.objects.get(author=self.user.profile)
        self.assertRedirects(response, reverse('exam_questions', args=[exam.key]) + '?new=1',
                             fetch_redirect_response=False)
        self.assertEqual(exam.title, 'Новая форма')
        self.assertTrue(exam.is_plain)
        self.client.post(reverse('exam_new'), {'kind': 'control', 'mode': 'live'})
        test = Exam.objects.filter(author=self.user.profile, kind='control').get()
        self.assertEqual(test.mode, Exam.LIVE)
        self.assertEqual(test.title, 'Новый тест')
        # As in Google Forms a form takes answers at once; a test waits for the teacher to open it.
        self.assertTrue(exam.is_open)
        self.assertFalse(test.is_open)

    def test_my_results_leave_out_the_teachers_own_forms(self):
        self.client.post(reverse('exam_new'), {'kind': 'form'})
        exam = Exam.objects.get(author=self.user.profile)
        ExamAttempt.objects.create(exam=exam, profile=self.user.profile, status=ExamAttempt.SUBMITTED)
        other = make_exam(teacher('starttwo'))
        ExamAttempt.objects.create(exam=other, profile=self.user.profile, status=ExamAttempt.SUBMITTED)
        works = [w.exam_id for w in self.client.get(reverse('exam_home')).context['works']]
        self.assertEqual(works, [other.id])

    def test_a_code_not_found_shows_its_box_to_a_teacher_too(self):
        page = self.client.get(reverse('exam_enter'), {'code': '999999'})
        self.assertEqual(page.status_code, 404)
        self.assertContains(page, 'Форма с таким кодом не найдена', status_code=404)
        self.assertContains(page, 'name="code"', status_code=404)

    def test_the_list_sorts_by_title(self):
        for kind in ('form', 'control'):
            self.client.post(reverse('exam_new'), {'kind': kind})
        Exam.objects.filter(kind='form').update(title='Я последняя')
        Exam.objects.filter(kind='control').update(title='А первая')
        html = self.client.get(reverse('exam_home'), {'sort': 'title'}).content.decode()
        self.assertLess(html.index('А первая'), html.index('Я последняя'))
        html = self.client.get(reverse('exam_home'), {'sort': 'bad'}).content.decode()
        self.assertIn('А первая', html)

    def test_preset_follows_google_forms(self):
        cfg = exams.preset('form')
        self.assertFalse(cfg['graded'])
        self.assertEqual(cfg['show_result'], 'none')
        self.assertEqual(cfg['protection'], 'off')
        for item in exams.PROTECTION_ITEMS:
            self.assertFalse(cfg[item], item)
        self.assertFalse(cfg['one_per_page'])
        self.assertFalse(cfg['shuffle_questions'])
        self.assertFalse(cfg['shuffle_options'])
        self.assertTrue(cfg['guests'])
        self.assertTrue(cfg['anonymous'])
        self.assertFalse(cfg['require_name'])
        self.assertEqual(cfg['attempts'], 0)
        self.assertEqual(cfg['duration'], 0)
        self.assertEqual(exams.clean_settings(cfg, 'form', base=exams.preset('form')), cfg)

    def test_tests_are_not_plain(self):
        user = teacher('plainteacher2')
        self.assertFalse(make_exam(user, 'control').is_plain)
        self.assertTrue(make_exam(user, 'survey').is_plain)


@override_settings(LANGUAGE_CODE='ru')
class CleanPageTest(TestCase):
    def setUp(self):
        self.teacher = teacher('cleanteacher')
        self.exam = make_exam(self.teacher, 'form')
        self.exam.description = 'Пара слов о форме'
        self.exam.save()
        self.name = add(self.exam.pool, Q.TEXT, text='Ваше имя', required=True, data={'answers': []})
        self.note = add(self.exam.pool, Q.OPEN, text='Пожелания')

    def assertBare(self, page):
        html = page.content.decode()
        self.assertIn('<i id="bare-page" hidden></i>', html)   # the marker the styles key to
        self.assertNotIn('id="bottom-nav"', html)
        self.assertNotIn('<footer', html)
        self.assertNotIn('id="announcement"', html)

    def test_start_page_opens_the_form_by_itself(self):
        page = Client().get(reverse('exam_start', args=[self.exam.code]))
        self.assertEqual(page.status_code, 200)
        self.assertBare(page)
        self.assertContains(page, 'id="ex-autostart"')
        self.assertContains(page, "document.getElementById('ex-autostart').submit()")
        # A GET starts nothing.
        self.assertFalse(ExamAttempt.objects.filter(exam=self.exam).exists())

    def test_no_auto_start_when_something_is_asked(self):
        self.exam.settings = dict(self.exam.settings, password='123')
        self.exam.save()
        page = Client().get(reverse('exam_start', args=[self.exam.code]))
        self.assertNotContains(page, 'id="ex-autostart"')
        self.assertContains(page, 'name="password"')
        test = make_exam(self.teacher, 'control', guests=True)
        page = Client().get(reverse('exam_start', args=[test.code]))
        self.assertNotContains(page, 'id="ex-autostart"')
        self.assertBare(page)

    def test_take_page_is_bare_with_the_head_of_the_form(self):
        client = Client()
        client.post(reverse('exam_go', args=[self.exam.code]))
        page = client.get(reverse('exam_take', args=[self.exam.code]))
        self.assertEqual(page.status_code, 200)
        self.assertBare(page)
        self.assertContains(page, 'ex-form-head')
        self.assertContains(page, 'Пара слов о форме')
        self.assertContains(page, 'Обязательный вопрос')
        self.assertTrue(page.context['config']['plain'])
        self.assertContains(page, 'Отправить')

    def test_teacher_pages_keep_the_menu(self):
        page = logged(self.teacher).get(reverse('exam_dashboard', args=[self.exam.key]))
        self.assertNotIn('bare-page', page.content.decode())

    def test_overview_of_a_form_lists_responses_by_time_without_points(self):
        url = self.send(Client())
        self.assertTrue(url)
        page = logged(self.teacher).get(reverse('exam_dashboard', args=[self.exam.key])).content.decode()
        self.assertIn('Последние ответы', page)
        self.assertNotIn(' / ', page.split('Последние ответы')[1].split('</table>')[0])
        self.assertNotIn('Проверка ИИ', page)

    def send(self, client, open_text='Спасибо'):
        client.post(reverse('exam_go', args=[self.exam.code]))
        config = client.get(reverse('exam_take', args=[self.exam.code])).context['config']
        url = reverse('exam_answer', args=[self.exam.code])
        for q in config['questions']:
            value = 'Айбек' if q['type'] == 'text' else open_text
            self.assertEqual(post_json(client, url, {'index': q['i'], 'value': value}).status_code, 200)
        data = post_json(client, reverse('exam_submit', args=[self.exam.code]), {}).json()
        return data['url']

    def test_after_sending_the_default_text_and_no_checking(self):
        client = Client()
        url = self.send(client)
        attempt = ExamAttempt.objects.get(exam=self.exam)
        self.assertNotEqual(attempt.status, ExamAttempt.CHECKING)
        self.assertFalse(attempt.answers.filter(needs_review=True).exists())
        page = client.get(url)
        self.assertBare(page)
        self.assertContains(page, 'Ответ записан.')
        self.assertContains(page, 'Отправить ещё один ответ')
        self.assertNotContains(page, 'после проверки')
        self.assertNotContains(page, 'Работа сдана')
        # Under the card a way back to the site.
        html = page.content.decode()
        self.assertIn('<div class="ex-home-row"><a class="ex-btn" href="/">', html)
        self.assertLess(html.index('ex-done-card'), html.index('ex-home-row'))
        # «Отправить ещё один ответ» opens the form again at once.
        again = client.get(reverse('exam_start', args=[self.exam.code]) + '?again=1')
        self.assertContains(again, 'id="ex-autostart"')
        self.assertNotContains(client.get(reverse('exam_start', args=[self.exam.code])), 'id="ex-autostart"')

    def test_after_sending_the_text_of_the_author(self):
        self.exam.settings = dict(self.exam.settings, after_message='Спасибо! Данные получены.')
        self.exam.save()
        client = Client()
        page = client.get(self.send(client))
        self.assertContains(page, 'Спасибо! Данные получены.')
        self.assertNotContains(page, 'Ответ записан.')

    def test_settings_have_the_text_after_sending(self):
        page = logged(self.teacher).get(reverse('exam_settings', args=[self.exam.key]))
        self.assertContains(page, 'Текст после отправки')
        self.assertContains(page, 'placeholder="Ответ записан."')

    def test_marked_tests_still_wait_for_checking(self):
        student = create_user(username='plainstudent')
        test = make_exam(self.teacher, 'control', protection='off', fullscreen=False)
        add(test.pool, Q.OPEN, text='Объясните ответ подробно')
        client = logged(student)
        client.post(reverse('exam_go', args=[test.code]))
        config = client.get(reverse('exam_take', args=[test.code])).context['config']
        post_json(client, reverse('exam_answer', args=[test.code]), {'index': config['questions'][0]['i'],
                                                                     'value': 'Потому что так'})
        url = post_json(client, reverse('exam_submit', args=[test.code]), {}).json()['url']
        self.assertEqual(ExamAttempt.objects.get(exam=test).status, ExamAttempt.CHECKING)
        page = client.get(url)
        self.assertContains(page, 'после проверки')
        self.assertContains(page, 'На главную')


class ReleaseReviewsMigrationTest(TestCase):
    def test_ungraded_forms_leave_checking(self):
        import importlib
        from django.apps import apps as global_apps
        from judge.models import Exam, ExamAnswer, ExamAttempt
        release = importlib.import_module('judge.migrations.0269_forms_no_review_without_marks').release
        owner = create_user(username='relowner')
        poll = make_exam(owner, kind='survey')
        test = make_exam(owner, kind='control')
        rows = []
        for exam in (poll, test):
            attempt = ExamAttempt.objects.create(exam=exam, profile=owner.profile, number=1, status='checking',
                                                 variant=[])
            answer = ExamAnswer.objects.create(attempt=attempt, index=0, value='текст', needs_review=True)
            rows.append((attempt, answer))
        release(global_apps, None)
        (a1, x1), (a2, x2) = rows
        x1.refresh_from_db(), a1.refresh_from_db(), x2.refresh_from_db(), a2.refresh_from_db()
        self.assertEqual((x1.needs_review, a1.status), (False, 'checked'))
        self.assertEqual((x2.needs_review, a2.status), (True, 'checking'))
        self.assertTrue(Exam.objects.filter(id=poll.id).exists())
