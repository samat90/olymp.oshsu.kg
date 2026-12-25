"""The module «Тесты»: settings, variants, checking, the pages of the teacher, the student and the guest."""
import itertools
import json
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import AICheckAllowance, AICheckUsage, Exam, ExamAnswer, ExamAppeal, ExamAttempt, ExamBlock, \
    ExamDecision, ExamEvent, GroupMember, Homework, HomeworkItem, Quiz, QuizOption, QuizQuestion, StudyGroup
from judge.models.exam import CODE_ALPHABET, CODE_LENGTH
from judge.models.tests.util import create_user
from judge.utils import exam_ai, exam_params, exams
from judge.utils import quiz_scoring as scoring
from judge.views.quiz_editor import new_key

Q = QuizQuestion
CODES = itertools.count(1)
LEAKS = {'key', 'correct', 'explanation', 'rubric', 'labels', 'source_text', 'values', 'is_correct'}


def walk_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from walk_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk_keys(item)


def code_of(n):
    letters = CODE_ALPHABET
    return ''.join(letters[(n // len(letters) ** k) % len(letters)] for k in range(CODE_LENGTH))


def make_exam(author, kind='control', **settings):
    n = next(CODES)
    pool = Quiz.objects.create(author=author.profile, title='Тест', key=new_key(), purpose=Quiz.EXAM,
                               access=Quiz.LINK)
    cfg = exams.preset(kind)
    cfg['require_name'] = False      # the students made here have no names; the tests of names set it themselves
    cfg.update(settings)
    return Exam.objects.create(author=author.profile, title='Тест %d' % n, key='ex%07d' % n, code=code_of(n + 99),
                               pool=pool, kind=kind, settings=cfg, is_open=True)


def add(quiz, type, options=(), **kwargs):
    question = Q.objects.create(quiz=quiz, type=type, order=quiz.questions.count(),
                                text=kwargs.pop('text', 'Вопрос про %s, достаточно длинный текст для проверки' % type),
                                **kwargs)
    for n, (text, ok) in enumerate(options):
        QuizOption.objects.create(question=question, order=n, text=text, is_correct=ok)
    return question


def teacher(username, rights=('tests',)):
    user = create_user(username=username)
    user.profile.is_teacher = True
    user.profile.teacher_rights = list(rights) if rights is not None else None
    user.profile.save()
    return user


def logged(user):
    client = Client()
    client.force_login(user)
    return client


def post_json(client, url, data):
    return client.post(url, json.dumps(data), content_type='application/json')


# ---------------------------------------------------------------- parameters and new question types

class ExamCodesTest(TestCase):
    def test_codes_of_the_tests_are_valid(self):
        for n in range(100, 100000, 7):
            code = code_of(n)
            self.assertEqual(len(code), CODE_LENGTH)
            self.assertTrue(set(code) <= set(CODE_ALPHABET), code)


class ExamParamsTest(TestCase):
    def test_formula(self):
        self.assertEqual(exam_params.evaluate('a * b + 1', {'a': 3, 'b': 4}), 13)
        self.assertEqual(exam_params.evaluate('sqrt(x) ^ 2', {'x': 9}), 9)
        self.assertAlmostEqual(exam_params.evaluate('round(pi, 2)', {}), 3.14)
        for bad in ('__import__("os")', 'a.b', '[1]', 'x if 1 else 2', '9 ** 9999', '1 / 0', 'factorial(50)'):
            with self.assertRaises(exam_params.FormulaError, msg=bad):
                exam_params.evaluate(bad, {'a': 1, 'x': 1})

    def test_params(self):
        params = exam_params.clean_params({'a': [1, 10], 'b': ['0,5', '2.5', '0.5'], 'sqrt': [1, 2], '1x': [1, 2],
                                           'c': 'bad'})
        self.assertEqual(params, {'a': [1, 10, 1], 'b': [0.5, 2.5, 0.5]})
        first, again = exam_params.pick(params, 'seed'), exam_params.pick(params, 'seed')
        self.assertEqual(first, again)
        self.assertTrue(1 <= first['a'] <= 10)
        self.assertEqual(exam_params.substitute('{a} и {z}', {'a': 3}), '3 и {z}')
        self.assertEqual(exam_params.formula_error('a + b', params), '')
        self.assertNotEqual(exam_params.formula_error('a + q', params), '')


class NewTypesScoringTest(TestCase):
    def setUp(self):
        self.author = teacher('types')
        self.quiz = Quiz.objects.create(author=self.author.profile, title='x', key=new_key(), purpose=Quiz.EXAM)

    def test_match(self):
        question = add(self.quiz, Q.MATCH, data={'pairs': [['2+2', '4'], ['3+3', '6'], ['1+1', '2']]})
        key = scoring.build_key(question)
        self.assertEqual(scoring.check(key, scoring.clean_value(key, [0, 1, 2])), (1.0, True))
        fraction, correct = scoring.check(key, scoring.clean_value(key, [0, 2, 1]))
        self.assertFalse(correct)
        self.assertAlmostEqual(fraction, 1 / 3)
        self.assertIsNone(scoring.clean_value(key, [0, 1]))
        self.assertIsNone(scoring.clean_value(key, [0, 1, 7]))

    def test_fill_and_number(self):
        question = add(self.quiz, Q.FILL, data={'template': 'Столица — [[Бишкек]], озеро — [[Иссык-Куль|Ысык-Көл]].'})
        key = scoring.build_key(question)
        self.assertEqual(scoring.check(key, scoring.clean_value(key, ['бишкек', 'Ысык-Көл'])), (1.0, True))
        self.assertFalse(scoring.check(key, scoring.clean_value(key, ['Ош', 'Иссык-Куль']))[1])
        number = add(self.quiz, Q.NUMBER, data={'answer': '2.5', 'tolerance': '0.1'})
        key = scoring.build_key(number)
        self.assertTrue(scoring.check(key, scoring.clean_value(key, '2,55'))[1])
        self.assertFalse(scoring.check(key, scoring.clean_value(key, '2.7'))[1])

    def test_settings_are_cleaned(self):
        cfg = exams.clean_settings({'attempts': '999', 'scale': 'evil', 'duration': '-5', 'policy': 'last',
                                    'allowed': 'ivan, petr\nsidr'}, 'control')
        self.assertEqual(cfg['attempts'], exams.MAX_ATTEMPTS)
        self.assertEqual(cfg['scale'], 'five')
        self.assertEqual(cfg['duration'], 0)
        self.assertEqual(cfg['policy'], 'last')
        self.assertEqual(cfg['allowed'], ['ivan', 'petr', 'sidr'])


# ---------------------------------------------------------------- the whole way of a test

@override_settings(LANGUAGE_CODE='ru', EXAM_AI_INLINE=True)
class ExamFlowTest(TestCase):
    def setUp(self):
        cache.clear()
        self.teacher = teacher('examteacher', rights=('tests', 'classes'))
        self.other = teacher('notests', rights=('courses',))
        self.old_teacher = teacher('oldteacher', rights=None)
        self.student = create_user(username='examstudent')
        self.student2 = create_user(username='examstudent2')
        self.admin = create_user(username='examadmin', is_superuser=True, is_staff=True)
        self.group = StudyGroup.objects.create(teacher=self.teacher.profile, title='10 А', code='EXG234')
        GroupMember.objects.create(group=self.group, profile=self.student.profile)

    def full_exam(self, **settings):
        options = dict(duration=0, show_result='full', show_when='submit', shuffle_questions=False,
                       fullscreen=False)
        options.update(settings)
        exam = make_exam(self.teacher, 'control', **options)
        pool = exam.pool
        self.single = add(pool, Q.SINGLE, [('Бишкек', True), ('Ош', False)], points=2)
        self.multi = add(pool, Q.MULTI, [('2', True), ('3', True), ('4', False)])
        self.match = add(pool, Q.MATCH, data={'pairs': [['2+2', '4'], ['3+3', '6'], ['1+1', '2']]})
        self.fill = add(pool, Q.FILL, data={'template': 'Столица — [[Бишкек]].'})
        self.number = add(pool, Q.NUMBER, text='Найдите {a} + {b}',
                          data={'params': {'a': [1, 9], 'b': [1, 9]}, 'formula': 'a + b'})
        self.open = add(pool, Q.OPEN, points=4, rubric={'reference': 'Цикл повторяет действия',
                                                        'criteria': [{'text': 'Назван цикл', 'points': 2},
                                                                     {'text': 'Есть пример', 'points': 2}]})
        return exam

    def start(self, exam, client):
        response = client.post(reverse('exam_go', args=[exam.code]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.endswith(reverse('exam_take', args=[exam.code])), response.url)
        response = client.get(reverse('exam_take', args=[exam.code]))
        self.assertEqual(response.status_code, 200)
        return response.context['config']

    def right_answers(self, config):
        values = {}
        for q in config['questions']:
            entry = None
            if q['type'] == Q.SINGLE:
                values[q['i']] = QuizOption.objects.get(question_id=q['qid'], is_correct=True).id
            elif q['type'] == Q.MULTI:
                values[q['i']] = list(QuizOption.objects.filter(question_id=q['qid'], is_correct=True)
                                      .values_list('id', flat=True))
            elif q['type'] == Q.MATCH:
                right = {r['text']: r['i'] for r in q['match']['right']}
                values[q['i']] = [right['4'], right['6'], right['2']]
            elif q['type'] == Q.FILL:
                values[q['i']] = ['Бишкек']
            elif q['type'] == Q.NUMBER:
                entry = ExamAttempt.objects.order_by('-id').first().variant[q['i']]
                values[q['i']] = str(entry['values']['a'] + entry['values']['b'])
            elif q['type'] == Q.OPEN:
                values[q['i']] = 'Цикл повторяет действия, например for i in range(3) печатает три раза.'
        return values

    # -- who may do what

    def test_rights(self):
        self.assertTrue(Exam.may_create(self.teacher))
        self.assertFalse(Exam.may_create(self.old_teacher))   # «Тесты» is given only by hand
        self.assertTrue(Exam.may_create(self.admin))
        self.assertFalse(Exam.may_create(self.other))
        self.assertFalse(Exam.may_create(self.student))
        self.assertEqual(logged(self.other).post(reverse('exam_new'), {'title': 'x'}).status_code, 403)
        self.assertEqual(logged(self.student).post(reverse('exam_new'), {'title': 'x'}).status_code, 403)
        self.assertEqual(Client().post(reverse('exam_new'), {'title': 'x'}).status_code, 302)
        response = logged(self.teacher).post(reverse('exam_new'), {'title': 'Циклы', 'kind': 'homework',
                                                                   'group': self.group.id})
        exam = Exam.objects.get(title='Циклы')
        self.assertRedirects(response, reverse('exam_questions', args=[exam.key]) + '?new=1',
                             fetch_redirect_response=False)
        self.assertEqual(exam.pool.purpose, Quiz.EXAM)
        self.assertEqual(exams.settings_of(exam)['access'], 'group')
        self.assertEqual(exams.settings_of(exam)['attempts'], 2)
        for user in (self.other, self.student):
            self.assertEqual(logged(user).get(reverse('exam_dashboard', args=[exam.key])).status_code, 404)
        self.assertEqual(logged(self.admin).get(reverse('exam_dashboard', args=[exam.key])).status_code, 200)

    def test_pages_render(self):
        exam = self.full_exam(appeals=True)
        client = logged(self.teacher)
        for name in ('exam_dashboard', 'exam_questions', 'exam_settings', 'exam_answers', 'exam_live'):
            self.assertEqual(client.get(reverse(name, args=[exam.key])).status_code, 200, name)
        for tab in ('responses', 'question', 'individual', 'summary', 'questions', 'students', 'review', 'events',
                    'appeals', 'similar'):
            self.assertEqual(client.get(reverse('exam_answers', args=[exam.key]), {'tab': tab}).status_code, 200)
        for name in ('exam_home', 'exam_bank', 'exam_bank_edit'):
            self.assertEqual(client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(Client().get(reverse('exam_home')).status_code, 200)
        self.assertEqual(logged(self.student).get(reverse('exam_home')).status_code, 200)
        self.assertEqual(logged(self.student).get(reverse('exam_start', args=[exam.code])).status_code, 200)
        self.assertEqual(Client().get(reverse('exam_start', args=[exam.code])).status_code, 200)
        self.assertEqual(Client().get(reverse('exam_start', args=['ZZZZZZ'])).status_code, 404)
        self.assertEqual(Client().get(reverse('exam_enter'), {'code': exam.code.lower()}).status_code, 302)
        self.assertEqual(Client().get(reverse('exam_enter'), {'code': 'QQQQQQ'}).status_code, 404)
        qr = Client().get(reverse('exam_qr', args=[exam.code]))
        self.assertEqual(qr['Content-Type'], 'image/svg+xml')

    def test_pages_render_in_every_language(self):
        exam = self.full_exam(appeals=True, show_violations=True, protection='strict')
        student = logged(self.student)
        student.cookies['django_language'] = 'ky'
        config = self.start(exam, student)
        for index, value in self.right_answers(config).items():
            post_json(student, reverse('exam_answer', args=[exam.code]), {'index': index, 'value': value})
        result_url = post_json(student, reverse('exam_submit', args=[exam.code]), {}).json()['url']
        attempt = ExamAttempt.objects.get(exam=exam)
        teacher_client = logged(self.teacher)
        admin_client = logged(self.admin)
        for lang in ('ru', 'ky', 'en'):
            for client in (teacher_client, student, admin_client, Client()):
                client.cookies['django_language'] = lang
            for name in ('exam_dashboard', 'exam_questions', 'exam_settings', 'exam_answers', 'exam_live'):
                self.assertEqual(teacher_client.get(reverse(name, args=[exam.key])).status_code, 200, (lang, name))
            for tab in ('responses', 'question', 'individual', 'summary', 'questions', 'students', 'review', 'events',
                        'appeals', 'similar'):
                self.assertEqual(teacher_client.get(reverse('exam_answers', args=[exam.key]), {'tab': tab})
                                 .status_code, 200, (lang, tab))
            self.assertEqual(teacher_client.get(reverse('exam_attempt', args=[exam.key, attempt.id])).status_code,
                             200, lang)
            for name in ('exam_home', 'exam_bank', 'exam_bank_edit'):
                self.assertEqual(teacher_client.get(reverse(name)).status_code, 200, (lang, name))
            self.assertEqual(student.get(result_url).status_code, 200, lang)
            self.assertEqual(Client().get(reverse('exam_start', args=[exam.code])).status_code, 200, lang)
            self.assertEqual(Client().get(reverse('exam_home')).status_code, 200, lang)
            self.assertEqual(admin_client.get(reverse('exam_admin')).status_code, 200, lang)
        guest = Client()
        guest.cookies['django_language'] = 'ky'
        self.assertContains(guest.get(reverse('exam_home')), 'Формалар')

    def test_settings_page_saves(self):
        exam = self.full_exam()
        client = logged(self.teacher)
        data = {'title': 'Новое имя', 'kind': 'control', 'mode': 'self', 'access': 'group', 'group': '',
                'attempts': '3', 'policy': 'last', 'duration': '15', 'scale': 'hundred', 'show_result': 'answers',
                'show_when': 'close', 'navigation': 'forward', 'protection': 'strict', 'ai_check': 'hint',
                'theme': 'steppe', 'graded': 'on', 't5': '90', 't4': '75', 't3': '50', 'fast_seconds': '4',
                'appeal_days': '2',
                'block_source': ['pool', 'bank'], 'block_topic': ['', 'Циклы'], 'block_difficulty': ['', 'easy'],
                'block_count': ['2', '0'], 'block_points': ['', '']}
        response = client.post(reverse('exam_settings', args=[exam.key]), data)
        self.assertEqual(response.status_code, 200)   # a class is needed for "only the class"
        data['group'] = self.group.id
        data['partial'] = 'on'
        response = client.post(reverse('exam_settings', args=[exam.key]), data)
        self.assertEqual(response.status_code, 302)
        exam.refresh_from_db()
        cfg = exams.settings_of(exam)
        self.assertEqual((exam.title, exam.group_id), ('Новое имя', self.group.id))
        self.assertEqual((cfg['attempts'], cfg['policy'], cfg['duration'], cfg['scale']), (3, 'last', 15, 'hundred'))
        self.assertEqual((cfg['navigation'], cfg['ai_check'], cfg['theme']), ('forward', 'hint', 'steppe'))
        self.assertFalse(cfg['shuffle_questions'])   # an unticked box is off
        self.assertEqual(list(exam.blocks.values_list('source', 'count')), [(ExamBlock.POOL, 2)])
        self.assertEqual(exam.pool.title if False else Quiz.objects.get(id=exam.pool_id).title, 'Новое имя')

    def test_student_takes_and_gets_full_marks(self):
        exam = self.full_exam()
        client = logged(self.student)
        config = self.start(exam, client)
        self.assertEqual(len(config['questions']), 6)
        self.assertFalse(LEAKS & set(walk_keys(config['questions'])))
        match = next(q for q in config['questions'] if q['type'] == Q.MATCH)
        self.assertEqual([r['i'] for r in match['match']['right']], [0, 1, 2])   # places, not the pairs
        number = next(q for q in config['questions'] if q['type'] == Q.NUMBER)
        self.assertNotIn('{a}', number['text'])
        for index, value in self.right_answers(config).items():
            response = post_json(client, reverse('exam_answer', args=[exam.code]),
                                 {'index': index, 'value': value, 'time_ms': 20000})
            self.assertEqual(response.status_code, 200, (index, response.content))
        # the page gets its saved answers back as it sent them
        again = client.get(reverse('exam_take', args=[exam.code])).context['config']
        self.assertEqual(again['answers'][str(match['i'])], self.right_answers(config)[match['i']])
        response = post_json(client, reverse('exam_submit', args=[exam.code]), {})
        self.assertEqual(response.status_code, 200)
        attempt = ExamAttempt.objects.get(exam=exam, profile=self.student.profile)
        self.assertEqual(attempt.status, ExamAttempt.CHECKING)   # the open answer waits for the teacher
        self.assertEqual(attempt.max_score, 10)
        self.assertEqual(attempt.score, 6)
        page = client.get(response.json()['url'])
        self.assertEqual(page.status_code, 200)
        # answers cannot change any more
        late = post_json(client, reverse('exam_answer', args=[exam.code]), {'index': 0, 'value': None})
        self.assertEqual(late.status_code, 409)

        # the teacher grades the open answer: the work is checked
        open_answer = attempt.answers.get(question_key=self.open.id)
        self.assertTrue(open_answer.needs_review)
        teacher_client = logged(self.teacher)
        response = teacher_client.post(reverse('exam_grade', args=[exam.key, open_answer.id]),
                                       {'points': '3', 'comment': 'Нет примера с while'},
                                       HTTP_X_REQUESTED_WITH='fetch')
        self.assertEqual(response.json()['status'], ExamAttempt.CHECKED)
        attempt.refresh_from_db()
        self.assertEqual(attempt.score, 9)
        self.assertEqual(teacher_client.get(reverse('exam_attempt', args=[exam.key, attempt.id])).status_code, 200)
        export = teacher_client.get(reverse('exam_export', args=[exam.key]))
        self.assertEqual(export.status_code, 200)
        self.assertIn('spreadsheetml', export['Content-Type'])
        # a stranger cannot see the result
        self.assertEqual(logged(self.student2).get(reverse('exam_result', args=[exam.code, attempt.id]))
                         .status_code, 404)

    def test_wrong_answers_are_refused(self):
        exam = self.full_exam()
        client = logged(self.student)
        config = self.start(exam, client)
        match = next(q for q in config['questions'] if q['type'] == Q.MATCH)
        for index, value in ((match['i'], [0, 1, 9]), (match['i'], 'x'), (99, 1), ('x', 1)):
            response = post_json(client, reverse('exam_answer', args=[exam.code]), {'index': index, 'value': value})
            self.assertEqual(response.status_code, 400, (index, value))

    def test_required_questions(self):
        exam = self.full_exam(required_all=True)
        client = logged(self.student)
        self.start(exam, client)
        response = post_json(client, reverse('exam_submit', args=[exam.code]), {})
        self.assertEqual(response.status_code, 400)
        response = post_json(client, reverse('exam_submit', args=[exam.code]), {'timer': True})
        self.assertEqual(response.status_code, 200)

    def test_attempts_and_policy(self):
        exam = self.full_exam(attempts=2, policy='best')
        client = logged(self.student)
        for value in (2, 1):
            config = self.start(exam, client)
            first = config['questions'][0]
            post_json(client, reverse('exam_answer', args=[exam.code]),
                      {'index': 0, 'value': QuizOption.objects.filter(question_id=first['qid'])[value - 1].id})
            post_json(client, reverse('exam_submit', args=[exam.code]), {})
        response = client.post(reverse('exam_go', args=[exam.code]))
        self.assertIn('error=', response.url)
        counted = exams.counted_attempts(exam)
        self.assertEqual(len(counted), 1)
        self.assertEqual(list(counted.values())[0].score, 2)

    def test_time_runs_out(self):
        exam = self.full_exam(duration=1)
        client = logged(self.student)
        self.start(exam, client)
        attempt = ExamAttempt.objects.get(exam=exam)
        ExamAttempt.objects.filter(id=attempt.id).update(deadline=timezone.now() - timedelta(minutes=2))
        response = post_json(client, reverse('exam_answer', args=[exam.code]), {'index': 0, 'value': None})
        self.assertEqual(response.status_code, 409)
        self.assertIn(ExamAttempt.objects.get(id=attempt.id).status, ExamAttempt.DONE)

    def test_forward_navigation(self):
        exam = self.full_exam(navigation='forward')
        client = logged(self.student)
        config = self.start(exam, client)
        answer = self.right_answers(config)
        self.assertEqual(post_json(client, reverse('exam_answer', args=[exam.code]),
                                   {'index': 1, 'value': answer[1]}).status_code, 200)
        self.assertEqual(post_json(client, reverse('exam_answer', args=[exam.code]),
                                   {'index': 0, 'value': answer[0]}).status_code, 400)

    def test_closed_and_group_only(self):
        exam = self.full_exam(access='group')
        exam.group = self.group
        exam.save()
        response = logged(self.student2).post(reverse('exam_go', args=[exam.code]))
        self.assertIn('error=', response.url)
        self.start(exam, logged(self.student))
        exam.is_open = False
        exam.save()
        response = logged(self.student2).post(reverse('exam_go', args=[exam.code]))
        self.assertIn('error=', response.url)
        exam.is_open = True
        exam.opens_at = timezone.now() + timedelta(hours=1)
        exam.save()
        self.assertEqual(exam.status, 'scheduled')

    def test_password(self):
        exam = self.full_exam(password='кот')
        client = logged(self.student)
        self.assertIn('error=', client.post(reverse('exam_go', args=[exam.code]), {'password': 'пёс'}).url)
        response = client.post(reverse('exam_go', args=[exam.code]), {'password': 'кот'})
        self.assertTrue(response.url.endswith(reverse('exam_take', args=[exam.code])))

    def test_guest(self):
        exam = make_exam(self.teacher, 'survey', guests=True, fullscreen=False, anonymous=False)
        poll = add(exam.pool, Q.POLL, [('Да', False), ('Нет', False)])
        client = Client()
        response = client.post(reverse('exam_go', args=[exam.code]), {'name': 'Ай'})
        self.assertIn('error=', response.url)
        response = client.post(reverse('exam_go', args=[exam.code]), {'name': 'Асанова Айгуль', 'group': 'ИВТ-1'})
        self.assertIn('ex_guest', response.cookies)
        config = client.get(reverse('exam_take', args=[exam.code])).context['config']
        response = post_json(client, reverse('exam_answer', args=[exam.code]),
                             {'index': 0, 'value': poll.options.first().id})
        self.assertEqual(response.status_code, 200)
        response = post_json(client, reverse('exam_submit', args=[exam.code]), {})
        self.assertEqual(client.get(response.json()['url']).status_code, 200)
        attempt = ExamAttempt.objects.get(exam=exam)
        self.assertEqual((attempt.guest_name, attempt.guest_group, attempt.profile_id),
                         ('Асанова Айгуль', 'ИВТ-1', None))
        self.assertEqual(len(config['questions']), 1)
        # another browser is another guest and cannot see the work
        self.assertEqual(Client().get(reverse('exam_result', args=[exam.code, attempt.id])).status_code, 404)
        # guests are not let in when the teacher turns them off
        exam.settings = dict(exam.settings, guests=False)
        exam.save()
        self.assertIn('error=', Client().post(reverse('exam_go', args=[exam.code]), {'name': 'Петров Пётр'}).url)

    def test_events_decisions_and_appeals(self):
        exam = self.full_exam(appeals=True)
        client = logged(self.student)
        config = self.start(exam, client)
        for kind in ('hidden', 'blur', 'copy', 'printscreen'):
            self.assertEqual(post_json(client, reverse('exam_event', args=[exam.code]),
                                       {'kind': kind}).status_code, 200)
        self.assertEqual(post_json(client, reverse('exam_event', args=[exam.code]), {'kind': 'x'}).status_code, 400)
        answers = self.right_answers(config)
        for index, value in answers.items():
            post_json(client, reverse('exam_answer', args=[exam.code]),
                      {'index': index, 'value': value, 'time_ms': 500})
        post_json(client, reverse('exam_submit', args=[exam.code]), {})
        attempt = ExamAttempt.objects.get(exam=exam)
        self.assertGreaterEqual(attempt.events, 4)
        self.assertTrue(attempt.event_log.filter(kind=ExamEvent.FAST).exists())
        teacher_client = logged(self.teacher)
        self.assertEqual(teacher_client.get(reverse('exam_answers', args=[exam.key]), {'tab': 'events'})
                         .status_code, 200)
        url = reverse('exam_decide', args=[exam.key, attempt.id])
        teacher_client.post(url, {'action': 'deduct', 'points': '2'})   # no reason: refused
        self.assertFalse(attempt.decisions.exists())
        teacher_client.post(url, {'action': 'deduct', 'points': '2', 'reason': 'Уходил со вкладки'})
        attempt.refresh_from_db()
        self.assertEqual((attempt.penalty, attempt.score), (2, 4))
        teacher_client.post(url, {'action': 'annul', 'reason': 'Списывание'})
        self.assertEqual(ExamAttempt.objects.get(id=attempt.id).status, ExamAttempt.ANNULLED)
        teacher_client.post(url, {'action': 'restore', 'reason': 'Ошибся'})
        attempt.refresh_from_db()
        self.assertEqual((attempt.status, attempt.penalty, attempt.score), (ExamAttempt.CHECKING, 0, 6))
        self.assertEqual(teacher_client.get(reverse('exam_attempt', args=[exam.key, attempt.id])).status_code, 200)
        self.assertEqual(attempt.decisions.count(), 3)

        # the open answer is graded, the student appeals, the teacher accepts with new points
        answer = attempt.answers.get(question_key=self.open.id)
        teacher_client.post(reverse('exam_grade', args=[exam.key, answer.id]), {'points': '1'})
        response = client.post(reverse('exam_appeal', args=[exam.code, answer.id]), {'text': 'Пример есть'})
        self.assertEqual(response.status_code, 302)
        appeal = ExamAppeal.objects.get(answer=answer)
        self.assertEqual(teacher_client.get(reverse('exam_answers', args=[exam.key]), {'tab': 'appeals'})
                         .status_code, 200)
        teacher_client.post(reverse('exam_reply_appeal', args=[exam.key, appeal.id]),
                            {'decision': 'accept', 'reply': 'Согласен', 'points': '4'})
        appeal.refresh_from_db()
        self.assertEqual(appeal.status, ExamAppeal.ACCEPTED)
        self.assertEqual(ExamAnswer.objects.get(id=answer.id).final_points, 4)
        self.assertEqual(ExamAttempt.objects.get(id=attempt.id).score, 10)
        self.assertEqual(client.get(reverse('exam_result', args=[exam.code, attempt.id])).status_code, 200)

    def test_similar_answers(self):
        exam = self.full_exam()
        text = 'Цикл повторяет действия несколько раз, например for i in range(10) печатает числа.'
        for user in (self.student, self.student2):
            client = logged(user)
            config = self.start(exam, client)
            index = next(q['i'] for q in config['questions'] if q['type'] == Q.OPEN)
            post_json(client, reverse('exam_answer', args=[exam.code]), {'index': index, 'value': text})
            post_json(client, reverse('exam_submit', args=[exam.code]), {})
        self.assertTrue(exam.similar_pairs.exists())
        response = logged(self.teacher).get(reverse('exam_answers', args=[exam.key]), {'tab': 'similar'})
        self.assertContains(response, text, count=1)   # equal answers are shown once, with both names

    def test_similar_pairs_join_into_groups(self):
        from types import SimpleNamespace as N
        from judge.views.exam import similar_groups
        one, two, three = (N(id=n, index=0, value=v, attempt=N(name=name)) for n, v, name in (
            (1, 'a', 'Аня'), (2, 'a', 'Бек'), (3, 'b', 'Вика')))
        pairs = [N(first_id=1, second_id=2, first=one, second=two, score=1.0),
                 N(first_id=2, second_id=3, first=two, second=three, score=0.9),
                 N(first_id=1, second_id=3, first=one, second=three, score=0.9)]
        groups = similar_groups(pairs)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]['score'], 1.0)
        names = [[answer.attempt.name for answer in text['answers']] for text in groups[0]['texts']]
        self.assertEqual(names, [['Аня', 'Бек'], ['Вика']])

    def test_teacher_finishes_a_work_and_closes(self):
        exam = self.full_exam()
        self.start(exam, logged(self.student))
        attempt = ExamAttempt.objects.get(exam=exam)
        client = logged(self.teacher)
        client.post(reverse('exam_finish_attempt', args=[exam.key, attempt.id]))
        self.assertIn(ExamAttempt.objects.get(id=attempt.id).status, ExamAttempt.DONE)
        client.post(reverse('exam_toggle', args=[exam.key]), {'action': 'close'})
        self.assertFalse(Exam.objects.get(id=exam.id).is_open)
        client.post(reverse('exam_toggle', args=[exam.key]), {'action': 'open'})
        self.assertTrue(Exam.objects.get(id=exam.id).is_open)
        response = client.post(reverse('exam_copy', args=[exam.key]))
        copy = Exam.objects.exclude(id=exam.id).get(author=self.teacher.profile)
        self.assertEqual(copy.pool.questions.count(), 6)
        self.assertNotEqual(copy.code, exam.code)
        self.assertEqual(response.status_code, 302)
        client.post(reverse('exam_delete', args=[copy.key]))
        self.assertTrue(Exam.objects.get(id=copy.id).is_deleted)
        self.assertEqual(client.get(reverse('exam_dashboard', args=[copy.key])).status_code, 404)

    def test_live_mode(self):
        exam = self.full_exam()
        exam.mode = Exam.LIVE
        exam.is_open = False
        exam.save()
        client = logged(self.teacher)
        client.post(reverse('exam_live_action', args=[exam.key]), json.dumps({'action': 'reset'}),
                    content_type='application/json')
        student = logged(self.student)
        response = student.post(reverse('exam_go', args=[exam.code]))
        self.assertIn('error=', response.url)   # the lobby opens only when the teacher starts
        response = client.post(reverse('exam_live_action', args=[exam.key]), json.dumps({'action': 'start'}),
                               content_type='application/json')
        self.assertEqual(response.status_code, 200)
        config = self.start(exam, student)
        self.assertTrue(config['live'])
        answers = self.right_answers(config)
        self.assertEqual(post_json(student, reverse('exam_answer', args=[exam.code]),
                                   {'index': 1, 'value': answers[1]}).status_code, 400)
        self.assertEqual(post_json(student, reverse('exam_answer', args=[exam.code]),
                                   {'index': 0, 'value': answers[0]}).status_code, 200)
        state = client.get(reverse('exam_live_state', args=[exam.key])).json()
        self.assertEqual(state['answered'], 1)
        client.post(reverse('exam_live_action', args=[exam.key]), json.dumps({'action': 'next'}),
                    content_type='application/json')
        self.assertEqual(student.get(reverse('exam_state', args=[exam.code])).json()['live']['index'], 1)
        client.post(reverse('exam_live_action', args=[exam.key]), json.dumps({'action': 'finish'}),
                    content_type='application/json')
        self.assertIn(ExamAttempt.objects.get(exam=exam).status, ExamAttempt.DONE)

    def test_journal_of_the_class(self):
        exam = self.full_exam(access='group', journal='auto')
        exam.group = self.group
        exam.is_open = False
        exam.save()
        client = logged(self.teacher)
        client.post(reverse('exam_toggle', args=[exam.key]), {'action': 'open'})
        item = HomeworkItem.objects.get(exam=exam)
        student = logged(self.student)
        config = self.start(exam, student)
        for index, value in self.right_answers(config).items():
            post_json(student, reverse('exam_answer', args=[exam.code]), {'index': index, 'value': value})
        post_json(student, reverse('exam_submit', args=[exam.code]), {})
        from judge.utils import classroom
        results = classroom.item_results(item, [self.student.profile.id])
        self.assertEqual(results[self.student.profile.id].percent, 60)   # 6 of 10
        self.assertTrue(results[self.student.profile.id].done)
        page = client.get(reverse('class_homework', args=[self.group.id, item.homework_id]))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(client.post(reverse('exam_journal', args=[exam.key])).status_code, 302)
        self.assertEqual(Homework.objects.filter(group=self.group).count(), 1)
        # a test can also be put into a homework by hand
        page = client.get(reverse('class_homework_new', args=[self.group.id]))
        self.assertContains(page, exam.code)

    def test_bank(self):
        exam = self.full_exam()
        client = logged(self.teacher)
        client.post(reverse('exam_to_bank', args=[exam.key]))
        bank = exams.bank_of(self.teacher.profile)
        self.assertEqual(bank.purpose, Quiz.BANK)
        self.assertEqual(bank.questions.count(), 6)
        Q.objects.filter(quiz=bank).update(topic='Циклы', difficulty=Q.EASY)
        other = make_exam(self.teacher, 'practice', shuffle_questions=False)
        ids = list(bank.questions.values_list('id', flat=True)[:2])
        client.post(reverse('exam_bank_to_exam'), {'exam': other.key, 'q': ids})
        self.assertEqual(other.pool.questions.count(), 2)
        ExamBlock.objects.create(exam=other, order=0, source=ExamBlock.BANK, topic='Циклы', difficulty=Q.EASY,
                                 count=3)
        self.assertEqual(len(exams.build_variant(other, 'seed', exams.settings_of(other))), 3)
        self.assertEqual(client.get(reverse('exam_settings', args=[other.key])).status_code, 200)
        client.post(reverse('exam_bank_delete'), {'q': ids[:1]})
        self.assertEqual(bank.questions.count(), 5)
        # the bank is no quiz of anybody else
        self.assertEqual(logged(self.student).get(reverse('quiz_detail', args=[bank.key])).status_code, 404)

    def test_pools_are_not_quizzes(self):
        from judge.views.quiz import visible_quizzes
        exam = self.full_exam()
        Quiz.objects.filter(id=exam.pool_id).update(access=Quiz.PUBLIC)
        self.assertFalse(visible_quizzes().filter(id=exam.pool_id).exists())
        self.assertEqual(logged(self.student).get(reverse('quiz_detail', args=[exam.pool.key])).status_code, 404)
        response = logged(self.teacher).get(reverse('quiz_detail', args=[exam.pool.key]))
        self.assertEqual(response.status_code, 302)
        response = Client().get(reverse('quiz_join'), {'pin': exam.code.lower()})
        self.assertEqual(response.status_code, 302)
        self.assertIn(exam.code, response.url)

    def test_editor_in_test_mode(self):
        exam = self.full_exam()
        client = logged(self.teacher)
        response = client.get(reverse('quiz_edit', args=[exam.pool.key]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(logged(self.other).get(reverse('quiz_edit', args=[exam.pool.key])).status_code, 404)


# ---------------------------------------------------------------- AI check

@override_settings(LANGUAGE_CODE='ru', EXAM_AI_INLINE=True)
class ExamShareTest(TestCase):
    """Every page of a test gives the teacher its link, code and QR code."""

    def setUp(self):
        cache.clear()
        self.teacher = teacher('shareteacher')
        self.exam = make_exam(self.teacher)
        add(self.exam.pool, Q.SINGLE, [('Да', True), ('Нет', False)])
        self.client = logged(self.teacher)

    def test_every_tab_has_the_share_window(self):
        link = 'http://testserver/f/%s/' % self.exam.code
        for name in ('exam_dashboard', 'exam_questions', 'exam_settings', 'exam_answers'):
            page = self.client.get(reverse(name, args=[self.exam.key]))
            self.assertEqual(page.status_code, 200, name)
            self.assertContains(page, 'id="ex-share"')
            self.assertContains(page, 'value="%s"' % link)
            self.assertContains(page, reverse('exam_qr', args=[self.exam.code]))
            self.assertContains(page, 'download="form-%s.svg"' % self.exam.code)

    def test_qr_code_leads_to_the_test(self):
        page = self.client.get(reverse('exam_qr', args=[self.exam.code]))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page['Content-Type'], 'image/svg+xml')
        self.assertIn(b'<svg', page.content)

    def test_closed_test_offers_to_open_it_and_comes_back(self):
        Exam.objects.filter(id=self.exam.id).update(is_open=False)
        url = reverse('exam_questions', args=[self.exam.key])
        page = self.client.get(url)
        self.assertContains(page, 'Форма закрыта.')
        answer = self.client.post(reverse('exam_toggle', args=[self.exam.key]), {'action': 'open', 'next': url})
        self.assertRedirects(answer, url, fetch_redirect_response=False)
        self.exam.refresh_from_db()
        self.assertTrue(self.exam.is_open)
        self.assertNotContains(self.client.get(url), 'Форма закрыта.')

    def test_list_links_to_the_share_window(self):
        page = self.client.get(reverse('exam_home'))
        self.assertContains(page, reverse('exam_dashboard', args=[self.exam.key]) + '#share')

    def test_stranger_sees_no_share_window(self):
        stranger = logged(teacher('sharestranger'))
        page = stranger.get(reverse('exam_questions', args=[self.exam.key]))
        self.assertNotEqual(page.status_code, 200)

    def test_dashboard_counts_read_as_words(self):
        page = self.client.get(reverse('exam_dashboard', args=[self.exam.key])).content.decode()
        for label in ('Вопросов', 'Сдано', 'В процессе'):
            self.assertIn('<span>%s</span>' % label, page)


class ExamAITest(TestCase):
    def setUp(self):
        cache.clear()
        self.teacher = teacher('aiteacher')
        self.exam = make_exam(self.teacher, 'control', ai_check='score', duration=0, fullscreen=False,
                              shuffle_questions=False)
        self.open = add(self.exam.pool, Q.OPEN, points=4,
                        rubric={'criteria': [{'text': 'Назван цикл', 'points': 2}, {'text': 'Пример', 'points': 2}]})
        self.students = [create_user(username='ais%d' % n) for n in range(3)]

    def answer_all(self):
        for user in self.students:
            client = logged(user)
            client.post(reverse('exam_go', args=[self.exam.code]))
            post_json(client, reverse('exam_answer', args=[self.exam.code]),
                      {'index': 0, 'value': 'Цикл повторяет действия, пример: for'})
            post_json(client, reverse('exam_submit', args=[self.exam.code]), {})

    def fake(self, confidence=0.9):
        def ask(owner, prompt, parse):
            self.assertNotIn('ais0', prompt)   # no names of students go to the model
            ids = [json.loads(line)['id'] for line in prompt.splitlines() if line.startswith('{')]
            return [{'id': i, 'criteria': [2, 1], 'comment': 'Нет примера', 'confidence': confidence} for i in ids]
        return ask

    def test_score_mode(self):
        with patch.object(exam_ai, 'ask_pool', side_effect=self.fake()):
            self.answer_all()
        for attempt in self.exam.attempts.all():
            self.assertEqual(attempt.status, ExamAttempt.CHECKED)
            self.assertEqual(attempt.score, 3)
        self.assertEqual(exam_ai.used_today(self.teacher.profile), 3)
        self.assertEqual(exam_ai.remaining(self.teacher.profile), 97)

    def test_unsure_answers_stay_for_the_teacher(self):
        with patch.object(exam_ai, 'ask_pool', side_effect=self.fake(confidence=0.3)):
            self.answer_all()
        answer = ExamAnswer.objects.filter(attempt__exam=self.exam).first()
        self.assertTrue(answer.needs_review)
        self.assertEqual(answer.ai_points, 3)
        client = logged(self.teacher)
        self.assertEqual(client.get(reverse('exam_answers', args=[self.exam.key]), {'tab': 'review'}).status_code, 200)
        answer_url = reverse('exam_answers', args=[self.exam.key])
        response = client.post(reverse('exam_grade', args=[self.exam.key, answer.id]),
                               {'points': '3', 'comment': 'Нет примера', 'next': '?tab=review'})
        self.assertRedirects(response, answer_url + '?tab=review', fetch_redirect_response=False)
        response = client.post(reverse('exam_accept_ai', args=[self.exam.key]), {'next': '?tab=review'})
        self.assertRedirects(response, answer_url + '?tab=review', fetch_redirect_response=False)
        self.assertFalse(ExamAnswer.objects.filter(attempt__exam=self.exam, needs_review=True).exists())

    def test_limit(self):
        AICheckAllowance.objects.create(profile=self.teacher.profile, daily_limit=2)
        with patch.object(exam_ai, 'ask_pool', side_effect=self.fake()):
            self.answer_all()
        statuses = sorted(ExamAnswer.objects.filter(attempt__exam=self.exam).values_list('ai_status', flat=True))
        self.assertEqual(statuses, ['done', 'done', 'limit'])
        self.assertEqual(exam_ai.remaining(self.teacher.profile), 0)
        self.assertEqual(AICheckUsage.objects.get(profile=self.teacher.profile).count, 2)

    def test_errors_give_the_checks_back(self):
        from judge.utils import quiz_ai
        with patch.object(exam_ai, 'ask_pool', side_effect=quiz_ai.AIError('down')):
            self.answer_all()
        self.assertEqual(exam_ai.used_today(self.teacher.profile), 0)
        self.assertEqual(set(ExamAnswer.objects.values_list('ai_status', flat=True)), {'error'})

    def test_default_limit(self):
        self.assertEqual(exam_ai.daily_limit(self.teacher.profile), 100)

    def test_keys_of_the_pool(self):
        from judge.models import AIKey
        from judge.utils import ai_pool
        common = AIKey.objects.create(provider='groq', key='common-key', priority=1, daily_limit=10, is_active=True)
        AIKey.objects.create(provider='groq', key='', priority=1, daily_limit=10, is_active=True)
        AIKey.objects.create(provider='groq', key='used-key', priority=1, daily_limit=0, is_active=True)
        # Without a key of their own the teacher's checks go by the site's keys, within the daily allowance.
        self.assertEqual([k.id for k in ai_pool.for_checks(self.teacher.profile)], [common.id])
        own = AIKey.objects.create(provider='groq', key='own-key', owner=self.teacher.profile, priority=5,
                                   daily_limit=10, is_active=True)
        # With one: only their own key, and no limit.
        self.assertEqual([k.id for k in ai_pool.for_checks(self.teacher.profile)], [own.id])
        self.assertIsNone(exam_ai.daily_limit(self.teacher.profile))

    def test_submit_with_real_keys(self):
        from judge.models import AIKey
        from judge.utils import quiz_ai
        AIKey.objects.create(provider='groq', key='common-key', priority=1, daily_limit=50, is_active=True)
        fake = self.fake()

        def answer(key, model, system, prompt):
            self.assertEqual(key, 'common-key')
            return json.dumps({'results': fake(None, prompt, None)})
        with patch.object(quiz_ai, 'ask_groq', side_effect=answer):
            self.answer_all()
        self.assertEqual(set(ExamAnswer.objects.values_list('ai_status', flat=True)), {'done'})

    def test_submit_survives_a_broken_check(self):
        with patch.object(exam_ai, 'ask_pool', side_effect=RuntimeError('broken')), \
                self.assertLogs(exam_ai.logger.name, 'ERROR'):
            self.answer_all()
        self.assertEqual(self.exam.attempts.exclude(status=ExamAttempt.ACTIVE).count(), 3)
        self.assertEqual(set(ExamAnswer.objects.values_list('ai_status', flat=True)), {'error'})
        self.assertEqual(exam_ai.used_today(self.teacher.profile), 0)


# ---------------------------------------------------------------- administration

@override_settings(LANGUAGE_CODE='ru')
class ExamAdminTest(TestCase):
    def setUp(self):
        cache.clear()
        # A developer: only they see the keys and the limits of AI (judge/utils/roles.py).
        self.admin = create_user(username='admin312', is_superuser=True, is_staff=True)
        self.teacher = teacher('admteacher')
        self.exam = make_exam(self.teacher, 'control', duration=0, fullscreen=False)
        add(self.exam.pool, Q.SINGLE, [('a', True), ('b', False)])
        student = create_user(username='admstudent')
        client = logged(student)
        client.post(reverse('exam_go', args=[self.exam.code]))
        post_json(client, reverse('exam_event', args=[self.exam.code]), {'kind': 'hidden'})
        post_json(client, reverse('exam_submit', args=[self.exam.code]), {})
        self.attempt = ExamAttempt.objects.get(exam=self.exam)
        ExamDecision.objects.create(attempt=self.attempt, teacher=self.teacher.profile, action='none', reason='ok')

    def test_django_admin_pages(self):
        client = logged(self.admin)
        for model in ('exam', 'examattempt', 'examanswer', 'examevent', 'examdecision', 'examappeal',
                      'examsimilarity', 'aikey', 'aicheckusage', 'aicheckallowance'):
            self.assertEqual(client.get(reverse('admin:judge_%s_changelist' % model)).status_code, 200, model)
            self.assertEqual(client.get(reverse('admin:judge_%s_add' % model)).status_code, 200, model)
        self.assertEqual(client.get(reverse('admin:judge_exam_change', args=[self.exam.id])).status_code, 200)
        self.assertEqual(client.get(reverse('admin:judge_examattempt_change', args=[self.attempt.id]))
                         .status_code, 200)
        index = client.get(reverse('admin:index'))
        self.assertContains(index, 'Формы')

    def test_admin_actions_and_keys(self):
        client = logged(self.admin)
        self.assertContains(client.get(reverse('admin:index')), reverse('admin:judge_exam_changelist'))
        client.post(reverse('admin:judge_exam_changelist'),
                    {'action': 'hide', '_selected_action': [self.exam.id]})
        self.assertTrue(Exam.objects.get(id=self.exam.id).is_hidden)
        client.post(reverse('admin:judge_aikey_add'), {'provider': 'groq', 'key': 'secret-key-1', 'note': 'основной',
                                                       'model': '', 'priority': '1', 'daily_limit': '200',
                                                       'is_active': 'on'})
        from judge.models import AIKey
        key = AIKey.objects.get()
        self.assertEqual(key.key, 'secret-key-1')
        page = client.get(reverse('admin:judge_aikey_change', args=[key.id]))
        self.assertNotContains(page, 'secret-key-1')

    def test_site_admin_page(self):
        client = logged(self.admin)
        self.assertEqual(client.get(reverse('exam_admin')).status_code, 200)
        client.post(reverse('exam_admin'), {'action': 'limit', 'limit': '150'})
        self.assertEqual(exam_ai.daily_limit_default(), 150)
        self.assertEqual(exam_ai.daily_limit(self.teacher.profile), 150)
        client.post(reverse('exam_admin'), {'action': 'allowance', 'profile': self.teacher.profile.id,
                                            'daily_limit': '20'})
        self.assertEqual(exam_ai.daily_limit(self.teacher.profile), 20)
        client.post(reverse('exam_admin'), {'action': 'hide', 'exam': self.exam.id})
        self.assertTrue(Exam.objects.get(id=self.exam.id).is_hidden)
        self.assertEqual(Client().get(reverse('exam_start', args=[self.exam.code])).status_code, 404)
        self.assertIn(logged(self.teacher).get(reverse('exam_admin')).status_code, (403, 404))
