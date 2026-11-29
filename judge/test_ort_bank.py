"""The ORT bank edited on the site, sections, import, progress and the rounds on mistakes and weak topics,
and ready questions moved into courses and quizzes."""
from io import BytesIO, StringIO

from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from judge.models import Card, Course, CourseBlock, CourseLesson, CourseOption, CourseQuestion, Deck, GroupMember, \
    Homework, HomeworkItem, MiscConfig, OrtAttempt, OrtPassage, OrtQuestion, OrtSection, Quiz, QuizOption, \
    QuizQuestion, StudyGroup
from judge.models.tests.util import create_user
from judge.utils import classroom, ort, ort_bank, ort_content, ort_import, question_exchange


def make_question(**fields):
    values = {'key': 't-%d' % (OrtQuestion.objects.count() + 1), 'section': 'math', 'language': 'ru',
              'topic': 'Проценты', 'text': 'Вопрос %d' % (OrtQuestion.objects.count() + 1),
              'options': ['да', 'нет', 'может быть', 'никогда'], 'correct': 0}
    values.update(fields)
    return OrtQuestion.objects.create(**values)


def csv_file(*rows, header=';'.join(ort_import.COLUMNS), name='q.csv', encoding='utf-8-sig'):
    return SimpleUploadedFile(name, '\n'.join((header,) + rows).encode(encoding))


def csv_row(section='Математика', language='ru', topic='Т', text='Сколько?', options=('1', '2'), correct='1',
            explanation='', title='', passage=''):
    options = list(options) + [''] * (6 - len(options))
    return ';'.join([section, language, topic, text] + options + [correct, explanation, title, passage])


class Roles(TestCase):
    def setUp(self):
        cache.clear()
        self.student = create_user(username='stud')
        self.teacher = create_user(username='teach')
        self.teacher.profile.is_teacher = True
        self.teacher.profile.save()
        self.other = create_user(username='teach2')
        self.other.profile.is_teacher = True
        self.other.profile.save()
        self.admin = create_user(username='root', is_superuser=True, is_staff=True)

    def client_of(self, user=None):
        client = Client()
        if user:
            client.force_login(user)
        return client

    def post_question(self, user, url=None, **data):
        form = {'section': 'math', 'language': 'ru', 'topic': 'Дроби', 'text': '2 + 2 = ?', 'option0': '4',
                'option1': '5', 'correct': '0', 'active': '1', 'explanation': ''}
        form.update(data)
        return self.client_of(user).post(url or reverse('ort_bank_new'), form)


@override_settings(LANGUAGE_CODE='ru')
class BankAccessTests(Roles):
    PAGES = ('ort_bank', 'ort_bank_new', 'ort_bank_texts', 'ort_bank_text_new', 'ort_bank_import',
             'ort_bank_template')

    def test_guest_is_sent_to_sign_in_and_a_student_sees_nothing(self):
        for name in self.PAGES + ('ort_bank_sections',):
            self.assertEqual(self.client_of().get(reverse(name)).status_code, 302, name)
            self.assertEqual(self.client_of(self.student).get(reverse(name)).status_code, 404, name)
        question = make_question()
        response = self.client_of(self.student).post(reverse('ort_bank_action'),
                                                     {'action': 'delete', 'id': question.id})
        self.assertEqual(response.status_code, 404)
        self.assertFalse(OrtQuestion.objects.get(id=question.id).is_deleted)
        self.assertNotContains(self.client_of(self.student).get(reverse('ort_home')), reverse('ort_bank'))

    def test_teacher_and_admin_open_the_pages(self):
        make_question()
        for user in (self.teacher, self.admin):
            for name in self.PAGES:
                self.assertEqual(self.client_of(user).get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client_of(self.teacher).get(reverse('ort_bank_sections')).status_code, 404)
        self.assertEqual(self.client_of(self.admin).get(reverse('ort_bank_sections')).status_code, 200)

    def test_staff_without_the_permission_is_not_an_administrator(self):
        staff = create_user(username='helper', is_staff=True)
        self.assertFalse(ort_bank.can_manage(staff))
        staff.user_permissions.add(Permission.objects.get(codename='change_ortquestion'))
        staff = type(staff).objects.get(id=staff.id)
        self.assertTrue(ort_bank.is_admin(staff))


@override_settings(LANGUAGE_CODE='ru')
class BankEditingTests(Roles):
    def test_teacher_adds_changes_and_checks_a_question(self):
        self.assertEqual(self.post_question(self.teacher, checked='1').status_code, 302)
        question = OrtQuestion.objects.get(text='2 + 2 = ?')
        self.assertEqual((question.options, question.correct, question.author, question.verified_by),
                         (['4', '5'], 0, self.teacher.profile, self.teacher.profile))
        self.assertIsNotNone(question.edited_at)
        url = reverse('ort_bank_question', args=(question.id,))
        # A new wording saved without the mark is not checked any more.
        self.post_question(self.other, url=url, text='3 + 3 = ?', option0='6')
        question.refresh_from_db()
        self.assertEqual((question.text, question.verified_by, question.edited_by),
                         ('3 + 3 = ?', None, self.other.profile))

    def test_blank_lines_do_not_move_the_right_answer(self):
        self.post_question(self.teacher, option0='', option1='а', option2='', option3='б', correct='3')
        question = OrtQuestion.objects.get(text='2 + 2 = ?')
        self.assertEqual((question.options, question.correct), (['а', 'б'], 1))

    def test_bad_questions_are_refused_with_the_typed_text_kept(self):
        cases = ({'option1': ''}, {'option1': '4'}, {'correct': '5'}, {'correct': ''}, {'text': ' '},
                 {'section': 'nothing'}, {'language': 'de'}, {'passage': '999999'}, {'topic': 'х' * 61})
        for change in cases:
            response = self.post_question(self.teacher, **change)
            self.assertEqual(response.status_code, 200, change)
            self.assertContains(response, 'st-banner st-bad')
        self.assertFalse(OrtQuestion.objects.exists())

    def test_the_same_question_is_not_added_twice(self):
        self.post_question(self.teacher)
        self.assertContains(self.post_question(self.teacher, option0='5', option1='4', correct='1'),
                            'уже есть в банке')
        self.assertEqual(OrtQuestion.objects.count(), 1)

    def test_a_teacher_deletes_only_what_they_added(self):
        mine = make_question(author=self.teacher.profile)
        theirs = make_question(author=self.other.profile)
        shipped = make_question()
        ids = [mine.id, theirs.id, shipped.id]
        response = self.client_of(self.teacher).post(reverse('ort_bank_action'), {'action': 'delete', 'id': ids})
        self.assertIn('done=1&skipped=2', response.url)
        self.assertEqual(list(OrtQuestion.objects.filter(is_deleted=True)), [mine])
        self.client_of(self.admin).post(reverse('ort_bank_action'), {'action': 'delete', 'id': ids})
        self.assertEqual(OrtQuestion.objects.filter(is_deleted=True).count(), 3)
        self.client_of(self.admin).post(reverse('ort_bank_action'), {'action': 'restore', 'id': ids})
        self.assertEqual(OrtQuestion.objects.filter(is_deleted=False).count(), 3)

    def test_hidden_and_deleted_questions_leave_new_tests_but_stay_in_old_ones(self):
        shown, hidden, gone = make_question(), make_question(), make_question()
        attempt = ort.start(self.student.profile, OrtAttempt.TRAIN, 'ru', 'math')
        client = self.client_of(self.teacher)
        client.post(reverse('ort_bank_action'), {'action': 'hide', 'id': [hidden.id]})
        self.client_of(self.admin).post(reverse('ort_bank_action'), {'action': 'delete', 'id': [gone.id]})
        self.assertEqual(list(ort.bank('ru')), [shown])
        self.assertEqual(len(ort.questions_of(attempt)), 3)
        client.post(reverse('ort_bank_action'), {'action': 'show', 'id': [hidden.id]})
        self.assertEqual(set(ort.bank('ru')), {shown, hidden})

    def test_bulk_check_marks_and_a_hostile_query_stays_on_the_site(self):
        question = make_question()
        response = self.client_of(self.teacher).post(reverse('ort_bank_action'), {
            'action': 'verify', 'id': [question.id, 'abc', '9' * 30], 'query': '//evil.example/?section=math'})
        self.assertTrue(response.url.startswith(reverse('ort_bank') + '?'))
        question.refresh_from_db()
        self.assertEqual(question.verified_by, self.teacher.profile)

    def test_filters_and_the_next_pages(self):
        for number in range(65):
            make_question(topic='А' if number % 2 else 'Б')
        make_question(section='grammar', topic='Орфография', text='особый вопрос')
        client = self.client_of(self.teacher)
        page = client.get(reverse('ort_bank'))
        self.assertEqual(len(page.context['rows']), 30)
        self.assertEqual(page.context['total'], 66)
        seen = [q.id for q in page.context['rows']]
        url = page.context['next_url']
        while url:
            part = client.get(url)
            self.assertNotContains(part, '<html')
            seen += [q.id for q in part.context['rows']]
            url = part.context['next_url']
        self.assertEqual((len(seen), len(set(seen))), (66, 66))
        found = client.get(reverse('ort_bank'), {'section': 'grammar'})
        self.assertEqual([q.text for q in found.context['rows']], ['особый вопрос'])
        self.assertEqual(client.get(reverse('ort_bank'), {'q': 'особый'}).context['total'], 1)
        self.assertEqual(client.get(reverse('ort_bank'), {'checked': 'yes'}).context['total'], 0)
        self.assertEqual(client.get(reverse('ort_bank'), {'mine': '1'}).context['total'], 0)
        self.assertEqual(client.get(reverse('ort_bank'), {'before': 'x', 'passage': '1e5'}).status_code, 200)

    def test_reading_texts(self):
        client = self.client_of(self.teacher)
        client.post(reverse('ort_bank_text_new'), {'language': 'ru', 'title': 'Река', 'text': 'Длинный текст.'})
        passage = OrtPassage.objects.get(title='Река')
        self.post_question(self.teacher, section='reading', passage=passage.id)
        url = reverse('ort_bank_text', args=(passage.id,))
        self.assertIn('busy=1', client.post(url, {'action': 'delete'}).url)
        self.assertEqual(self.client_of(self.other).post(url, {'action': 'delete'}).status_code, 404)
        OrtQuestion.objects.update(is_deleted=True)
        client.post(url, {'action': 'delete'})
        self.assertTrue(OrtPassage.objects.get(id=passage.id).is_deleted)
        client.post(url, {'action': 'restore'})
        self.assertFalse(OrtPassage.objects.get(id=passage.id).is_deleted)
        # A question and its text are in one language.
        self.assertContains(self.post_question(self.teacher, language='ky', passage=passage.id, text='?'),
                            'на языке вопроса')

    def test_loader_leaves_what_was_changed_on_the_site(self):
        call_command('load_ort', stdout=StringIO())
        touched, untouched = list(OrtQuestion.objects.filter(passage__isnull=True)[:2])
        ort_bank.apply_action('delete', [touched.id], self.admin)
        OrtQuestion.objects.filter(id__in=[touched.id, untouched.id]).update(explanation='своё')
        total = OrtQuestion.objects.count()
        old = ort_content.VERSION
        ort_content.VERSION = old + 1
        self.addCleanup(setattr, ort_content, 'VERSION', old)
        call_command('load_ort', stdout=StringIO())
        touched.refresh_from_db()
        untouched.refresh_from_db()
        self.assertEqual((OrtQuestion.objects.count(), touched.explanation, touched.is_deleted),
                         (total, 'своё', True))
        self.assertNotEqual(untouched.explanation, 'своё')


@override_settings(LANGUAGE_CODE='ru')
class SectionTests(Roles):
    def post(self, **data):
        return self.client_of(self.admin).post(reverse('ort_bank_sections'), data)

    def test_the_five_sections_are_there_and_keep_their_translations(self):
        self.assertEqual([s.key for s in ort.sections()], ['math', 'analogy', 'completion', 'reading', 'grammar'])
        math = OrtSection.objects.get(key='math')
        with translation.override('en'):
            self.assertNotEqual(math.name, 'Математика')
        math.title_ru = 'Алгебра'
        with translation.override('en'):
            self.assertEqual(math.name, 'Алгебра')

    def test_add_change_hide_and_delete(self):
        self.post(action='add', title_ru='Химия', title_ky='Химия', order='60', mock_count='3')
        section = OrtSection.objects.get(title_ru='Химия')
        make_question(section=section.key)
        self.assertEqual(ort.mock_plan()[-1], (section.key, 3))
        self.assertContains(self.client_of(self.student).get(reverse('ort_home') + '?lang=ru'), 'Химия')
        self.assertContains(self.post(action='delete', id=section.id), 'В разделе есть вопросы')
        self.post(action='save', id=section.id, title_ru='Химия 2', order='1', mock_count='0', hidden='1')
        section.refresh_from_db()
        self.assertEqual((section.title_ru, section.is_hidden), ('Химия 2', True))
        self.assertFalse(ort.bank('ru').filter(section=section.key).exists())
        OrtQuestion.objects.update(is_deleted=True)
        self.post(action='delete', id=section.id)
        self.assertTrue(OrtSection.objects.get(id=section.id).is_deleted)
        self.assertEqual(ort.section_names()[section.key], 'Химия 2')  # old results keep the title
        self.post(action='restore', id=section.id)
        self.assertFalse(OrtSection.objects.get(id=section.id).is_deleted)

    def test_minutes_of_the_mock_test(self):
        self.assertEqual(ort.mock_minutes(), 80)
        self.post(action='minutes', minutes='45')
        self.assertEqual(ort.mock_minutes(), 45)
        self.assertContains(self.post(action='minutes', minutes='9999'), 'от 5 до 300')
        MiscConfig.objects.filter(key=ort.MINUTES_KEY).update(value='junk')
        self.assertEqual(ort.mock_minutes(), 80)

    def test_a_teacher_cannot_change_sections(self):
        response = self.client_of(self.teacher).post(reverse('ort_bank_sections'),
                                                     {'action': 'add', 'title_ru': 'Х'})
        self.assertEqual(response.status_code, 404)


@override_settings(LANGUAGE_CODE='ru')
class ImportTests(Roles):
    def send(self, upload, **data):
        return self.client_of(self.teacher).post(reverse('ort_bank_import'),
                                                 dict({'file': upload, 'language': 'ru'}, **data))

    def test_rows_are_added_unchecked_and_doubles_skipped(self):
        upload = csv_file(csv_row(), csv_row(), csv_row(section='analogy', language='', text='КОТ : МЯУ',
                                                        correct='Б'))
        result = self.send(upload).context['result']
        self.assertEqual((result['added'], result['skipped'], result['errors'], result['written']),
                         (2, 1, [], True))
        second = OrtQuestion.objects.get(section='analogy')
        self.assertEqual((second.language, second.correct, second.verified_at, second.author),
                         ('ru', 1, None, self.teacher.profile))

    def test_one_wrong_row_adds_nothing(self):
        upload = csv_file(csv_row(), csv_row(text='Другой', correct='B'), csv_row(section='Физкультура'),
                          csv_row(text='Третий', options=('1',)), csv_row(text='Четвёртый', language='de'),
                          csv_row(text='Пятый', title='Новый текст'))
        result = self.send(upload).context['result']
        self.assertEqual([row for row, _text in result['errors']], [3, 4, 5, 6, 7])
        self.assertFalse(result['written'])
        self.assertFalse(OrtQuestion.objects.exists())
        self.assertFalse(OrtPassage.objects.exists())

    def test_check_only_writes_nothing(self):
        result = self.send(csv_file(csv_row()), check_only='1').context['result']
        self.assertEqual((result['added'], result['written']), (1, False))
        self.assertFalse(OrtQuestion.objects.exists())

    def test_reading_texts_are_made_once(self):
        upload = csv_file(csv_row(section='reading', text='Раз?', title='Лес', passage='Про лес.'),
                          csv_row(section='reading', text='Два?', title='Лес'))
        result = self.send(upload).context['result']
        self.assertEqual((result['added'], result['passages']), (2, 1))
        self.assertEqual(OrtPassage.objects.get().questions.count(), 2)
        clash = self.send(csv_file(csv_row(section='reading', text='Три?', title='Лес', passage='Другое.')))
        self.assertIn('отличается', clash.context['result']['errors'][0][1])

    def test_excel_file_from_the_template(self):
        from openpyxl import load_workbook
        response = self.client_of(self.teacher).get(reverse('ort_bank_template'))
        book = load_workbook(BytesIO(response.content))
        self.assertEqual([c.value for c in book['Вопросы'][1]], ort_import.COLUMNS)
        # The examples of the second sheet are good rows; the sheet to fill in is empty.
        for row in book['Пример'].iter_rows(min_row=2, values_only=True):
            book['Вопросы'].append(list(row))
        book['Вопросы'].append(['math', 'ru', '', 'Число?', 10.0, 20.0, None, None, None, None, 2.0])
        output = BytesIO()
        book.save(output)
        result = self.send(SimpleUploadedFile('a.xlsx', output.getvalue())).context['result']
        self.assertEqual((result['added'], result['errors']), (3, []))
        self.assertEqual(OrtQuestion.objects.get(text='Число?').options, ['10', '20'])

    def test_other_ways_excel_saves_csv(self):
        header = ';'.join(ort_import.COLUMNS)
        result = self.send(csv_file(csv_row(), header=header, encoding='cp1251')).context['result']
        self.assertEqual(result['added'], 1)
        result = self.send(csv_file(csv_row(text='С запятыми').replace(';', ','),
                                    header=header.replace(';', ','))).context['result']
        self.assertEqual(result['added'], 1)

    def test_broken_files(self):
        for upload in (SimpleUploadedFile('a.xlsx', b'not a zip'), SimpleUploadedFile('a.txt', b'x'),
                       SimpleUploadedFile('a.csv', b''), csv_file(header='a;b'), csv_file()):
            response = self.send(upload)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['error'], upload.name)


@override_settings(LANGUAGE_CODE='ru')
class ProgressTests(Roles):
    def setUp(self):
        super().setUp()
        self.weak = [make_question(topic='Слабая') for _n in range(4)]
        self.strong = [make_question(topic='Сильная') for _n in range(4)]
        self.new = make_question(topic='Слабая', text='ещё не видел')

    def finish(self, questions, right, kind='train', minutes_ago=0, by=None):
        profile = (by or self.student).profile
        attempt = OrtAttempt.objects.create(
            profile=profile, kind=kind, language='ru', question_ids=[q.id for q in questions],
            total=len(questions), answers={str(q.id): 0 if q in right else 1 for q in questions})
        attempt = ort.finish(attempt)
        if minutes_ago:
            OrtAttempt.objects.filter(id=attempt.id).update(
                finished=timezone.now() - timezone.timedelta(minutes=minutes_ago))
        return attempt

    def test_mistakes_follow_the_latest_answer(self):
        self.finish(self.weak + self.strong, right=self.strong, minutes_ago=10)
        mistakes, topics = ort.study_state(self.student.profile, 'ru')
        self.assertEqual(set(mistakes), {q.id for q in self.weak})
        self.assertEqual([(t['topic'], t['right'], t['total'], t['weak']) for t in topics],
                         [('Слабая', 0, 4, True), ('Сильная', 4, 4, False)])
        self.finish(self.weak[:3], right=self.weak[:3], kind='fix')
        mistakes, topics = ort.study_state(self.student.profile, 'ru')
        self.assertEqual(mistakes, [self.weak[3].id])
        self.assertFalse(any(t['weak'] for t in topics))

    def test_rounds_on_mistakes_and_weak_topics(self):
        self.finish(self.weak + self.strong, right=self.strong + self.weak[:1])
        client = self.client_of(self.student)
        for kind, expected in (('fix', self.weak[1:]), ('weak', self.weak + [self.new])):
            response = client.post(reverse('ort_start'), {'kind': kind, 'lang': 'ru'})
            attempt = OrtAttempt.objects.get(id=int(response.url.rstrip('/').split('/')[-1]))
            self.assertEqual(attempt.kind, kind)
            self.assertEqual(set(attempt.question_ids), {q.id for q in expected})
        # The mistaken questions come first in the round on weak topics.
        self.assertEqual(set(attempt.question_ids[:3]), {q.id for q in self.weak[1:]})

    def test_nothing_to_repeat(self):
        client = self.client_of(self.student)
        self.assertContains(client.post(reverse('ort_start'), {'kind': 'fix', 'lang': 'ru'}), 'Ошибок для повторения')
        self.assertContains(client.post(reverse('ort_start'), {'kind': 'weak', 'lang': 'ru'}), 'Слабых тем пока нет')
        self.assertContains(client.get(reverse('ort_progress')), 'Здесь появятся')
        self.assertEqual(self.client_of().get(reverse('ort_progress')).status_code, 302)

    def test_progress_page_shows_the_chart_and_the_score_change(self):
        self.finish(self.weak, right=self.weak[:1], kind='mock', minutes_ago=20)
        self.finish(self.strong, right=self.strong, kind='mock', minutes_ago=10)
        self.finish(self.weak, right=[], kind='train', minutes_ago=5)
        page = self.client_of(self.student).get(reverse('ort_progress') + '?lang=ru')
        self.assertEqual((page.context['last_mock'].approximate, page.context['change'], page.context['best_mock']),
                         (245, 143, 245))
        self.assertEqual(len(page.context['chart']['points']), 3)
        self.assertContains(page, '<polyline')
        self.assertContains(page, 'Тренировка по слабым темам')
        home = self.client_of(self.student).get(reverse('ort_home') + '?lang=ru')
        self.assertContains(home, 'Работа над ошибками (4)')

    def test_repeating_known_questions_does_not_count_for_statistics_or_homework(self):
        group = StudyGroup.objects.create(teacher=self.teacher.profile, title='9', code='ABC234')
        GroupMember.objects.create(group=group, profile=self.student.profile)
        homework = Homework.objects.create(group=group, title='ДЗ')
        HomeworkItem.objects.create(homework=homework, kind=HomeworkItem.ORT, ort_section='math', target=70)
        pid = self.student.profile.id
        self.finish(self.weak + self.strong, right=self.strong[:1])
        self.finish(self.weak + self.strong, right=self.weak + self.strong, kind='fix')
        self.assertEqual(classroom.homework_cells(homework, [pid])[pid].grade, 13)
        stats = ort.section_stats(self.student.profile, 'ru')
        self.assertEqual((stats[0]['right'], stats[0]['total']), (1, 8))

    def test_unfinished_practice_can_be_continued(self):
        attempt = ort.start(self.student.profile, 'train', 'ru', 'math')
        client = self.client_of(self.student)
        self.assertNotContains(client.get(reverse('ort_home') + '?lang=ru'), 'Продолжить:')
        client.post(reverse('ort_save', args=(attempt.id,)), {'q%d' % attempt.question_ids[0]: '1'})
        self.assertContains(client.get(reverse('ort_home') + '?lang=ru'),
                            reverse('ort_attempt', args=(attempt.id,)))


@override_settings(LANGUAGE_CODE='ru')
class ReadyQuestionTests(Roles):
    def setUp(self):
        super().setUp()
        self.bank = [make_question(), make_question()]
        passage = OrtPassage.objects.create(key='p1', title='Лес', text='Про лес.')
        self.reading = make_question(section='reading', passage=passage, text='О чём?')
        self.course = Course.objects.create(author=self.teacher.profile, key='ex000001', title='Курс')
        lesson = CourseLesson.objects.create(course=self.course, title='Урок')
        self.block = CourseBlock.objects.create(lesson=lesson, type=CourseBlock.TEST)
        placeholder = CourseQuestion.objects.create(block=self.block, text='Вопрос')
        CourseOption.objects.create(question=placeholder, text='Верный ответ', is_correct=True)
        CourseOption.objects.create(question=placeholder, text='Неверный ответ')
        self.course_url = reverse('question_insert_course', args=(self.course.key, self.block.id))
        self.quiz = Quiz.objects.create(author=self.teacher.profile, title='В', key='exq00001')
        self.quiz_url = reverse('question_insert_quiz', args=(self.quiz.key,))
        self.deck = Deck.objects.create(author=self.teacher.profile, title='Слова', key='exd00001')
        for n in range(5):
            Card.objects.create(deck=self.deck, order=n, front='слово %d' % n, back='перевод %d' % n)

    def test_ort_questions_into_a_course_test(self):
        client = self.client_of(self.teacher)
        page = client.get(self.course_url, {'source': 'ort', 'language': 'ru'})
        self.assertEqual(len(page.context['items']), 3)
        ids = [self.bank[0].id, self.reading.id]
        result = client.post(self.course_url, {'source': 'ort', 'language': 'ru', 'mode': 'picked', 'pick': ids})
        self.assertEqual(result.context['result']['added'], 2)
        texts = list(self.block.questions.values_list('text', flat=True))
        self.assertEqual(len(texts), 2)  # the untouched placeholder is gone
        self.assertTrue(any('Про лес.' in text and 'О чём?' in text for text in texts))
        again = client.post(self.course_url, {'source': 'ort', 'language': 'ru', 'mode': 'picked', 'pick': ids})
        self.assertEqual((again.context['result']['added'], again.context['result']['left']), (0, 2))
        question = self.block.questions.exclude(text__contains='Про лес').get()
        self.assertEqual([o.is_correct for o in question.options.all()], [True, False, False, False])

    def test_random_cards_into_a_course_test(self):
        client = self.client_of(self.teacher)
        client.post(self.course_url, {'source': 'deck', 'link': 'https://x/cards/exd00001/', 'mode': 'random',
                                      'random': '3'})
        self.assertEqual(self.block.questions.count(), 3)
        for question in self.block.questions.all():
            right = [o.text for o in question.options.all() if o.is_correct]
            self.assertEqual(right, ['перевод %s' % question.text.split()[-1]])
            self.assertEqual(question.options.count(), 4)

    def test_into_a_quiz(self):
        client = self.client_of(self.teacher)
        client.post(self.quiz_url, {'source': 'ort', 'language': 'ru', 'mode': 'random', 'random': '100'})
        self.assertEqual(self.quiz.questions.count(), 3)
        question = self.quiz.questions.first()
        self.assertEqual((question.type, question.time_limit, question.options.count()),
                         (QuizQuestion.SINGLE, 60, 4))

    def test_six_options_become_four_in_a_quiz_and_keep_the_right_one(self):
        item = question_exchange.Item(1, 'Q', ['a', 'b', 'c', 'd', 'e', 'f'], {5})
        kind, options, correct = question_exchange.quiz_shape(item)
        self.assertEqual((kind, options, correct), (QuizQuestion.SINGLE, ['a', 'b', 'c', 'f'], {3}))

    def test_a_quiz_into_a_course_follows_the_copy_rules(self):
        theirs = Quiz.objects.create(author=self.other.profile, title='Ч', key='exq00002', access=Quiz.LINK)
        question = QuizQuestion.objects.create(quiz=theirs, type=QuizQuestion.SINGLE, text='Q?')
        QuizOption.objects.create(question=question, text='y', is_correct=True)
        QuizOption.objects.create(question=question, text='n')
        client = self.client_of(self.teacher)
        data = {'source': 'quiz', 'link': '/quiz/exq00002/', 'mode': 'picked', 'pick': [question.id]}
        self.assertContains(client.post(self.course_url, data), 'недоступна для копирования')
        self.assertEqual(self.block.questions.count(), 1)
        Quiz.objects.filter(id=theirs.id).update(access=Quiz.PUBLIC)
        client.post(self.course_url, data)
        self.assertEqual(list(self.block.questions.values_list('text', flat=True)), ['Q?'])

    def test_strangers_and_students(self):
        # Somebody else's course and quiz cannot be filled.
        for url in (self.course_url, self.quiz_url):
            self.assertEqual(self.client_of(self.other).get(url).status_code, 404, url)
            self.assertEqual(self.client_of().get(url).status_code, 302, url)
        # A student with a quiz of their own gets cards, never the exam bank with its answers.
        quiz = Quiz.objects.create(author=self.student.profile, title='С', key='exq00003')
        url = reverse('question_insert_quiz', args=(quiz.key,))
        client = self.client_of(self.student)
        page = client.get(url, {'source': 'ort'})
        self.assertEqual((page.context['source'], page.context['items']), ('deck', []))
        client.post(url, {'source': 'ort', 'mode': 'picked', 'pick': [self.bank[0].id]})
        client.post(url, {'source': 'ort', 'mode': 'random', 'random': '5'})
        self.assertFalse(quiz.questions.exists())

    def test_buttons_are_in_the_editors(self):
        client = self.client_of(self.teacher)
        self.assertContains(client.get(reverse('course_edit_lesson', args=(self.course.key, self.block.lesson_id))),
                            self.course_url)
        self.assertContains(client.get(reverse('quiz_edit', args=(self.quiz.key,))), self.quiz_url)

    def test_homework_offers_the_sections_of_the_site(self):
        OrtSection.objects.create(key='extra', title_ru='Физика', order=99)
        group = StudyGroup.objects.create(teacher=self.teacher.profile, title='9', code='ABC235')
        client = self.client_of(self.teacher)
        url = reverse('class_homework_new', args=(group.id,))
        self.assertContains(client.get(url), 'Физика')
        client.post(url, {'title': 'ДЗ', 'ort': ['extra', 'nothing']})
        self.assertEqual([i.ort_section for i in HomeworkItem.objects.all()], ['extra'])
