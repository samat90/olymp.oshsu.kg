"""The builder of a form in the manner of Google Forms: its page, the head of the form, the new types of questions
(list, scale, grid, date, time, file, section), the preview, the summary of the answers and the files."""
import glob
import json
import os
import re
import shutil
import tempfile

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.models import ExamAnswer, ExamAttempt, QuizOption, QuizQuestion as Q
from judge.test_exams import add, logged, make_exam, post_json, teacher
from judge.models.tests.util import create_user
from judge.utils import exams, quiz_scoring as scoring
from judge.utils.form_i18n import JS_STRINGS
from judge.utils.quiz_import import QuestionError, clean_question, problems


def api(quiz, path=''):
    return reverse('quiz_api_data', args=[quiz.key]) + path


@override_settings(LANGUAGE_CODE='ru')
class BuilderPageTest(TestCase):
    def setUp(self):
        self.teacher = teacher('fbteacher')
        self.exam = make_exam(self.teacher, 'survey', graded=False)
        add(self.exam.pool, Q.SINGLE, [('Да', False), ('Нет', False)])
        self.client = logged(self.teacher)

    def test_page_has_the_builder(self):
        page = self.client.get(reverse('exam_questions', args=[self.exam.key]))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'id="fb-list"')
        self.assertContains(page, 'exam/builder.js')
        self.assertContains(page, 'id="fb-title"')
        config = page.context['config']
        self.assertFalse(config['graded'])
        codes = [t['code'] for t in config['types']]
        self.assertEqual(codes[:10], ['text', 'open', 'single', 'multi', 'dropdown', 'scale', 'grid', 'date', 'time',
                                      'file'])
        self.assertIn('section', codes)
        # Every type has its own icon in the list of types, as in Google Forms.
        icons = {t['code']: t['icon'] for t in config['types']}
        self.assertEqual((icons['text'], icons['open'], icons['date']), ('fa-minus', 'fa-align-left', 'fa-calendar'))
        main = [icons[c] for c in codes[:10]]
        self.assertTrue(all(i.startswith('fa-') for i in main))
        self.assertEqual(len(set(main)), len(main))
        # A survey needs no correct answers: no warning about them.
        self.assertEqual(config['questions'][0]['problems'], [])

    def test_bank_has_the_builder_too(self):
        page = self.client.get(reverse('exam_bank_edit'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'id="fb-list"')
        self.assertTrue(page.context['config']['bank'])

    def test_head_of_the_form(self):
        url = reverse('exam_meta', args=[self.exam.key])
        data = post_json(self.client, url, {'title': '  Анкета   выпускника ', 'description': 'Пара слов'}).json()
        self.assertEqual(data['title'], 'Анкета выпускника')
        self.exam.refresh_from_db()
        self.assertEqual((self.exam.title, self.exam.description), ('Анкета выпускника', 'Пара слов'))
        self.assertEqual(post_json(self.client, url, {'title': ' '}).status_code, 400)
        self.assertTrue(post_json(self.client, url, {'graded': True}).json()['graded'])
        self.exam.refresh_from_db()
        self.assertTrue(exams.settings_of(self.exam)['graded'])
        other = logged(teacher('fbother'))
        self.assertEqual(post_json(other, url, {'title': 'x'}).status_code, 404)

    def test_marking_correct_answers_follows_the_mode(self):
        question = self.exam.pool.questions.get()
        self.assertEqual(self.client.get(api(self.exam.pool)).json()['questions'][0]['problems'], [])
        post_json(self.client, reverse('exam_meta', args=[self.exam.key]), {'graded': True})
        problems_now = self.client.get(api(self.exam.pool)).json()['questions'][0]['problems']
        self.assertIn('Отметьте верный вариант', problems_now)
        self.assertEqual(question.options.count(), 2)

    def test_new_types_are_added_and_saved(self):
        for type in Q.FORM_ONLY:
            data = post_json(self.client, api(self.exam.pool, 'question/'), {'type': type, 'after': None}).json()
            self.assertEqual(data['question']['type'], type, data)
        grid = self.exam.pool.questions.get(type=Q.GRID)
        payload = {'type': 'grid', 'text': 'Оцените уроки', 'data': {'rows': ['Математика', 'Физика'],
                                                                     'cols': ['Плохо', 'Хорошо'], 'multi': False},
                   'options': [], 'points': 1, 'topic': '', 'rubric': {}}
        saved = post_json(self.client, api(self.exam.pool, 'question/%d/' % grid.id), payload).json()['question']
        self.assertEqual(saved['data']['rows'], ['Математика', 'Физика'])
        self.assertEqual(saved['problems'], [])

    def test_a_form_takes_a_long_list(self):
        dropdown = post_json(self.client, api(self.exam.pool, 'question/'), {'type': 'dropdown'}).json()['question']
        options = [{'id': None, 'text': 'Город %d' % n, 'is_correct': False} for n in range(25)]
        saved = post_json(self.client, api(self.exam.pool, 'question/%d/' % dropdown['id']),
                          {'type': 'dropdown', 'text': 'Город', 'data': {}, 'options': options, 'points': 1,
                           'rubric': {}}).json()['question']
        self.assertEqual(len(saved['options']), 25)

    def test_quizzes_do_not_get_the_form_types(self):
        from judge.models import Quiz
        from judge.views.quiz_editor import new_key
        quiz = Quiz.objects.create(author=self.teacher.profile, title='Игра', key=new_key())
        response = post_json(self.client, api(quiz, 'question/'), {'type': 'scale'})
        self.assertEqual(response.status_code, 400)
        page = self.client.get(reverse('quiz_edit', args=[quiz.key]))
        self.assertNotIn('scale', [t['code'] for t in page.context['config']['types']])
        # And a quiz keeps its four options of a game.
        with self.assertRaises(QuestionError):
            clean_question({'type': 'single', 'options': [{'text': str(n)} for n in range(6)]})


class FormTypesTest(SimpleTestCase):
    def test_clean_data(self):
        payload = {'type': 'scale', 'data': {'min': 0, 'max': 10, 'left': 'нет', 'right': 'да'}}
        fields, _options = clean_question(payload, form=True)
        self.assertEqual(fields['data'], {'min': 0, 'max': 10, 'left': 'нет', 'right': 'да'})
        with self.assertRaises(QuestionError):
            clean_question({'type': 'scale', 'data': {'min': 3, 'max': 5}}, form=True)
        fields, _options = clean_question({'type': 'file', 'data': {'kind': 'exe', 'size': 500}}, form=True)
        self.assertEqual(fields['data'], {'kind': 'any', 'size': 10})
        fields, _options = clean_question({'type': 'section', 'text': 'Про вас', 'data': {'title': 'Часть 1'}},
                                          form=True)
        self.assertEqual(fields['data'], {'title': 'Часть 1'})
        self.assertEqual(problems(fields, [], False), [])

    def test_answers_of_the_new_types(self):
        key = {'type': 'scale', 'min': 1, 'max': 5}
        self.assertEqual(scoring.clean_value(key, '4'), 4)
        self.assertIsNone(scoring.clean_value(key, 9))
        key = {'type': 'grid', 'rows': 2, 'cols': 3, 'multi': False}
        self.assertEqual(scoring.clean_value(key, [2, None]), [2, None])
        self.assertIsNone(scoring.clean_value(key, [3, 0]))
        self.assertIsNone(scoring.clean_value(key, [None, None]))
        key['multi'] = True
        self.assertEqual(scoring.clean_value(key, [[2, 0, 2], []]), [[0, 2], []])
        self.assertEqual(scoring.clean_value({'type': 'date'}, '2026-12-23'), '2026-12-23')
        self.assertIsNone(scoring.clean_value({'type': 'date'}, '2026-13-40'))
        self.assertEqual(scoring.clean_value({'type': 'time'}, '09:05'), '09:05')
        self.assertIsNone(scoring.clean_value({'type': 'time'}, '25:00'))
        self.assertIsNone(scoring.clean_value({'type': 'section'}, 'x'))

    def test_script_strings_are_listed(self):
        call = re.compile(r"\bL\('((?:[^'\\]|\\.)*)'\)")
        found = set()
        for path in glob.glob(os.path.join(settings.BASE_DIR, 'resources', 'exam', 'builder.js')):
            with open(path, encoding='utf-8') as f:
                found.update(re.sub(r"\\(.)", r"\1", s) for s in call.findall(f.read()))
        self.assertTrue(found)
        self.assertEqual(sorted(found - set(JS_STRINGS)), [])
        self.assertEqual(sorted(set(JS_STRINGS) - found), [])


@override_settings(LANGUAGE_CODE='ru')
class FormFillTest(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.teacher = teacher('fillteacher')
        self.student = create_user(username='fillstudent')
        self.exam = make_exam(self.teacher, 'survey', graded=False, guests=False, anonymous=False,
                              shuffle_questions=True)
        pool = self.exam.pool
        add(pool, Q.SECTION, text='Немного о вас', data={'title': 'Часть 1'})
        self.city = add(pool, Q.DROPDOWN, [('Ош', False), ('Бишкек', False), ('Нарын', False)], text='Город')
        scale = {'min': 1, 'max': 5, 'left': 'нет', 'right': 'очень'}
        self.scale = add(pool, Q.SCALE, text='Нравится ли урок', data=scale, required=True)
        add(pool, Q.SECTION, data={'title': 'Часть 2'})
        grid = {'rows': ['Математика', 'Физика'], 'cols': ['Плохо', 'Норм', 'Отлично'], 'multi': False}
        self.grid = add(pool, Q.GRID, text='Оцените', data=grid)
        self.date = add(pool, Q.DATE, text='Дата рождения')
        self.time = add(pool, Q.TIME, text='Во сколько встаёте')
        self.file = add(pool, Q.FILE, text='Фото работы', data={'kind': 'image', 'size': 1})
        self.client = logged(self.student)

    def start(self, client):
        client.post(reverse('exam_go', args=[self.exam.code]))
        return client.get(reverse('exam_take', args=[self.exam.code])).context['config']

    def test_sections_keep_order_and_are_not_numbered(self):
        config = self.start(self.client)
        types = [q['type'] for q in config['questions']]
        self.assertEqual(types, ['section', 'dropdown', 'scale', 'section', 'grid', 'date', 'time', 'file'])
        self.assertEqual(config['total'], 6)
        self.assertEqual([q.get('num') for q in config['questions']], [0, 1, 2, 0, 3, 4, 5, 6])
        self.assertEqual(config['questions'][0]['title'], 'Часть 1')
        self.assertEqual(config['questions'][2]['scale']['right'], 'очень')
        self.assertIn('.png', config['questions'][7]['file']['accept'])
        response = post_json(self.client, reverse('exam_answer', args=[self.exam.code]), {'index': 0, 'value': 'x'})
        self.assertEqual(response.status_code, 400)

    def fill(self, client, config, scale=4):
        url = reverse('exam_answer', args=[self.exam.code])
        city = config['questions'][1]['options'][1]['id']
        for index, value in ((1, city), (2, scale), (4, [2, 0]), (5, '2010-05-01'), (6, '07:30')):
            response = post_json(client, url, {'index': index, 'value': value})
            self.assertEqual(response.status_code, 200, response.content)

    def test_fill_upload_and_summary(self):
        config = self.start(self.client)
        submit = reverse('exam_submit', args=[self.exam.code])
        response = post_json(self.client, submit, {})
        self.assertEqual(response.status_code, 400)          # the scale is required
        self.assertIn('2', response.json()['error'])          # by its number, not its place
        self.fill(self.client, config)
        # A file cannot be faked through the answer of the page.
        bad = post_json(self.client, reverse('exam_answer', args=[self.exam.code]),
                        {'index': 7, 'value': {'file': '../../settings.py', 'name': 'x'}})
        self.assertEqual(bad.status_code, 400)
        upload = reverse('exam_upload', args=[self.exam.code])
        wrong = self.client.post(upload, {'index': 7, 'file': SimpleUploadedFile('a.exe', b'MZ')})
        self.assertEqual(wrong.status_code, 400)
        big = self.client.post(upload, {'index': 7, 'file': SimpleUploadedFile('a.png', b'x' * (1024 * 1024 + 1))})
        self.assertEqual(big.status_code, 400)
        good = self.client.post(upload, {'index': 7, 'file': SimpleUploadedFile('работа.png', b'\x89PNG data')})
        self.assertEqual(good.status_code, 200, good.content)
        self.assertEqual(good.json()['value']['name'], 'работа.png')
        answer = ExamAnswer.objects.get(attempt__exam=self.exam, index=7)
        self.assertTrue(os.path.isfile(os.path.join(self.media, 'form-files', answer.value['file'])))
        again = self.client.post(upload, {'index': 7, 'file': SimpleUploadedFile('новая.png', b'\x89PNG 2')})
        self.assertEqual(again.status_code, 200)
        self.assertFalse(os.path.isfile(os.path.join(self.media, 'form-files', answer.value['file'])))
        faked = self.client.post(upload, {'index': 7, 'file': SimpleUploadedFile('photo.png', b'MZ\x90\x00 program')})
        self.assertEqual(faked.status_code, 400)                # a program under a picture's name
        self.assertEqual(post_json(self.client, submit, {}).status_code, 200)

        answer.refresh_from_db()
        file_url = reverse('exam_answer_file', args=[self.exam.code, answer.id])
        self.assertEqual(self.client.get(file_url).status_code, 200)
        self.assertEqual(logged(self.teacher).get(file_url).status_code, 200)
        self.assertEqual(Client().get(file_url).status_code, 404)
        self.assertEqual(logged(create_user(username='stranger')).get(file_url).status_code, 404)

        second = logged(create_user(username='fillstudent2'))
        self.fill(second, self.start(second), scale=5)
        post_json(second, submit, {})

        page = logged(self.teacher).get(reverse('exam_answers', args=[self.exam.key]))
        self.assertEqual(page.context['sub'], 'responses')        # a survey opens on the summary
        summary = page.context['summary']
        self.assertEqual([r['kind'] for r in summary],
                         ['section', 'pie', 'scale', 'section', 'grid', 'list', 'list', 'files'])
        city, scale, grid = summary[1], summary[2], summary[4]
        self.assertEqual([b['count'] for b in city['bars']], [0, 2, 0])
        self.assertEqual(scale['average'], 4.5)
        self.assertEqual(grid['grid'][0]['counts'], [0, 0, 2])
        self.assertEqual(summary[5]['items'][0], {'text': '01.05.2010', 'count': 2})
        self.assertEqual(len(summary[7]['files']), 1)
        self.assertContains(page, file_url)
        self.assertContains(page, 'Отлично')

        attempt = ExamAttempt.objects.get(exam=self.exam, profile=self.student.profile)
        page = logged(self.teacher).get(reverse('exam_attempt', args=[self.exam.key, attempt.id]))
        self.assertContains(page, 'Математика: Отлично; Физика: Плохо')
        self.assertContains(page, 'Часть 2')
        self.assertContains(page, file_url)
        export = logged(self.teacher).get(reverse('exam_export', args=[self.exam.key]))
        self.assertEqual(export.status_code, 200)
        printed = logged(self.teacher).get(reverse('exam_print', args=[self.exam.key]))
        self.assertEqual(printed.status_code, 200)

    def test_preview_saves_nothing(self):
        client = logged(self.teacher)
        page = client.get(reverse('exam_preview', args=[self.exam.key]))
        self.assertEqual(page.status_code, 200)
        self.assertTrue(page.context['config']['preview'])
        self.assertEqual(len(page.context['config']['questions']), 8)
        self.assertContains(page, 'Предпросмотр')
        self.assertFalse(ExamAttempt.objects.filter(exam=self.exam).exists())
        self.assertEqual(logged(self.student).get(reverse('exam_preview', args=[self.exam.key])).status_code, 404)

    def test_blocks_never_pick_a_section(self):
        from judge.models import ExamBlock
        ExamBlock.objects.create(exam=self.exam, source=ExamBlock.POOL, count=50)
        variant = exams.build_variant(self.exam, 'seed', exams.settings_of(self.exam))
        self.assertNotIn('section', [e['type'] for e in variant])
        self.assertEqual(len(variant), 6)

    def test_options_of_a_dropdown_are_checked(self):
        self.exam.settings['graded'] = True
        self.exam.save()
        QuizOption.objects.filter(question=self.city, text='Ош').update(is_correct=True)
        config = self.start(self.client)
        right = [o['id'] for o in config['questions'][1]['options'] if o['text'] == 'Ош'][0]
        post_json(self.client, reverse('exam_answer', args=[self.exam.code]), {'index': 1, 'value': right})
        answer = ExamAnswer.objects.get(attempt__exam=self.exam, index=1)
        self.assertEqual(answer.auto_points, 1)
        self.assertEqual(json.loads(json.dumps(answer.value)), right)


class FormFilesTest(SimpleTestCase):
    def test_content_fits(self):
        from judge.utils.form_files import content_fits
        self.assertTrue(content_fits(b'%PDF-1.7', '.pdf'))
        self.assertFalse(content_fits(b'PK\x03\x04', '.pdf'))
        self.assertTrue(content_fits(b'PK\x03\x04', '.docx'))
        self.assertFalse(content_fits(b'\x7fELF', '.txt'))
        self.assertTrue(content_fits(b'print(1)', '.py'))
        self.assertFalse(content_fits(b'', '.txt'))

    def test_space_of_a_form_and_removal_with_the_answer(self):
        from judge.utils import form_files
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, True)
        with override_settings(MEDIA_ROOT=media), self.settings(FORM_FILES_ROOT=None):
            value = form_files.store(5, SimpleUploadedFile('a.txt', b'hello'), {'kind': 'any', 'size': 10})
            path = form_files.path_of(value)
            self.assertTrue(path and path.endswith('.txt') and '/form-files/5/' in path)
            self.assertFalse(os.path.exists(path + '.part'))
            with self.settings(FORM_FILES_ROOT=None):
                old = form_files.MAX_FORM_MB
                form_files.MAX_FORM_MB = 0
                try:
                    with self.assertRaises(form_files.FileError):
                        form_files.store(5, SimpleUploadedFile('b.txt', b'more'), {'kind': 'any', 'size': 10})
                finally:
                    form_files.MAX_FORM_MB = old
            from judge.signals import exam_answer_file_delete
            exam_answer_file_delete(ExamAnswer, ExamAnswer(value=value))
            self.assertFalse(os.path.exists(path))
