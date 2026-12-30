"""The answers of a form as in Google Forms: the summary with charts, one question, one response at a time, and the
answer table in Excel."""
from datetime import date, datetime
from io import BytesIO

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.models import ExamAnswer, ExamAttempt, QuizQuestion as Q
from judge.models.tests.util import create_user
from judge.test_exams import add, logged, make_exam, post_json, teacher
from judge.utils import form_answers


class PieTest(SimpleTestCase):
    def test_slices_and_colours(self):
        bars = [{'label': 'Да', 'count': 3, 'share': 75}, {'label': 'Нет', 'count': 1, 'share': 25},
                {'label': 'Не знаю', 'count': 0, 'share': 0}]
        slices = form_answers.pie(bars)
        self.assertEqual(len(slices), 2)                    # an empty option draws nothing
        self.assertTrue(slices[0]['d'].startswith('M100 100L100 4A96 96 0 1 1 '))   # from the top, the big arc
        self.assertEqual(slices[0]['share'], 75)
        self.assertEqual(slices[1]['share'], 25)
        self.assertEqual([b['color'] for b in bars], list(form_answers.PALETTE[:3]))
        self.assertIn('tx', slices[0])

    def test_one_answer_is_a_whole_circle(self):
        slices = form_answers.pie([{'label': 'Да', 'count': 2}, {'label': 'Нет', 'count': 0}])
        self.assertTrue(slices[0]['full'])
        self.assertEqual((slices[0]['tx'], slices[0]['ty']), (100, 100))


@override_settings(LANGUAGE_CODE='ru')
class FormAnswersTest(TestCase):
    def setUp(self):
        self.teacher = teacher('anteacher')
        self.exam = make_exam(self.teacher, 'survey', graded=False, guests=False, anonymous=False,
                              shuffle_questions=False, shuffle_options=False)
        pool = self.exam.pool
        self.like = add(pool, Q.SINGLE, [('Да', False), ('Нет', False)], text='Понравилось?')
        self.langs = add(pool, Q.MULTI, [('Python', False), ('C++', False), ('Java', False)], text='Языки')
        add(pool, Q.SECTION, data={'title': 'Часть 2'})
        self.scale = add(pool, Q.SCALE, text='Оценка', data={'min': 1, 'max': 5, 'left': 'плохо', 'right': 'отлично'})
        self.grid = add(pool, Q.GRID, text='Уроки', data={'rows': ['Математика', 'Физика'], 'cols': ['Плохо', 'Хорошо'],
                                                          'multi': False})
        self.city = add(pool, Q.TEXT, text='Город')
        self.age = add(pool, Q.NUMBER, text='Возраст', data={'answer': 0})
        self.born = add(pool, Q.DATE, text='Дата рождения')
        self.wake = add(pool, Q.TIME, text='Подъём')
        self.users = [create_user(username='anstudent%d' % n) for n in range(3)]
        answers = (
            {'like': 0, 'langs': [0, 1], 'scale': 5, 'grid': [1, 1], 'city': 'Ош', 'age': 17, 'born': '2009-03-01',
             'wake': '07:30'},
            {'like': 0, 'langs': [0], 'scale': 4, 'grid': [1, 0], 'city': 'ош', 'age': 18, 'born': '2008-01-02',
             'wake': '06:45'},
            {'like': 1, 'langs': [2], 'scale': 4, 'grid': [0, None], 'city': 'Бишкек', 'age': 16, 'born': None,
             'wake': None},
        )
        for user, values in zip(self.users, answers):
            self.fill(user, values)

    def fill(self, user, values):
        client = logged(user)
        client.post(reverse('exam_go', args=[self.exam.code]))
        config = client.get(reverse('exam_take', args=[self.exam.code])).context['config']
        questions = config['questions']
        url = reverse('exam_answer', args=[self.exam.code])

        def option(index, n):
            return questions[index]['options'][n]['id']
        plan = [(0, option(0, values['like'])), (1, [option(1, n) for n in values['langs']]), (3, values['scale']),
                (4, values['grid']), (5, values['city']), (6, values['age']), (7, values['born']),
                (8, values['wake'])]
        for index, value in plan:
            if value is not None:
                response = post_json(client, url, {'index': index, 'value': value})
                self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(post_json(client, reverse('exam_submit', args=[self.exam.code]), {}).status_code, 200)

    def page(self, **params):
        return logged(self.teacher).get(reverse('exam_answers', args=[self.exam.key]), params)

    def test_summary_has_charts(self):
        page = self.page()
        self.assertEqual(page.context['sub'], 'responses')
        self.assertEqual(page.context['done_count'], 3)
        self.assertContains(page, 'Ответов: 3')
        self.assertContains(page, 'exam/answers.css')
        summary = page.context['summary']
        self.assertEqual([r['kind'] for r in summary],
                         ['pie', 'bars', 'section', 'scale', 'grid', 'list', 'list', 'list', 'list'])
        like, langs, _section, scale, grid, city, age, born, wake = summary
        self.assertEqual([b['count'] for b in like['bars']], [2, 1])
        self.assertEqual([b['share'] for b in like['bars']], [66.7, 33.3])
        self.assertEqual(len(like['slices']), 2)
        self.assertContains(page, '<svg class="an-pie-svg"')
        self.assertEqual([(b['count'], b['width']) for b in langs['bars']], [(2, 67), (1, 33), (1, 33)])
        self.assertEqual([b['count'] for b in scale['bars']], [0, 0, 0, 2, 1])
        self.assertEqual(scale['average'], 4.33)
        self.assertEqual(scale['bars'][3]['height'], 100)
        self.assertEqual([r['counts'] for r in grid['grid']], [[1, 2], [1, 1]])
        self.assertEqual(city['items'], [{'text': 'Ош', 'count': 2}, {'text': 'Бишкек', 'count': 1}])
        self.assertEqual(age['average'], 17)
        self.assertEqual({i['text'] for i in born['items']}, {'01.03.2009', '02.01.2008'})
        self.assertEqual(born['count'], 2)
        self.assertEqual(wake['count'], 2)
        self.assertContains(page, 'Часть 2')
        self.assertIsNone(page.context['insights'])

    def test_long_lists_fold(self):
        rows = form_answers.summary_row({'qid': 1, 'type': Q.TEXT, 'source_text': 'Имя'})
        for n in range(70):
            answer = ExamAnswer(value='ответ %d' % n)
            form_answers.add_to_summary(rows, {'type': Q.TEXT, 'qid': 1}, answer)
        form_answers.finish_summary(rows)
        self.assertEqual(len(rows['items']), 50)
        self.assertEqual(len(rows['extra']), 20)
        self.assertEqual(rows['more'], 0)

    def test_question_view(self):
        page = self.page(tab='question')
        self.assertEqual(page.context['current']['qid'], self.like.id)
        self.assertIsNone(page.context['prev_q'])
        self.assertEqual(page.context['next_q'], self.langs.id)
        self.assertEqual(len(page.context['choices']), 8)          # the section is not a question
        page = self.page(tab='question', q=self.city.id)
        found = page.context['found']
        self.assertEqual(found['count'], 3)
        self.assertEqual(found['groups'], [{'text': 'Ош', 'count': 2}, {'text': 'Бишкек', 'count': 1}])
        page = self.page(tab='question', q=self.langs.id)
        self.assertEqual({(g['text'], g['count']) for g in page.context['found']['groups']},
                         {('Python, C++', 1), ('Python', 1), ('Java', 1)})
        self.assertContains(page, 'Python, C++')
        # an unknown question opens the first one
        self.assertEqual(self.page(tab='question', q='x').context['current']['qid'], self.like.id)

    def test_individual_view(self):
        page = self.page(tab='individual')
        self.assertEqual(page.context['n'], 1)
        self.assertEqual(len(page.context['jumps']), 3)
        self.assertContains(page, '1 из 3')
        first = ExamAttempt.objects.get(exam=self.exam, profile=self.users[0].profile)
        self.assertEqual(page.context['response'].id, first.id)
        rows = page.context['rows']
        self.assertEqual([r['kind'] for r in rows],
                         ['choice', 'choice', 'section', 'scale', 'grid', 'text', 'text', 'text', 'text'])
        self.assertEqual([o['on'] for o in rows[0]['options']], [True, False])
        self.assertEqual([o['on'] for o in rows[1]['options']], [True, True, False])
        self.assertTrue(rows[1]['multi'])
        self.assertEqual([c['v'] for c in rows[3]['scale']['values'] if c['on']], [5])
        self.assertEqual([line['cells'] for line in rows[4]['grid']['rows']], [[False, True], [False, True]])
        self.assertEqual([r.get('text') for r in rows[5:]], ['Ош', '17', '01.03.2009', '07:30'])
        self.assertContains(page, 'anstudent0')
        self.assertContains(page, reverse('exam_attempt', args=[self.exam.key, first.id]))
        last = self.page(tab='individual', n=99)
        self.assertEqual(last.context['n'], 3)
        self.assertEqual([r.get('text') for r in last.context['rows'][7:]], ['', ''])
        self.assertContains(last, 'нет ответа')

    def test_anonymous_form_hides_names(self):
        self.exam.settings['anonymous'] = True
        self.exam.save()
        for tab in ('responses', 'question', 'individual'):
            self.assertNotContains(self.page(tab=tab), 'anstudent0')

    def test_empty_form(self):
        empty = make_exam(self.teacher, 'survey', graded=False)
        client = logged(self.teacher)
        for tab in ('responses', 'question', 'individual'):
            page = client.get(reverse('exam_answers', args=[empty.key]), {'tab': tab})
            self.assertEqual(page.status_code, 200)
        add(empty.pool, Q.TEXT, text='Отзыв')
        page = client.get(reverse('exam_answers', args=[empty.key]), {'tab': 'individual'})
        self.assertContains(page, 'Ответов нет')
        page = client.get(reverse('exam_answers', args=[empty.key]))
        self.assertContains(page, 'Ответов: 0')

    def test_excel_sheet(self):
        from openpyxl import load_workbook
        response = logged(self.teacher).get(reverse('exam_export', args=[self.exam.key]))
        self.assertEqual(response.status_code, 200)
        book = load_workbook(BytesIO(response.content))
        self.assertEqual(book.sheetnames, ['Ответы'])
        self.assertEqual(book.active.title, 'Ответы')
        sheet = book['Ответы']
        rows = list(sheet.iter_rows(values_only=True))
        self.assertEqual(rows[0], ('Отметка времени', 'ФИО', 'Логин', 'Понравилось?', 'Языки', 'Оценка', 'Уроки',
                                   'Город', 'Возраст', 'Дата рождения', 'Подъём'))
        self.assertEqual(len(rows), 4)
        first = rows[1]
        self.assertIsInstance(first[0], datetime)
        self.assertEqual(first[2], 'anstudent0')
        self.assertEqual(first[3:], ('Да', 'Python, C++', 5, 'Математика: Хорошо; Физика: Хорошо', 'Ош', 17,
                                     datetime(2009, 3, 1), '07:30'))
        self.assertEqual(rows[3][9:], (None, None))
        self.assertEqual(sheet['A2'].number_format, 'dd.mm.yyyy hh:mm')
        self.assertEqual(sheet['J2'].number_format, 'dd.mm.yyyy')
        self.assertTrue(sheet['A1'].font.bold)
        self.assertEqual(sheet.freeze_panes, 'A2')
        self.assertEqual(sheet.auto_filter.ref, 'A1:K4')
        self.assertTrue(sheet['H2'].alignment.wrap_text)
        self.assertLessEqual(sheet.column_dimensions['D'].width, 60)

    def test_excel_value(self):
        entry = {'type': Q.DATE, 'qid': 1}
        self.assertEqual(form_answers.excel_value(entry, '2010-05-01'), date(2010, 5, 1))
        self.assertEqual(form_answers.excel_value({'type': Q.TEXT}, '=SUM(A1)'), "'=SUM(A1)")
        self.assertEqual(form_answers.excel_value({'type': Q.FILE}, {'file': 'x', 'name': 'a.png'}), 'a.png')
        self.assertIsNone(form_answers.excel_value({'type': Q.TEXT}, None))


@override_settings(LANGUAGE_CODE='ru')
class GradedAnswersTest(TestCase):
    def test_scores_in_summary_and_excel(self):
        from openpyxl import load_workbook
        owner = teacher('angraded')
        exam = make_exam(owner, 'homework', shuffle_questions=False, shuffle_options=False, protection='off')
        question = add(exam.pool, Q.SINGLE, [('4', True), ('5', False)], text='2 + 2')
        for n, pick in enumerate((0, 0, 1)):
            client = logged(create_user(username='angr%d' % n))
            client.post(reverse('exam_go', args=[exam.code]))
            config = client.get(reverse('exam_take', args=[exam.code])).context['config']
            post_json(client, reverse('exam_answer', args=[exam.code]),
                      {'index': 0, 'value': config['questions'][0]['options'][pick]['id']})
            post_json(client, reverse('exam_submit', args=[exam.code]), {})
        teacher_client = logged(owner)
        page = teacher_client.get(reverse('exam_answers', args=[exam.key]))
        row = page.context['summary'][0]
        self.assertEqual(row['qid'], question.id)
        self.assertEqual(row['right_share'], 67)
        self.assertTrue(row['bars'][0]['correct'])
        self.assertEqual(page.context['insights']['average'], 66.7)
        self.assertContains(page, '?tab=summary')              # the old tools stay reachable
        self.assertContains(page, '?tab=review')
        book = load_workbook(BytesIO(teacher_client.get(reverse('exam_export', args=[exam.key])).content))
        self.assertEqual(book.sheetnames[0], 'Ответы')
        self.assertIn('Итоги', book.sheetnames)
        self.assertIn('Подробно', book.sheetnames)
        rows = list(book['Ответы'].iter_rows(values_only=True))
        self.assertEqual(rows[0][:4], ('Отметка времени', 'Баллы', 'Из', 'Оценка'))
        self.assertEqual(sorted(r[1] for r in rows[1:]), [0, 1, 1])
        self.assertEqual(rows[0][-1], '2 + 2')
